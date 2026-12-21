"""Tests for the leave, tickets, and timetable REST API blueprints."""

import pytest

from app import create_app
from app.models import Employee, db


@pytest.fixture()
def client():
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    with app.app_context():
        emp = Employee(name="Alice Johnson", email="alice@example.com")
        db.session.add(emp)
        db.session.commit()
    return app.test_client()


def test_leave_create_and_list(client):
    res = client.post(
        "/api/leave",
        json={
            "employee_id": 1,
            "from_date": "2026-12-28",
            "to_date": "2026-12-30",
            "reason": "Year-end vacation",
        },
    )
    assert res.status_code == 201
    body = res.get_json()
    assert body["employee_id"] == 1
    assert body["status"] == "Pending"

    list_res = client.get("/api/leave/1")
    assert list_res.status_code == 200
    assert len(list_res.get_json()["leaves"]) == 1


def test_leave_validation_and_not_found(client):
    assert client.post("/api/leave", json={"employee_id": 1}).status_code == 400
    assert (
        client.post(
            "/api/leave",
            json={
                "employee_id": 1,
                "from_date": "2026-12-30",
                "to_date": "2026-12-28",
                "reason": "Reversed dates",
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/leave",
            json={
                "employee_id": 999,
                "from_date": "2026-12-28",
                "to_date": "2026-12-29",
                "reason": "Ghost employee",
            },
        ).status_code
        == 404
    )
    assert client.get("/api/leave/999").status_code == 404


def test_tickets_create_and_get(client):
    res = client.post(
        "/api/tickets",
        json={
            "employee_id": 1,
            "title": "Monitor flickering",
            "description": "External display flickers over HDMI.",
        },
    )
    assert res.status_code == 201
    ticket_id = res.get_json()["id"]
    assert res.get_json()["status"] == "Open"

    get_res = client.get(f"/api/tickets/{ticket_id}")
    assert get_res.status_code == 200
    assert get_res.get_json()["title"] == "Monitor flickering"


def test_tickets_validation_and_not_found(client):
    assert client.post("/api/tickets", json={"title": "Incomplete"}).status_code == 400
    assert (
        client.post(
            "/api/tickets",
            json={
                "employee_id": 999,
                "title": "No employee",
                "description": "Missing user.",
            },
        ).status_code
        == 404
    )
    assert client.get("/api/tickets/999").status_code == 404


def test_timetable_get_and_not_found(client):
    res = client.get("/api/timetable/1")
    assert res.status_code == 200
    body = res.get_json()
    assert body["employee_id"] == 1
    assert "Monday" in body["timetable"]
    assert "Friday" in body["timetable"]

    assert client.get("/api/timetable/999").status_code == 404
