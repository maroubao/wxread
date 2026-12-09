import json

from wxread import notify


def test_render_run_report_has_no_secrets():
    title, text = notify.render_run_report(
        [
            {"account_id": "aaaaaaaaaaaa", "label": "主号", "level": "L0", "read_count": 40},
            {"account_id": "bbbbbbbbbbbb", "label": "小号", "level": "L3", "read_count": 0, "reason": "renew_failed"},
        ]
    )
    assert "1/2" in title and "+40" in title
    assert "主号：L0 +40" in text
    assert "小号：L3 +0（renew_failed）" in text


def test_failure_render_and_scrub():
    title, text = notify.render_failure("主号", "renew_failed", "wr_skey=abcdefghij 已失效")
    assert "需要重新扫码" in title
    assert "renew_failed" in text
    assert "abcdefghij" not in text  # scrub 兜底


def test_send_reports_missing_config():
    result = notify.send("email", {}, "t", "x")
    assert result.ok is False and "缺少" in result.detail


def test_dispatch_skips_when_disabled():
    assert notify.dispatch({"notifications": {"enabled": False, "channels": ["email"]}}, "t", "x") == []


def test_dispatch_only_known_channels():
    settings = {"notifications": {"enabled": True, "channels": ["sms"], "email": {}}}
    results = notify.dispatch(settings, "t", "x")
    assert len(results) == 1 and results[0].ok is False


def test_dispatch_uses_channel_config():
    class FakeResult:
        ok = True
        detail = ""

        def as_dict(self):
            return {"channel": "x", "ok": True}

    seen: dict = {}

    def fake_send(cfg, title, text, image=""):
        seen["feishu"] = cfg
        seen["image"] = image
        return FakeResult()

    original = notify._SENDERS["feishu"]
    notify._SENDERS["feishu"] = fake_send
    try:
        results = notify.dispatch({"notifications": {"enabled": True, "channels": ["feishu"], "feishu": {"webhook": "https://x"}}}, "t", "x", image="rebind")
    finally:
        notify._SENDERS["feishu"] = original
    assert results and seen["feishu"] == {"webhook": "https://x"}
    assert seen["image"] == "rebind"


def test_read_alert_has_alhaitham_style_and_actionable_text():
    title, text, image = notify.render_read_alert_media(
        {
            "label": "主号",
            "level": "L3",
            "reason": "renew_failed",
            "read_count": 0,
            "target_count": 40,
            "account_id": "aaaaaaaaaaaa",
        }
    )
    assert "需要重新扫码：主号" in title
    assert "状态：需要重新扫码" in text
    assert "进度：0/40 次" in text
    assert "原因：renew_failed" in text
    assert "麻烦事" in text
    assert "重新扫码" in text
    assert "https://www.miyoushe.com/ys/article/61444429" not in text
    assert image == "rebind"


def test_read_alert_marks_interrupted_and_state_failures_distinctly():
    interrupted_title, interrupted, interrupted_image = notify.render_read_alert_media({"label": "主号", "reason": "interrupted_timeout", "read_count": 10, "target_count": 40})
    state_title, state, state_image = notify.render_read_alert_media({"label": "主号", "reason": "state_write_failed", "state_error": True, "read_count": 40, "target_count": 40})
    assert "阅读已停止" in interrupted_title and "计划有变" in interrupted
    assert interrupted_image == "changed"
    assert "阅读结果保存失败" in state_title and "预期之外" in state
    assert state_image == "state"


def test_stall_failure_uses_alhaitham_line_and_keeps_reason():
    title, text, image = notify.render_failure_media(
        "调度停摆",
        "read 心跳已超过 26 小时",
        subject="阅读停摆提醒",
    )
    assert "阅读停摆提醒" in title
    assert "read 心跳已超过 26 小时" in text
    assert "一旦秩序被破坏" in text
    assert "https://www.miyoushe.com/ys/article/61444429" not in text
    assert image == "stall"


def test_send_feishu_sends_sticker_as_separate_image_message():
    cfg = {"webhook": "https://x", "secret": "secret", "meme_image_keys": {"rebind": "img_rebind"}}
    payloads: list[dict] = []

    def fake_post(url, body, headers):
        payloads.append(json.loads(body))
        return '{"code":0}'

    original_post = notify._post
    notify._post = fake_post
    try:
        leftover = notify.send_feishu(cfg, "主号", "麻烦事", "rebind")
    finally:
        notify._post = original_post
    assert leftover == ""
    assert payloads[0]["msg_type"] == "text"
    assert payloads[1]["msg_type"] == "image"
    assert payloads[1]["content"] == {"image_key": "img_rebind"}
    assert all(payload.get("sign") for payload in payloads)


def test_feishu_image_failure_does_not_hide_text_delivery():
    cfg = {"webhook": "https://x", "meme_image_keys": {}}
    payloads: list[dict] = []

    def fake_post(url, body, headers):
        payloads.append(json.loads(body))
        return '{"code":0}'

    def fail_image(*args, **kwargs):
        raise notify.NotifyError("缺少飞书应用凭据")

    original_post = notify._post
    original_image = notify._feishu_image_key
    notify._post = fake_post
    notify._feishu_image_key = fail_image
    try:
        result = notify.send("feishu", cfg, "主号", "阅读失败", "rebind")
    finally:
        notify._post = original_post
        notify._feishu_image_key = original_image
    assert result.ok is True and result.partial is True
    assert "文字已发送" in result.detail and "图片未发送" in result.detail
    assert len(payloads) == 1 and payloads[0]["msg_type"] == "text"


def test_default_official_sticker_is_uploaded_and_cached(monkeypatch):
    calls: list[tuple[str, bytes]] = []

    class Response:
        def read(self, limit=None):
            return b"\x89PNG\r\n\x1a\n" + notify.ALHAITHAM_MEME_IMAGES[1].encode()

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda url, timeout=None: calls.append((url, b"")) or Response())
    monkeypatch.setattr(notify, "_feishu_tenant_token", lambda cfg: "tenant-token")
    monkeypatch.setattr(notify, "_post_multipart", lambda url, token, content: "img_default")
    notify._FEISHU_IMAGE_KEY_CACHE.clear()
    try:
        key = notify._feishu_image_key({"app_id": "app", "app_secret": "secret"}, "params")
        assert key == "img_default"
        assert notify._feishu_image_key({"app_id": "app", "app_secret": "secret"}, "params") == "img_default"
        assert len(calls) == 1
    finally:
        notify._FEISHU_IMAGE_KEY_CACHE.clear()


def test_alhaitham_categories_cover_failure_types():
    cases = {
        "rebind": ("需要重新扫码", "renew_failed"),
        "params": ("阅读失败", "payload_invalid"),
        "changed": ("阅读失败", "superseded"),
        "state": ("阅读结果保存失败", "state_write_failed"),
        "warm": ("保活预警", "warm_timeout"),
        "stall": ("阅读停摆提醒", "read stale"),
        "fallback": ("其他异常", "unknown_reason"),
    }
    for category, (subject, reason) in cases.items():
        _, _, actual = notify.render_failure_media("主号", reason, subject=subject)
        assert actual == category
