"""API blueprints for orchestrate-assistant."""

from flask import Blueprint

api_bp = Blueprint("api", __name__)

from app.api import routes  # noqa: E402, F401
from app.api.agent import agent_bp  # noqa: E402
from app.api.leave import leave_bp  # noqa: E402
from app.api.tickets import tickets_bp  # noqa: E402
from app.api.timetable import timetable_bp  # noqa: E402

__all__ = ["api_bp", "agent_bp", "leave_bp", "tickets_bp", "timetable_bp"]
