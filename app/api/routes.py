"""HTTP route handlers for the API blueprint."""

from flask import jsonify, render_template

from app.api import api_bp


@api_bp.get("/")
def index():
    """Serve the single-page chat UI."""
    return render_template("index.html")


@api_bp.get("/agent")
def agent_dashboard():
    """Serve the agent dashboard UI."""
    return render_template("agent.html")


@api_bp.get("/health")
def health():
    """Return service health status."""
    return jsonify({"status": "ok"}), 200
