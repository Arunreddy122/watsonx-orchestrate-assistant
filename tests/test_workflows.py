"""Pytest suite for intent workflows and multi-turn session slot filling."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from app.orchestrator.workflows import (
    SESSION_STORE,
    get_pending_session,
    handle_apply_leave,
    handle_check_leave_status,
    handle_check_ticket_status,
    handle_greeting,
    handle_raise_ticket,
    handle_unknown,
    handle_view_timetable,
    resume_pending,
)


@pytest.fixture(autouse=True)
def clear_sessions():
    SESSION_STORE.clear()
    yield
    SESSION_STORE.clear()


def _mock_response(status_code: int, payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    return resp


def test_apply_leave_complete_calls_api():
    fake = _mock_response(
        201,
        {
            "id": 5,
            "employee_id": 1,
            "from_date": "2026-12-28",
            "to_date": "2026-12-30",
            "reason": "Family trip",
            "status": "Pending",
        },
    )
    with patch("app.orchestrator.workflows.requests.post", return_value=fake) as mock_post:
        reply = handle_apply_leave(
            {
                "from_date": "2026-12-28",
                "to_date": "2026-12-30",
                "reason": "Family trip",
            },
            session_id="s1",
            api_base_url="http://testserver",
        )

    mock_post.assert_called_once_with(
        "http://testserver/api/leave",
        json={
            "employee_id": 1,
            "from_date": "2026-12-28",
            "to_date": "2026-12-30",
            "reason": "Family trip",
        },
        timeout=10,
    )
    assert "#5" in reply
    assert "Pending" in reply
    assert get_pending_session("s1") is None


def test_apply_leave_missing_entities_follow_up_flow():
    # Step 1: missing dates
    reply1 = handle_apply_leave({}, session_id="leave-flow", api_base_url="http://testserver")
    assert "dates" in reply1.lower()
    assert get_pending_session("leave-flow")["intent"] == "apply_leave"
    assert get_pending_session("leave-flow")["missing"] == "from_date"

    # Step 2: user supplies both dates, now missing reason
    reply2 = resume_pending(
        "leave-flow", "2026-12-28 to 2026-12-30", api_base_url="http://testserver"
    )
    assert "reason" in reply2.lower()
    assert get_pending_session("leave-flow")["missing"] == "reason"

    # Step 3: user supplies reason, API is called and session cleared
    fake = _mock_response(
        201,
        {
            "id": 9,
            "employee_id": 1,
            "from_date": "2026-12-28",
            "to_date": "2026-12-30",
            "reason": "Vacation",
            "status": "Pending",
        },
    )
    with patch("app.orchestrator.workflows.requests.post", return_value=fake) as mock_post:
        reply3 = resume_pending(
            "leave-flow", "Vacation", api_base_url="http://testserver"
        )

    mock_post.assert_called_once()
    assert "#9" in reply3
    assert get_pending_session("leave-flow") is None


def test_check_leave_status():
    fake = _mock_response(
        200,
        {
            "employee_id": 1,
            "leaves": [
                {
                    "id": 1,
                    "from_date": "2026-12-28",
                    "to_date": "2026-12-30",
                    "reason": "Family vacation",
                    "status": "Pending",
                }
            ],
        },
    )
    with patch("app.orchestrator.workflows.requests.get", return_value=fake) as mock_get:
        reply = handle_check_leave_status(
            {}, employee_id=1, api_base_url="http://testserver"
        )

    mock_get.assert_called_once_with("http://testserver/api/leave/1", timeout=10)
    assert "Family vacation" in reply
    assert "Pending" in reply


def test_raise_ticket_follow_up_and_submit():
    # Missing title
    reply1 = handle_raise_ticket({}, session_id="t1", api_base_url="http://testserver")
    assert "title" in reply1.lower()
    assert get_pending_session("t1")["missing"] == "title"

    # Provide title -> asks for description
    reply2 = resume_pending("t1", "VPN broken", api_base_url="http://testserver")
    assert "describe" in reply2.lower()
    assert get_pending_session("t1")["missing"] == "description"

    # Provide description -> calls POST /api/tickets
    fake = _mock_response(
        201,
        {"id": 4, "title": "VPN broken", "status": "Open"},
    )
    with patch("app.orchestrator.workflows.requests.post", return_value=fake) as mock_post:
        reply3 = resume_pending(
            "t1", "Timeout on login.", api_base_url="http://testserver"
        )

    mock_post.assert_called_once_with(
        "http://testserver/api/tickets",
        json={
            "employee_id": 1,
            "title": "VPN broken",
            "description": "Timeout on login.",
        },
        timeout=10,
    )
    assert "#4" in reply3
    assert "Open" in reply3
    assert get_pending_session("t1") is None


def test_check_ticket_status_missing_id_and_found():
    reply1 = handle_check_ticket_status(
        {}, session_id="ts1", api_base_url="http://testserver"
    )
    assert "ticket id" in reply1.lower()
    assert get_pending_session("ts1")["missing"] == "ticket_id"

    fake = _mock_response(
        200,
        {
            "id": 4,
            "title": "VPN broken",
            "status": "Open",
            "description": "Timeout on login.",
        },
    )
    with patch("app.orchestrator.workflows.requests.get", return_value=fake) as mock_get:
        reply2 = resume_pending("ts1", "#4", api_base_url="http://testserver")

    mock_get.assert_called_once_with("http://testserver/api/tickets/4", timeout=10)
    assert "Ticket #4" in reply2
    assert "Open" in reply2
    assert get_pending_session("ts1") is None


def test_check_ticket_status_not_found():
    fake = _mock_response(404, {"error": "Ticket 99 not found."})
    with patch("app.orchestrator.workflows.requests.get", return_value=fake):
        reply = handle_check_ticket_status(
            {"ticket_id": 99}, session_id="ts2", api_base_url="http://testserver"
        )
    assert "couldn't find ticket #99" in reply.lower()


def test_view_timetable():
    fake = _mock_response(
        200,
        {
            "employee_id": 1,
            "employee_name": "Alice Johnson",
            "timetable": {
                "Monday": [{"time": "09:30-10:00", "event": "Daily Standup"}],
            },
        },
    )
    with patch("app.orchestrator.workflows.requests.get", return_value=fake) as mock_get:
        reply = handle_view_timetable(
            {}, employee_id=1, api_base_url="http://testserver"
        )

    mock_get.assert_called_once_with("http://testserver/api/timetable/1", timeout=10)
    assert "Alice Johnson" in reply
    assert "Daily Standup" in reply


def test_greeting_and_unknown():
    assert "Orchestrate Assistant" in handle_greeting()
    assert "didn't understand" in handle_unknown().lower()


def test_network_error_handled_gracefully():
    with patch(
        "app.orchestrator.workflows.requests.get",
        side_effect=requests.ConnectionError("boom"),
    ):
        reply = handle_view_timetable(
            {}, employee_id=1, api_base_url="http://testserver"
        )
    assert "couldn't reach" in reply.lower()
