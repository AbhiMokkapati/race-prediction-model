"""
Direct hits on the API (a mistyped URL, a bug) must not expose parser
messages, field names, or exception text.
"""
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import predictions


def test_validation_error_hides_parser_details():
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/predictions/not-a-year/Some%20GP")
    assert r.status_code == 422
    body = r.text.lower()
    assert "int_parsing" not in body and "valid integer" not in body and "loc" not in body


def test_unexpected_error_hides_exception_text(monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("sqlite3.OperationalError: no such table: predictions at C:/secret/path")

    monkeypatch.setattr(predictions, "get_cached_predictions", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/predictions/2025/Some%20GP")
    assert r.status_code == 500
    assert "sqlite" not in r.text.lower() and "secret" not in r.text.lower()
    assert r.json()["detail"] == "Something went wrong. Please try again."
