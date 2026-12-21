"""Employee timetable REST API blueprint."""

import logging

from flask import Blueprint, jsonify

from app.models import Employee, db

logger = logging.getLogger(__name__)

timetable_bp = Blueprint("timetable", __name__, url_prefix="/api/timetable")

DEFAULT_WEEKLY_TIMETABLE = {
    "Monday": [
        {"time": "09:30-10:00", "event": "Daily Standup"},
        {"time": "10:30-12:00", "event": "Deep Work / Development"},
        {"time": "14:00-15:00", "event": "Sprint Planning"},
    ],
    "Tuesday": [
        {"time": "09:30-10:00", "event": "Daily Standup"},
        {"time": "11:00-12:00", "event": "Architecture Review"},
        {"time": "15:00-16:00", "event": "Code Reviews"},
    ],
    "Wednesday": [
        {"time": "09:30-10:00", "event": "Daily Standup"},
        {"time": "10:00-12:30", "event": "Focus Block"},
        {"time": "14:00-14:45", "event": "Team Sync"},
    ],
    "Thursday": [
        {"time": "09:30-10:00", "event": "Daily Standup"},
        {"time": "11:00-12:00", "event": "QA & Bug Triage"},
        {"time": "16:00-16:30", "event": "1:1 Check-in"},
    ],
    "Friday": [
        {"time": "09:30-10:00", "event": "Daily Standup"},
        {"time": "11:00-12:00", "event": "Demo / Knowledge Sharing"},
        {"time": "15:00-15:45", "event": "Sprint Retrospective"},
    ],
}


@timetable_bp.get("/<int:employee_id>")
def get_timetable(employee_id: int):
    """Return a hardcoded weekly timetable for an employee."""
    employee = db.session.get(Employee, employee_id)
    if employee is None:
        logger.info("Timetable requested for missing employee_id=%s.", employee_id)
        return jsonify({"error": f"Employee {employee_id} not found."}), 404

    logger.info("Returned weekly timetable for employee_id=%s.", employee_id)
    return (
        jsonify(
            {
                "employee_id": employee.id,
                "employee_name": employee.name,
                "timetable": DEFAULT_WEEKLY_TIMETABLE,
            }
        ),
        200,
    )
