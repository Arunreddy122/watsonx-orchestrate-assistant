"""Support tickets REST API blueprint."""

import logging

from flask import Blueprint, jsonify, request

from app.models import Employee, Ticket, db
from app.utils import (
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
    parse_positive_int,
    sanitize_text,
)

logger = logging.getLogger(__name__)

tickets_bp = Blueprint("tickets", __name__, url_prefix="/api/tickets")


def _serialize_ticket(ticket: Ticket) -> dict:
    return {
        "id": ticket.id,
        "employee_id": ticket.employee_id,
        "title": ticket.title,
        "description": ticket.description,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat(),
    }


@tickets_bp.post("")
def create_ticket():
    """Raise a new support ticket for an employee."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    required_fields = ("employee_id", "title", "description")
    missing = [f for f in required_fields if f not in data]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}."}), 400

    employee_id = parse_positive_int(data["employee_id"])
    if employee_id is None:
        return jsonify({"error": "employee_id must be a positive integer."}), 400

    title, err = sanitize_text(
        data["title"], max_length=MAX_TITLE_LENGTH, collapse_whitespace=True
    )
    if err:
        return jsonify({"error": f"title {err}"}), 400

    description, err = sanitize_text(
        data["description"], max_length=MAX_DESCRIPTION_LENGTH
    )
    if err:
        return jsonify({"error": f"description {err}"}), 400

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        logger.info("Ticket creation rejected: employee_id=%s not found.", employee_id)
        return jsonify({"error": f"Employee {employee_id} not found."}), 404

    try:
        ticket = Ticket(
            employee_id=employee_id,
            title=title,
            description=description,
        )
        db.session.add(ticket)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Database error creating ticket for employee_id=%s.", employee_id)
        return jsonify({"error": "Failed to save ticket. Please try again."}), 500

    logger.info("Created ticket id=%s for employee_id=%s.", ticket.id, employee_id)
    return jsonify(_serialize_ticket(ticket)), 201


@tickets_bp.get("/<int:ticket_id>")
def get_ticket(ticket_id: int):
    """Return status and details for a support ticket."""
    ticket = db.session.get(Ticket, ticket_id)
    if ticket is None:
        logger.info("Ticket lookup failed: ticket_id=%s not found.", ticket_id)
        return jsonify({"error": f"Ticket {ticket_id} not found."}), 404

    logger.info("Fetched ticket id=%s (status=%s).", ticket.id, ticket.status)
    return jsonify(_serialize_ticket(ticket)), 200
