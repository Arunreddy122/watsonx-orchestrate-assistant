"""SQLAlchemy database instance and models for orchestrate-assistant."""

from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Employee(db.Model):
    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)

    leave_requests = db.relationship(
        "LeaveRequest", back_populates="employee", cascade="all, delete-orphan"
    )
    tickets = db.relationship(
        "Ticket", back_populates="employee", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Employee id={self.id} name={self.name!r} email={self.email!r}>"


class LeaveRequest(db.Model):
    __tablename__ = "leave_requests"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False
    )
    from_date = db.Column(db.Date, nullable=False)
    to_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(
        db.String(32), nullable=False, default="Pending", server_default="Pending"
    )

    employee = db.relationship("Employee", back_populates="leave_requests")

    def __repr__(self) -> str:
        return (
            f"<LeaveRequest id={self.id} employee_id={self.employee_id} "
            f"{self.from_date}..{self.to_date} status={self.status!r}>"
        )


class Ticket(db.Model):
    __tablename__ = "tickets"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False
    )
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(
        db.String(32), nullable=False, default="Open", server_default="Open"
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_utcnow
    )

    employee = db.relationship("Employee", back_populates="tickets")

    def __repr__(self) -> str:
        return (
            f"<Ticket id={self.id} employee_id={self.employee_id} "
            f"title={self.title!r} status={self.status!r}>"
        )


class ChatLog(db.Model):
    __tablename__ = "chat_logs"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.String(100),
        nullable=False,
        default="default",
        server_default="default",
        index=True,
    )
    message = db.Column(db.Text, nullable=False)
    intent = db.Column(db.String(100), nullable=True)
    entities_json = db.Column(db.Text, nullable=True)
    reply = db.Column(db.Text, nullable=True)
    source = db.Column(db.String(64), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_utcnow
    )

    def __repr__(self) -> str:
        return (
            f"<ChatLog id={self.id} session_id={self.session_id!r} "
            f"intent={self.intent!r} source={self.source!r}>"
        )
