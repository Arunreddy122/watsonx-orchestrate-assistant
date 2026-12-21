"""Agent dashboard REST API blueprint."""

import json
import logging

from flask import Blueprint, jsonify, request

from app.models import ChatLog, Ticket, db
from app.orchestrator.agent_assist import suggest_reply, summarize
from app.utils import MAX_MESSAGE_LENGTH, sanitize_session_id, sanitize_text

logger = logging.getLogger(__name__)

ALLOWED_TICKET_STATUSES = ("Open", "In Progress", "Resolved")

agent_bp = Blueprint("agent", __name__, url_prefix="/api/agent")


def _parse_entities(entities_json: str | None) -> dict:
    if not entities_json:
        return {}
    try:
        parsed = json.loads(entities_json)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _serialize_chat_log(log: ChatLog) -> dict:
    return {
        "id": log.id,
        "session_id": log.session_id,
        "message": log.message,
        "reply": log.reply,
        "intent": log.intent,
        "entities": _parse_entities(log.entities_json),
        "source": log.source,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


def _serialize_open_ticket(ticket: Ticket) -> dict:
    return {
        "id": ticket.id,
        "employee_id": ticket.employee_id,
        "employee_name": ticket.employee.name if ticket.employee else None,
        "title": ticket.title,
        "description": ticket.description,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
    }


@agent_bp.get("/conversations")
def list_conversations():
    """List all conversations grouped by session_id along with open tickets."""
    logs = ChatLog.query.order_by(ChatLog.id.desc()).all()

    grouped: dict[str, dict] = {}
    for log in logs:
        sid = log.session_id or "default"
        if sid not in grouped:
            grouped[sid] = {
                "session_id": sid,
                "message_count": 0,
                "last_message": log.message,
                "last_reply": log.reply,
                "last_intent": log.intent,
                "last_source": log.source,
                "last_updated": log.created_at.isoformat() if log.created_at else None,
            }
        grouped[sid]["message_count"] += 1

    open_tickets = (
        Ticket.query.filter_by(status="Open").order_by(Ticket.id.desc()).all()
    )

    logger.info(
        "Agent dashboard listed %d conversation(s) and %d open ticket(s).",
        len(grouped),
        len(open_tickets),
    )

    return (
        jsonify(
            {
                "conversations": list(grouped.values()),
                "open_tickets": [_serialize_open_ticket(t) for t in open_tickets],
            }
        ),
        200,
    )


@agent_bp.get("/conversations/<session_id>")
def get_conversation(session_id: str):
    """Return all messages in chronological order for a given session_id."""
    cleaned_id, err = sanitize_session_id(session_id)
    if err or not cleaned_id:
        return jsonify({"error": err or "Invalid session_id."}), 400

    logs = (
        ChatLog.query.filter_by(session_id=cleaned_id)
        .order_by(ChatLog.id.asc())
        .all()
    )
    if not logs:
        return jsonify({"error": f"Conversation '{cleaned_id}' not found."}), 404

    logger.info(
        "Agent dashboard fetched %d message(s) for session_id=%s.",
        len(logs),
        cleaned_id,
    )

    return (
        jsonify(
            {
                "session_id": cleaned_id,
                "message_count": len(logs),
                "messages": [_serialize_chat_log(log) for log in logs],
            }
        ),
        200,
    )


def _resolve_conversation_from_request():
    """Load conversation messages from either session_id or inline conversation list.

    Returns ``(session_id, messages, error_response)``.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, None, (jsonify({"error": "Request body must be valid JSON."}), 400)

    if "session_id" in data and data["session_id"] is not None:
        cleaned_id, err = sanitize_session_id(data["session_id"])
        if err or not cleaned_id:
            return None, None, (jsonify({"error": err or "Invalid session_id."}), 400)
        logs = (
            ChatLog.query.filter_by(session_id=cleaned_id)
            .order_by(ChatLog.id.asc())
            .all()
        )
        if not logs:
            return (
                None,
                None,
                (jsonify({"error": f"Conversation '{cleaned_id}' not found."}), 404),
            )
        return cleaned_id, [_serialize_chat_log(log) for log in logs], None

    if "conversation" in data:
        conv = data["conversation"]
        if not isinstance(conv, list) or not conv:
            return (
                None,
                None,
                (jsonify({"error": "conversation must be a non-empty list."}), 400),
            )
        return None, conv, None

    return (
        None,
        None,
        (
            jsonify({"error": "Provide either 'session_id' or 'conversation'."}),
            400,
        ),
    )


@agent_bp.post("/suggest-reply")
def agent_suggest_reply():
    """Suggest a short, polite reply for a conversation."""
    session_id, conversation, error_resp = _resolve_conversation_from_request()
    if error_resp is not None:
        return error_resp

    result = suggest_reply(conversation)
    payload = {"reply": result["reply"], "source": result["source"]}
    if session_id:
        payload["session_id"] = session_id

    logger.info(
        "Agent suggest-reply generated (session_id=%s, source=%s).",
        session_id or "inline",
        result["source"],
    )
    return jsonify(payload), 200


@agent_bp.post("/summary")
def agent_summary():
    """Return a 2-line summary of a conversation."""
    session_id, conversation, error_resp = _resolve_conversation_from_request()
    if error_resp is not None:
        return error_resp

    result = summarize(conversation)
    payload = {"summary": result["summary"], "source": result["source"]}
    if session_id:
        payload["session_id"] = session_id

    logger.info(
        "Agent summary generated (session_id=%s, source=%s).",
        session_id or "inline",
        result["source"],
    )
    return jsonify(payload), 200


@agent_bp.post("/reply")
def agent_send_reply():
    """Save a human agent's reply into ChatLog for a conversation session."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    session_id, err = sanitize_session_id(data.get("session_id"))
    if err or not session_id:
        return jsonify({"error": err or "Invalid session_id."}), 400

    reply_text, err = sanitize_text(data.get("reply"), max_length=MAX_MESSAGE_LENGTH)
    if err:
        return jsonify({"error": f"reply {err}"}), 400

    try:
        log = ChatLog(
            session_id=session_id,
            message="",
            intent="agent_reply",
            entities_json="{}",
            reply=reply_text,
            source="agent",
        )
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Failed to save agent reply for session_id=%s.", session_id)
        return jsonify({"error": "Failed to save agent reply. Please try again."}), 500

    logger.info("Saved human agent reply id=%s for session_id=%s.", log.id, session_id)
    return jsonify(_serialize_chat_log(log)), 201


@agent_bp.patch("/tickets/<int:ticket_id>/status")
def agent_update_ticket_status(ticket_id: int):
    """Update a support ticket's status (Open, In Progress, Resolved)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    status = data.get("status")
    if not isinstance(status, str) or status.strip() not in ALLOWED_TICKET_STATUSES:
        return (
            jsonify(
                {
                    "error": (
                        f"status must be one of: {', '.join(ALLOWED_TICKET_STATUSES)}."
                    )
                }
            ),
            400,
        )
    status = status.strip()

    ticket = db.session.get(Ticket, ticket_id)
    if ticket is None:
        return jsonify({"error": f"Ticket {ticket_id} not found."}), 404

    try:
        ticket.status = status
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Failed to update status for ticket_id=%s.", ticket_id)
        return jsonify({"error": "Failed to update ticket status."}), 500

    logger.info("Updated ticket id=%s status to %r.", ticket.id, ticket.status)
    return jsonify(_serialize_open_ticket(ticket)), 200
