"""Leave management REST API blueprint."""

import logging

from flask import Blueprint, jsonify, request

from app.models import Employee, LeaveRequest, db
from app.utils import (
    MAX_REASON_LENGTH,
    parse_iso_date,
    parse_positive_int,
    sanitize_text,
)

logger = logging.getLogger(__name__)

leave_bp = Blueprint("leave", __name__, url_prefix="/api/leave")


def _serialize_leave(leave: LeaveRequest) -> dict:
    return {
        "id": leave.id,
        "employee_id": leave.employee_id,
        "from_date": leave.from_date.isoformat(),
        "to_date": leave.to_date.isoformat(),
        "reason": leave.reason,
        "status": leave.status,
    }


@leave_bp.post("")
def apply_leave():
    """Apply for leave for an employee."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    required_fields = ("employee_id", "from_date", "to_date", "reason")
    missing = [f for f in required_fields if f not in data]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}."}), 400

    employee_id = parse_positive_int(data["employee_id"])
    if employee_id is None:
        return jsonify({"error": "employee_id must be a positive integer."}), 400

    from_date = parse_iso_date(data["from_date"])
    if from_date is None:
        return jsonify({"error": "from_date must be a valid YYYY-MM-DD date."}), 400

    to_date = parse_iso_date(data["to_date"])
    if to_date is None:
        return jsonify({"error": "to_date must be a valid YYYY-MM-DD date."}), 400

    if to_date < from_date:
        return jsonify({"error": "to_date cannot be earlier than from_date."}), 400

    reason, err = sanitize_text(
        data["reason"], max_length=MAX_REASON_LENGTH, collapse_whitespace=True
    )
    if err:
        return jsonify({"error": f"reason {err}"}), 400

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        logger.info("Leave request rejected: employee_id=%s not found.", employee_id)
        return jsonify({"error": f"Employee {employee_id} not found."}), 404

    try:
        leave = LeaveRequest(
            employee_id=employee_id,
            from_date=from_date,
            to_date=to_date,
            reason=reason,
        )
        db.session.add(leave)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Database error creating leave request for employee_id=%s.", employee_id)
        return jsonify({"error": "Failed to save leave request. Please try again."}), 500

    logger.info(
        "Created leave request id=%s for employee_id=%s (%s to %s).",
        leave.id,
        employee_id,
        from_date.isoformat(),
        to_date.isoformat(),
    )
    return jsonify(_serialize_leave(leave)), 201


@leave_bp.get("/<int:employee_id>")
def list_leaves(employee_id: int):
    """List leave requests for an employee."""
    employee = db.session.get(Employee, employee_id)
    if employee is None:
        logger.info("Leave list requested for missing employee_id=%s.", employee_id)
        return jsonify({"error": f"Employee {employee_id} not found."}), 404

    leaves = (
        LeaveRequest.query.filter_by(employee_id=employee_id)
        .order_by(LeaveRequest.id.asc())
        .all()
    )
    logger.info("Listed %d leave request(s) for employee_id=%s.", len(leaves), employee_id)
    return (
        jsonify(
            {
                "employee_id": employee_id,
                "leaves": [_serialize_leave(leave) for leave in leaves],
            }
        ),
        200,
    )
