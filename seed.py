"""Database initialization and seed script for orchestrate-assistant."""

from app import create_app
from app.models import Employee, Ticket, db

SAMPLE_EMPLOYEES = [
    {"name": "Alice Johnson", "email": "alice.johnson@example.com"},
    {"name": "Bob Smith", "email": "bob.smith@example.com"},
    {"name": "Carol Patel", "email": "carol.patel@example.com"},
]

SAMPLE_TICKETS = [
    {
        "employee_email": "alice.johnson@example.com",
        "title": "VPN access issue",
        "description": "Unable to connect to corporate VPN from home network.",
    },
    {
        "employee_email": "bob.smith@example.com",
        "title": "Laptop battery replacement",
        "description": "Battery drains completely in under 45 minutes.",
    },
    {
        "employee_email": "carol.patel@example.com",
        "title": "Email alias request",
        "description": "Please add a team alias for project notifications.",
    },
]


def seed() -> None:
    """Create database tables and populate 3 sample employees and 3 sample tickets."""
    app = create_app()
    with app.app_context():
        db.create_all()

        employees_by_email: dict[str, Employee] = {}
        for emp_data in SAMPLE_EMPLOYEES:
            employee = Employee.query.filter_by(email=emp_data["email"]).first()
            if employee is None:
                employee = Employee(**emp_data)
                db.session.add(employee)
                db.session.flush()
            employees_by_email[emp_data["email"]] = employee

        for ticket_data in SAMPLE_TICKETS:
            employee = employees_by_email[ticket_data["employee_email"]]
            existing = Ticket.query.filter_by(
                employee_id=employee.id, title=ticket_data["title"]
            ).first()
            if existing is None:
                ticket = Ticket(
                    employee_id=employee.id,
                    title=ticket_data["title"],
                    description=ticket_data["description"],
                )
                db.session.add(ticket)

        db.session.commit()
        print("Database seeded successfully.")


if __name__ == "__main__":
    seed()
