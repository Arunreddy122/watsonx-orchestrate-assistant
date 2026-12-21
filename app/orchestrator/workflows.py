"""Intent workflow handlers that call the REST APIs via requests."""

import os
import re
from typing import Callable

import requests

DEFAULT_EMPLOYEE_ID = 1
REQUEST_TIMEOUT = 10

# Simple in-memory session store for pending multi-turn intents keyed by session_id.
SESSION_STORE: dict[str, dict] = {}

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_INT_RE = re.compile(r"#?\s*(\d+)\b")


def _get_api_base_url(api_base_url: str | None = None) -> str:
    if api_base_url:
        return api_base_url.rstrip("/")
    port = os.getenv("PORT", "5000")
    return os.getenv("API_BASE_URL", f"http://127.0.0.1:{port}").rstrip("/")


def get_pending_session(session_id: str) -> dict | None:
    """Return the pending intent state for a session, if any."""
    return SESSION_STORE.get(session_id)


def clear_pending_session(session_id: str) -> None:
    """Remove any pending intent state for a session."""
    SESSION_STORE.pop(session_id, None)


def _save_pending(
    session_id: str, intent: str, entities: dict, missing: str
) -> None:
    SESSION_STORE[session_id] = {
        "intent": intent,
        "entities": dict(entities),
        "missing": missing,
    }


def _extract_error_message(response: requests.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict) and payload.get("error"):
            return str(payload["error"])
    except ValueError:
        pass
    return f"Request failed with status {response.status_code}."


