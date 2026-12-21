"""Chat router blueprint exposing POST /chat."""

import json
import logging

from flask import Blueprint, jsonify, request

from app.models import ChatLog, db
from app.orchestrator.classifier import classify
from app.orchestrator.workflows import (
    DEFAULT_EMPLOYEE_ID,
    get_pending_session,
    resume_pending,
    run_workflow,
)
from app.utils import (
    MAX_MESSAGE_LENGTH,
    parse_positive_int,
    sanitize_session_id,
    sanitize_text,
)

logger = logging.getLogger(__name__)

chat_bp = Blueprint("chat", __name__)


def _save_chat_log(
    session_id: str,
    message: str,
    intent: str,
    entities: dict,
    reply: str,
    source: str,
) -> None:
    try:
        log = ChatLog(
            session_id=session_id,
            message=message,
            intent=intent,
            entities_json=json.dumps(entities),
            reply=reply,
            source=source,
        )
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Failed to save chat exchange to ChatLog.")


@chat_bp.post("/chat")
def chat():
    """Classify a chat message, run the matching workflow, and log the exchange."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    message, err = sanitize_text(data.get("message"), max_length=MAX_MESSAGE_LENGTH)
    if err:
        return jsonify({"error": f"message {err}"}), 400

    session_id, err = sanitize_session_id(data.get("session_id"))
    if err:
        return jsonify({"error": err}), 400

    raw_employee_id = data.get("employee_id")
    if raw_employee_id is None:
        employee_id = DEFAULT_EMPLOYEE_ID
    else:
        employee_id = parse_positive_int(raw_employee_id)
        if employee_id is None:
            return jsonify({"error": "employee_id must be a positive integer."}), 400

    intent = "unknown"
    entities: dict = {}
    source = "fallback"

    try:
        logger.info(
            "Received /chat request (session_id=%s, employee_id=%s, message_len=%d)",
            session_id,
            employee_id,
            len(message),
        )

        classification = classify(message)
        intent = classification["intent"]
        entities = dict(classification.get("entities", {}))
        source = classification.get("source", "fallback")

        pending = get_pending_session(session_id)
        if pending is not None and intent in ("unknown", pending["intent"]):
            logger.info(
                "Resuming pending session (session_id=%s, pending_intent=%s, missing=%s)",
                session_id,
                pending["intent"],
                pending["missing"],
            )
            intent = pending["intent"]
            merged_entities = dict(pending["entities"])
            for key, value in entities.items():
                if value is not None and not merged_entities.get(key):
                    merged_entities[key] = value
            reply = resume_pending(
                session_id,
                message,
                extracted_entities=entities,
                employee_id=employee_id,
            )
            updated_pending = get_pending_session(session_id)
            if updated_pending is not None:
                entities = dict(updated_pending["entities"])
            else:
                entities = merged_entities
        else:
            logger.info(
                "Dispatching workflow (session_id=%s, intent=%s, source=%s)",
                session_id,
                intent,
                source,
            )
            reply = run_workflow(
                intent,
                entities,
                session_id=session_id,
                employee_id=employee_id,
            )

        _save_chat_log(session_id, message, intent, entities, reply, source)

        return (
            jsonify(
                {
                    "reply": reply,
                    "intent": intent,
                    "entities": entities,
                    "source": source,
                }
            ),
            200,
        )
    except Exception:
        logger.exception(
            "Unexpected error handling /chat (session_id=%s, employee_id=%s)",
            session_id,
            employee_id,
        )
        fallback_reply = (
            "Sorry, something went wrong while processing your request. "
            "Please try again."
        )
        _save_chat_log(session_id, message, intent, entities, fallback_reply, source)
        return (
            jsonify(
                {
                    "reply": fallback_reply,
                    "intent": intent,
                    "entities": entities,
                    "source": source,
                }
            ),
            500,
        )
