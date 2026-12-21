"""orchestrate-assistant Flask application factory."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from sqlalchemy import inspect, text

from app.models import db

BASE_DIR = Path(__file__).resolve().parent.parent


def _register_error_handlers(app: Flask) -> None:
    logger = logging.getLogger(__name__)

    @app.errorhandler(404)
    def handle_not_found(error):
        if request.path.startswith("/api/") or request.path == "/chat":
            return jsonify({"error": f"Endpoint '{request.path}' was not found."}), 404
        return error

    @app.errorhandler(405)
    def handle_method_not_allowed(error):
        if request.path.startswith("/api/") or request.path == "/chat":
            return (
                jsonify(
                    {
                        "error": (
                            f"HTTP method {request.method} is not allowed "
                            f"for '{request.path}'."
                        )
                    }
                ),
                405,
            )
        return error

    @app.errorhandler(500)
    def handle_internal_error(error):
        logger.exception("Unhandled server error on %s %s", request.method, request.path)
        return jsonify({"error": "An unexpected server error occurred."}), 500


def create_app(config_override: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    load_dotenv(BASE_DIR / ".env")

    app = Flask(__name__)

    default_db_path = BASE_DIR / "orchestrate_assistant.db"
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-secret-key"),
        SQLALCHEMY_DATABASE_URI=os.getenv(
            "DATABASE_URL", f"sqlite:///{default_db_path.as_posix()}"
        ),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )

    if config_override:
        app.config.update(config_override)

    db.init_app(app)

    from app.api import agent_bp, api_bp, leave_bp, tickets_bp, timetable_bp
    from app.orchestrator.router import chat_bp

    app.register_blueprint(api_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(leave_bp)
    app.register_blueprint(tickets_bp)
    app.register_blueprint(timetable_bp)
    app.register_blueprint(chat_bp)

    _register_error_handlers(app)

    with app.app_context():
        db.create_all()
        _ensure_chat_log_session_id()

    return app


def _ensure_chat_log_session_id() -> None:
    """Add session_id column to existing chat_logs tables if missing."""
    inspector = inspect(db.engine)
    if "chat_logs" not in inspector.get_table_names():
        return
    columns = {col["name"] for col in inspector.get_columns("chat_logs")}
    if "session_id" not in columns:
        db.session.execute(
            text(
                "ALTER TABLE chat_logs "
                "ADD COLUMN session_id VARCHAR(100) NOT NULL DEFAULT 'default'"
            )
        )
        db.session.commit()
