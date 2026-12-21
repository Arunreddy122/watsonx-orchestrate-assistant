"""Tests for input sanitisation and JSON API error handlers."""

import pytest

from app import create_app
from app.models import Employee, db
from app.utils import sanitize_for_prompt, sanitize_session_id, sanitize_text


@pytest.fixture()
def client():
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    with app.app_context():
        db.session.add(Employee(name="Alice Johnson", email="alice@example.com"))
        db.session.commit()
    return app.test_client()


def test_sanitize_text_strips_control_chars_and_enforces_length():
    cleaned, err = sanitize_text("  Hello\x00\x07  world\n", max_length=50, collapse_whitespace=True)
    assert err is None
    assert cleaned == "Hello world"

    cleaned, err = sanitize_text("a" * 51, max_length=50)
    assert cleaned is None
    assert "at most 50 characters" in err

    cleaned, err = sanitize_text("\x00\x07   ", max_length=50)
    assert cleaned is None
    assert "non-empty" in err


def test_sanitize_session_id():
    assert sanitize_session_id(None) == ("default", None)
    assert sanitize_session_id("web-123_abc.1") == ("web-123_abc.1", None)

    cleaned, err = sanitize_session_id("bad session; DROP TABLE")
    assert cleaned is None
    assert "only contain" in err


def test_sanitize_for_prompt_collapses_newlines_and_truncates():
    result = sanitize_for_prompt("Line 1\x00\n\nLine 2", max_length=10)
    assert result == "Line 1 Lin"


def test_api_sanitizes_control_chars_and_rejects_oversized_fields(client):
    res = client.post(
        "/api/tickets",
        json={
            "employee_id": 1,
            "title": "  VPN\x00   issue  ",
            "description": "Cannot connect\x07 from home.",
        },
    )
    assert res.status_code == 201
    body = res.get_json()
    assert body["title"] == "VPN issue"
    assert body["description"] == "Cannot connect from home."

    too_long = client.post(
        "/api/tickets",
        json={"employee_id": 1, "title": "x" * 201, "description": "Valid"},
    )
    assert too_long.status_code == 400
    assert "at most 200 characters" in too_long.get_json()["error"]

    bad_reason = client.post(
        "/api/leave",
        json={
            "employee_id": 1,
            "from_date": "2027-01-05",
            "to_date": "2027-01-06",
            "reason": "r" * 501,
        },
    )
    assert bad_reason.status_code == 400
    assert "at most 500 characters" in bad_reason.get_json()["error"]


def test_chat_rejects_invalid_session_id_and_oversized_message(client):
    res1 = client.post("/chat", json={"message": "hello", "session_id": "bad id!"})
    assert res1.status_code == 400
    assert "session_id" in res1.get_json()["error"]

    res2 = client.post("/chat", json={"message": "m" * 1001})
    assert res2.status_code == 400
    assert "at most 1000 characters" in res2.get_json()["error"]


def test_json_error_handlers(client):
    res_404 = client.get("/api/does-not-exist")
    assert res_404.status_code == 404
    assert "not found" in res_404.get_json()["error"].lower()

    res_405 = client.get("/chat")
    assert res_405.status_code == 405
    assert "not allowed" in res_405.get_json()["error"].lower()
