"""Pytest suite for POST /chat router."""

import json
from unittest.mock import MagicMock, patch

import pytest

from app import create_app
from app.models import ChatLog, Employee, db
from app.orchestrator.workflows import SESSION_STORE


@pytest.fixture()
def app():
    SESSION_STORE.clear()
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    with app.app_context():
        emp = Employee(name="Alice Johnson", email="alice@example.com")
        db.session.add(emp)
        db.session.commit()
    yield app
    SESSION_STORE.clear()


@pytest.fixture()
def client(app):
    return app.test_client()


def test_chat_validation_errors(client):
    assert client.post("/chat", data="not json", content_type="text/plain").status_code == 400
    assert client.post("/chat", json={"session_id": "s1"}).status_code == 400
    assert client.post("/chat", json={"message": "hi", "employee_id": "bad"}).status_code == 400


def test_chat_logs_exchange_and_returns_expected_shape(client, app):
    fake = MagicMock()
    fake.status_code = 200
    fake.json.return_value = {
        "employee_id": 1,
        "employee_name": "Alice Johnson",
        "timetable": {"Monday": [{"time": "09:30-10:00", "event": "Daily Standup"}]},
    }
    with patch("app.orchestrator.workflows.requests.get", return_value=fake):
        res = client.post(
            "/chat",
            json={"message": "show my timetable", "session_id": "s1", "employee_id": 1},
        )

    assert res.status_code == 200
    body = res.get_json()
    assert set(body.keys()) == {"reply", "intent", "entities", "source"}
    assert body["intent"] == "view_timetable"
    assert body["source"] == "fallback"
    assert "Daily Standup" in body["reply"]

    with app.app_context():
        logs = ChatLog.query.all()
        assert len(logs) == 1
        assert logs[0].message == "show my timetable"
        assert logs[0].intent == "view_timetable"
        assert logs[0].source == "fallback"
        assert json.loads(logs[0].entities_json) == {}


def test_chat_multi_turn_ticket_flow(client, app):
    res1 = client.post(
        "/chat",
        json={
            "message": "raise a ticket, laptop not starting",
            "session_id": "ticket-s1",
            "employee_id": 1,
        },
    )
    assert res1.status_code == 200
    body1 = res1.get_json()
    assert body1["intent"] == "raise_ticket"
    assert body1["entities"] == {"title": "laptop not starting"}
    assert "describe" in body1["reply"].lower()

    fake = MagicMock()
    fake.status_code = 201
    fake.json.return_value = {"id": 10, "title": "laptop not starting", "status": "Open"}
    with patch("app.orchestrator.workflows.requests.post", return_value=fake):
        res2 = client.post(
            "/chat",
            json={
                "message": "Power button does not respond after charging",
                "session_id": "ticket-s1",
                "employee_id": 1,
            },
        )

    assert res2.status_code == 200
    body2 = res2.get_json()
    assert body2["intent"] == "raise_ticket"
    assert "#10" in body2["reply"]

    with app.app_context():
        assert ChatLog.query.count() == 2


def test_chat_handles_unexpected_exception_without_crashing(client):
    with patch("app.orchestrator.router.classify", side_effect=RuntimeError("boom")):
        res = client.post(
            "/chat",
            json={"message": "hello", "session_id": "err1", "employee_id": 1},
        )
    assert res.status_code == 500
    body = res.get_json()
    assert set(body.keys()) == {"reply", "intent", "entities", "source"}
    assert "something went wrong" in body["reply"].lower()
