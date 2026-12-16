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
    assert "abcdefghij" not in text
    assert "艾尔海森" in text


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
    seen: dict = {}

    def fake_send(cfg, title, text):
        seen["feishu"] = cfg
        seen["body"] = text
        return ""

    original = notify._SENDERS["feishu"]
    notify._SENDERS["feishu"] = fake_send
    try:
        results = notify.dispatch(
            {"notifications": {"enabled": True, "channels": ["feishu"], "feishu": {"webhook": "fixture"}}},
            "title", "text",
        )
    finally:
        notify._SENDERS["feishu"] = original
    assert results[0].ok
    assert seen == {"feishu": {"webhook": "fixture"}, "body": "text"}


def test_read_alert_login_failure_has_alhaitham_style_and_actionable_text():
    title, text = notify.render_read_alert(
        {"label": "主号", "level": "L3", "reason": "renew_failed", "read_count": 0, "target_count": 40}
    )
    assert "需要重新扫码：主号" in title
    assert "状态：需要重新扫码" in text
    assert "进度：0/40 次" in text
    assert "原因：renew_failed" in text
    assert "麻烦事" in text and "重新扫码" in text
    assert "艾尔海森" in text


def test_read_alert_marks_interrupted_and_state_failures_distinctly():
    interrupted_title, interrupted = notify.render_read_alert(
        {"label": "主号", "reason": "interrupted_timeout", "read_count": 10, "target_count": 40}
    )
    state_title, state = notify.render_read_alert(
        {"label": "主号", "reason": "state_write_failed", "state_error": True, "read_count": 40, "target_count": 40}
    )
    assert "阅读已停止" in interrupted_title and "计划有变" in interrupted
    assert "阅读结果保存失败" in state_title and "预期之外" in state


def test_payload_reason_does_not_override_successful_read():
    title, text = notify.render_read_alert(
        {"label": "主号", "level": "L3", "reason": "payload_invalid", "read_count": 40, "target_count": 40, "exit_code": 0}
    )
    assert "阅读完成" in title
    assert "状态：阅读完成" in text
    assert "结果符合预期" in text
    assert "参数损坏" not in title + text
    assert "重新扫码" not in text


def test_incomplete_payload_failure_reports_actual_unusable_input_not_corrupt():
    title, text = notify.render_read_alert(
        {"label": "主号", "reason": "payload_invalid", "read_count": 4, "target_count": 40, "exit_code": 2}
    )
    assert "阅读未完成" in title
    assert "原因：payload_invalid" in text
    assert "参数损坏" not in title + text
    assert "读取参数/响应异常" not in title + text


def test_zero_read_invalid_payload_is_classified_as_parameter_response_issue():
    title, text = notify.render_read_alert(
        {"label": "主号", "reason": "no_synckey", "read_count": 0, "target_count": 40, "exit_code": 2}
    )
    assert "读取参数/响应异常" in title
    assert "参数损坏" not in title + text
    assert "重新获取参数" in text


def test_daily_report_does_not_mark_usable_payload_as_corrupt():
    title, text = notify.render_daily_report(
        [{"account_id": "a", "label": "主号", "reason": "payload_invalid", "read_count": 8, "target_count": 40, "exit_code": 2}],
        [{"id": "a", "label": "主号", "enabled": True, "target_count": 40}],
    )
    assert "未完成" in text
    assert "参数损坏" not in title + text
    assert "读取参数/响应异常" not in title + text


def test_daily_report_keeps_partial_payload_failure_as_incomplete_when_login_flagged():
    _, text = notify.render_daily_report(
        [{"account_id": "a", "label": "主号", "reason": "payload_invalid", "read_count": 8, "target_count": 40, "exit_code": 2}],
        [{"id": "a", "label": "主号", "enabled": True, "target_count": 40, "status": "needs_login"}],
    )
    assert "未完成" in text
    assert "需要重新扫码" not in text


def test_daily_report_uses_parameter_response_issue_only_when_no_reads():
    _, text = notify.render_daily_report(
        [{"account_id": "a", "label": "主号", "reason": "payload_invalid", "read_count": 0, "target_count": 40, "exit_code": 2}],
        [{"id": "a", "label": "主号", "enabled": True, "target_count": 40}],
    )
    assert "读取参数/响应异常" in text
    assert "艾尔海森" in text


def test_stall_failure_uses_alhaitham_line_and_keeps_reason():
    title, text = notify.render_failure(
        "调度停摆", "read 心跳已超过 26 小时", subject="阅读停摆提醒"
    )
    assert "阅读停摆提醒" in title
    assert "read 心跳已超过 26 小时" in text
    assert "秩序出现偏差" in text
    assert "艾尔海森" in text


def test_send_feishu_sends_only_one_text_message():
    cfg = {"webhook": "https://x", "secret": "secret", "meme_image_keys": {"rebind": "img_rebind"}}
    payloads: list[dict] = []

    def fake_post(url, body, headers):
        payloads.append(json.loads(body))
        return '{"code":0}'

    original_post = notify._post
    notify._post = fake_post
    try:
        leftover = notify.send_feishu(cfg, "主号", "麻烦事")
    finally:
        notify._post = original_post
    assert leftover == ""
    assert len(payloads) == 1
    assert payloads[0]["msg_type"] == "text"
    assert "sign" in payloads[0]


def test_notification_renderers_and_channels_have_no_image_interface():
    assert not hasattr(notify, "render_read_alert_media")
    assert not hasattr(notify, "render_failure_media")
    assert not hasattr(notify, "_feishu_image_key")
    assert "image" not in notify.dispatch.__annotations__
