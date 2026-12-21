"""Tests for the /health endpoint."""

from app import create_app


def test_health_endpoint():
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    client = app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_index_serves_chat_ui():
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Orchestrate Assistant" in html
    assert "Apply for leave" in html
    assert "Raise a ticket" in html
    assert "My timetable" in html
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/chat.js").status_code == 200
