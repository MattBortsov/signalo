import json
import structlog


def test_json_log_has_required_fields(capsys):
    from shared.logging_config import configure_logging, correlation_id_var
    configure_logging(service_name="backend", level="INFO")
    log = structlog.get_logger("test_logger")
    cid_token = correlation_id_var.set("test-cid-123")
    structlog.contextvars.bind_contextvars(correlation_id="test-cid-123")
    try:
        log.info("hello", extra_field="value")
    finally:
        structlog.contextvars.clear_contextvars()
        correlation_id_var.reset(cid_token)
    captured = capsys.readouterr()
    output = captured.err or captured.out
    json_line = None
    for line in output.strip().splitlines():
        line = line.strip()
        if line.startswith("{"):
            json_line = line
            break
    assert json_line is not None, f"No JSON line in output: {output!r}"
    payload = json.loads(json_line)
    assert "timestamp" in payload
    assert "level" in payload
    assert "service" in payload
    assert payload["service"] == "backend"
    assert "correlation_id" in payload
    assert payload["correlation_id"] == "test-cid-123"
    assert "event" in payload or "message" in payload