def handle_apply_leave(
    entities: dict,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Apply for leave via POST /api/leave, prompting for missing fields."""
    merged = dict(entities or {})
    emp_id = merged.get("employee_id", employee_id)

    if not merged.get("from_date"):
        _save_pending(session_id, "apply_leave", merged, "from_date")
        return (
            "Sure, I can help you apply for leave. "
            "What dates would you like to take off? (Use YYYY-MM-DD, e.g., 2026-12-28 to 2026-12-30.)"
        )

    if not merged.get("to_date"):
        _save_pending(session_id, "apply_leave", merged, "to_date")
        return (
            f"Got your start date ({merged['from_date']}). "
            "What is the end date for your leave? (Use YYYY-MM-DD.)"
        )

    if not merged.get("reason"):
        _save_pending(session_id, "apply_leave", merged, "reason")
        return (
            f"Thanks! Leave from {merged['from_date']} to {merged['to_date']}. "
            "What is the reason for your leave?"
        )

    url = f"{_get_api_base_url(api_base_url)}/api/leave"
    payload = {
        "employee_id": emp_id,
        "from_date": merged["from_date"],
        "to_date": merged["to_date"],
        "reason": merged["reason"],
    }

    try:
        response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        clear_pending_session(session_id)
        return f"Sorry, I couldn't reach the leave service right now: {exc}"

    clear_pending_session(session_id)

    if response.status_code == 201:
        data = response.json()
        return (
            f"Your leave request (#{data['id']}) from {data['from_date']} to "
            f"{data['to_date']} has been submitted for '{data['reason']}' "
            f"with status: {data['status']}."
        )

    return f"I couldn't submit your leave request: {_extract_error_message(response)}"


def handle_check_leave_status(
    entities: dict,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """List leave requests for an employee via GET /api/leave/<employee_id>."""
    clear_pending_session(session_id)
    emp_id = (entities or {}).get("employee_id", employee_id)
    url = f"{_get_api_base_url(api_base_url)}/api/leave/{emp_id}"

    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        return f"Sorry, I couldn't reach the leave service right now: {exc}"

    if response.status_code == 200:
        leaves = response.json().get("leaves", [])
        if not leaves:
            return f"Employee #{emp_id} has no leave requests yet."
        lines = [
            f"- #{leave['id']}: {leave['from_date']} to {leave['to_date']} "
            f"({leave['reason']}) — {leave['status']}"
            for leave in leaves
        ]
        return "Here are your leave requests:\n" + "\n".join(lines)

    return f"I couldn't retrieve your leave status: {_extract_error_message(response)}"


def handle_raise_ticket(
    entities: dict,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Create a support ticket via POST /api/tickets, prompting for missing fields."""
    merged = dict(entities or {})
    emp_id = merged.get("employee_id", employee_id)

    if not merged.get("title"):
        _save_pending(session_id, "raise_ticket", merged, "title")
        return "I'd be happy to raise a ticket. What should the ticket title be?"

    if not merged.get("description"):
        _save_pending(session_id, "raise_ticket", merged, "description")
        return (
            f"Got it — title: '{merged['title']}'. "
            "Could you briefly describe the issue?"
        )

    url = f"{_get_api_base_url(api_base_url)}/api/tickets"
    payload = {
        "employee_id": emp_id,
        "title": merged["title"],
        "description": merged["description"],
    }

    try:
        response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        clear_pending_session(session_id)
        return f"Sorry, I couldn't reach the ticketing service right now: {exc}"

    clear_pending_session(session_id)

    if response.status_code == 201:
        data = response.json()
        return (
            f"Ticket #{data['id']} ('{data['title']}') has been created "
            f"with status: {data['status']}."
        )

    return f"I couldn't create your ticket: {_extract_error_message(response)}"


def handle_check_ticket_status(
    entities: dict,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Check ticket status via GET /api/tickets/<ticket_id>, prompting if missing."""
    merged = dict(entities or {})
    ticket_id = merged.get("ticket_id")

    if ticket_id is None:
        _save_pending(session_id, "check_ticket_status", merged, "ticket_id")
        return "Sure! What is the ticket ID you'd like me to check?"

    url = f"{_get_api_base_url(api_base_url)}/api/tickets/{ticket_id}"

    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        clear_pending_session(session_id)
        return f"Sorry, I couldn't reach the ticketing service right now: {exc}"

    clear_pending_session(session_id)

    if response.status_code == 200:
        data = response.json()
        return (
            f"Ticket #{data['id']} ('{data['title']}') is currently "
            f"{data['status']}. Details: {data['description']}"
        )

    if response.status_code == 404:
        return f"I couldn't find ticket #{ticket_id}."

    return f"I couldn't check ticket #{ticket_id}: {_extract_error_message(response)}"


def handle_view_timetable(
    entities: dict,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Fetch weekly timetable via GET /api/timetable/<employee_id>."""
    clear_pending_session(session_id)
    emp_id = (entities or {}).get("employee_id", employee_id)
    url = f"{_get_api_base_url(api_base_url)}/api/timetable/{emp_id}"

    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        return f"Sorry, I couldn't reach the timetable service right now: {exc}"

    if response.status_code == 200:
        data = response.json()
        timetable = data.get("timetable", {})
        lines = [f"Weekly timetable for {data.get('employee_name', f'Employee #{emp_id}')}:"]
        for day, events in timetable.items():
            event_summary = ", ".join(
                f"{item['time']} {item['event']}" for item in events
            )
            lines.append(f"- {day}: {event_summary}")
        return "\n".join(lines)

    return f"I couldn't load your timetable: {_extract_error_message(response)}"


def handle_greeting(
    entities: dict | None = None,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Return a friendly greeting."""
    return (
        "Hello! I'm your Orchestrate Assistant. I can help you apply for leave, "
        "check leave status, raise or track support tickets, and view your weekly timetable."
    )


def handle_unknown(
    entities: dict | None = None,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Return a polite fallback response for unrecognized intents."""
    return (
        "Sorry, I didn't understand that. You can ask me to apply for leave, "
        "check leave status, raise a ticket, check ticket status, or view your timetable."
    )


WORKFLOW_HANDLERS: dict[str, Callable[..., str]] = {
    "apply_leave": handle_apply_leave,
    "check_leave_status": handle_check_leave_status,
    "raise_ticket": handle_raise_ticket,
    "check_ticket_status": handle_check_ticket_status,
    "view_timetable": handle_view_timetable,
    "greeting": handle_greeting,
    "unknown": handle_unknown,
}


def run_workflow(
    intent: str,
    entities: dict | None = None,
    session_id: str = "default",
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str:
    """Dispatch an intent to its matching workflow function."""
    handler = WORKFLOW_HANDLERS.get(intent, handle_unknown)
    return handler(
        entities or {},
        session_id=session_id,
        employee_id=employee_id,
        api_base_url=api_base_url,
    )


def resume_pending(
    session_id: str,
    message: str,
    extracted_entities: dict | None = None,
    employee_id: int = DEFAULT_EMPLOYEE_ID,
    api_base_url: str | None = None,
) -> str | None:
    """Fill missing slots for a pending session from the user's reply and continue."""
    pending = get_pending_session(session_id)
    if pending is None:
        return None

    intent = pending["intent"]
    entities = dict(pending["entities"])
    missing = pending["missing"]
    text = (message or "").strip()

    for key, value in (extracted_entities or {}).items():
        if value is not None and not entities.get(key):
            entities[key] = value

    if missing in ("from_date", "to_date"):
        dates = _ISO_DATE_RE.findall(text)
        if missing == "from_date":
            if len(dates) >= 2:
                entities["from_date"] = dates[0]
                entities["to_date"] = dates[1]
            elif len(dates) == 1:
                entities["from_date"] = dates[0]
        elif missing == "to_date" and dates:
            entities["to_date"] = dates[0]
    elif missing == "ticket_id" and entities.get("ticket_id") is None:
        match = _INT_RE.search(text)
        if match:
            entities["ticket_id"] = int(match.group(1))
    elif missing in ("reason", "title", "description") and not entities.get(missing):
        if text:
            entities[missing] = text

    return run_workflow(
        intent,
        entities,
        session_id=session_id,
        employee_id=employee_id,
        api_base_url=api_base_url,
    )
