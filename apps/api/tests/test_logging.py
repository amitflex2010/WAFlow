import json
import logging

from fastapi.testclient import TestClient

from app.core.logging import JsonFormatter
from app.main import app


def test_request_log_has_an_id_and_no_headers_or_query_string():
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record):
            lines.append(JsonFormatter().format(record))

    handler = Capture()
    logger = logging.getLogger("waflow.request")
    logger.addHandler(handler)
    try:
        response = TestClient(app).get(
            "/health/live?token=query-secret", headers={"Authorization": "Bearer header-secret"}
        )
    finally:
        logger.removeHandler(handler)

    entry = json.loads(lines[0])
    assert entry["path"] == "/health/live"
    assert entry["status"] == 200
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert "secret" not in lines[0]
