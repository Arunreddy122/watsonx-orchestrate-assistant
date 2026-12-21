"""Tests for the agent dashboard page and /api/agent endpoints."""

import pytest

from app import create_app
from app.models import Employee, Ticket, db
from app.orchestrator.workflows import SESSION_STORE


@pytest.fixture()
def client():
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
        db.session.flush()
        db.session.add(
            Ticket(
                employee_id=emp.id,
                title="VPN access issue",
                description="Cannot connect from home.",
                status="Open",
            )
        )
        db.session.add(
            Ticket(
                employee_id=emp.id,
                title="Closed monitor ticket",
                description="Already resolved.",
                status="Closed",
            )
        )
        db.session.commit()
    yield app.test_client()
    SESSION_STORE.clear()


def test_agent_dashboard_page_and_assets(client):
    res = client.get("/agent")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Agent Dashboard" in html
    assert "Conversations" in html
    assert "Open Tickets" in html
    assert "Agent Assist" in html
    assert "Send reply" in html
    assert "In Progress" in html
    assert "Resolved" in html
    assert client.get("/static/agent.css").status_code == 200
    assert client.get("/static/agent.js").status_code == 200


def test_agent_conversations_grouping_and_detail(client):
    # Create two conversations via POST /chat
    r1 = client.post(
        "/chat",
        json={"message": "hi", "session_id": "sess-alpha", "employee_id": 1},
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/chat",
        json={"message": "show my timetable", "session_id": "sess-alpha", "employee_id": 1},
    )
    assert r2.status_code == 200

    r3 = client.post(
        "/chat",
        json={"message": "check my leave status", "session_id": "sess-beta", "employee_id": 1},
    )
    assert r3.status_code == 200

    list_res = client.get("/api/agent/conversations")
    assert list_res.status_code == 200
    list_data = list_res.get_json()

    convs = {c["session_id"]: c for c in list_data["conversations"]}
    assert set(convs.keys()) == {"sess-alpha", "sess-beta"}
    assert convs["sess-alpha"]["message_count"] == 2
    assert convs["sess-alpha"]["last_intent"] == "view_timetable"
    assert convs["sess-beta"]["message_count"] == 1

    # Only Open tickets are returned
    open_tickets = list_data["open_tickets"]
    assert len(open_tickets) == 1
    assert open_tickets[0]["title"] == "VPN access issue"
    assert open_tickets[0]["employee_name"] == "Alice Johnson"

    # Detail endpoint returns chronological messages for sess-alpha
    detail_res = client.get("/api/agent/conversations/sess-alpha")
    assert detail_res.status_code == 200
    detail_data = detail_res.get_json()
    assert detail_data["session_id"] == "sess-alpha"
    assert detail_data["message_count"] == 2
    assert [m["message"] for m in detail_data["messages"]] == [
        "hi",
        "show my timetable",
    ]


def test_agent_conversation_not_found_and_invalid_session_id(client):
    assert client.get("/api/agent/conversations/does-not-exist").status_code == 404
    assert client.get("/api/agent/conversations/bad%20id!").status_code == 400


def test_agent_send_reply_saves_to_chat_log(client):
    client.post(
        "/chat",
        json={"message": "help with VPN", "session_id": "reply-s1", "employee_id": 1},
    )

    res = client.post(
        "/api/agent/reply",
        json={"session_id": "reply-s1", "reply": "I have reset your VPN access."},
    )
    assert res.status_code == 201
    saved = res.get_json()
    assert saved["source"] == "agent"
    assert saved["intent"] == "agent_reply"
    assert saved["reply"] == "I have reset your VPN access."

    conv = client.get("/api/agent/conversations/reply-s1").get_json()
    assert conv["message_count"] == 2
    assert conv["messages"][-1]["reply"] == "I have reset your VPN access."

    assert client.post("/api/agent/reply", json={"session_id": "reply-s1"}).status_code == 400


def test_agent_update_ticket_status(client):
    res = client.patch(
        "/api/agent/tickets/1/status",
        json={"status": "In Progress"},
    )
    assert res.status_code == 200
    assert res.get_json()["status"] == "In Progress"

    res_resolved = client.patch(
        "/api/agent/tickets/1/status",
        json={"status": "Resolved"},
    )
    assert res_resolved.status_code == 200
    assert res_resolved.get_json()["status"] == "Resolved"

    assert (
        client.patch("/api/agent/tickets/1/status", json={"status": "Invalid"}).status_code
        == 400
    )
    assert (
        client.patch("/api/agent/tickets/999/status", json={"status": "Open"}).status_code
        == 404
    )
