"""Pytest suite for agent_assist helpers and /api/agent AI endpoints."""

from unittest.mock import MagicMock, patch

import pytest

from app import create_app
from app.models import Employee, db
from app.orchestrator.agent_assist import suggest_reply, summarize
from app.orchestrator.workflows import SESSION_STORE


def _set_watsonx_env(monkeypatch):
    monkeypatch.setenv("WATSONX_API_KEY", "test-api-key")
    monkeypatch.setenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "test-project-id")
    monkeypatch.setenv("WATSONX_MODEL_ID", "ibm/granite-3-8b-instruct")


def _clear_watsonx_env(monkeypatch):
    for var in ("WATSONX_API_KEY", "WATSONX_URL", "WATSONX_PROJECT_ID", "WATSONX_MODEL_ID"):
        monkeypatch.delenv(var, raising=False)


SAMPLE_CONVERSATION = [
    {
        "message": "raise a ticket, laptop not starting",
        "reply": "Got it — title: 'laptop not starting'. Could you briefly describe the issue?",
        "intent": "raise_ticket",
        "entities": {"title": "laptop not starting"},
    },
]


@pytest.fixture()
def client():
    SESSION_STORE.clear()
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )
    with app.app_context():
        db.session.add(Employee(name="Alice Johnson", email="alice@example.com"))
        db.session.commit()
    yield app.test_client()
    SESSION_STORE.clear()


def test_suggest_reply_watsonx_success(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = (
        "Thank you for letting us know! I'll help get your laptop issue resolved shortly."
    )

    with (
        patch("ibm_watsonx_ai.Credentials") as mock_creds,
        patch(
            "ibm_watsonx_ai.foundation_models.ModelInference",
            return_value=fake_model,
        ) as mock_cls,
    ):
        result = suggest_reply(SAMPLE_CONVERSATION)

    assert result["source"] == "watsonx"
    assert "laptop" in result["reply"].lower()
    mock_creds.assert_called_once_with(
        url="https://us-south.ml.cloud.ibm.com", api_key="test-api-key"
    )
    params = mock_cls.call_args.kwargs["params"]
    assert params["temperature"] <= 0.2
    assert params["max_new_tokens"] <= 200


def test_suggest_reply_fallback_on_missing_creds_and_exception(monkeypatch):
    _clear_watsonx_env(monkeypatch)
    res_missing = suggest_reply(SAMPLE_CONVERSATION)
    assert res_missing["source"] == "fallback"
    assert "laptop not starting" in res_missing["reply"]

    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.side_effect = RuntimeError("watsonx down")
    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch(
            "ibm_watsonx_ai.foundation_models.ModelInference",
            return_value=fake_model,
        ),
    ):
        res_err = suggest_reply(SAMPLE_CONVERSATION)
    assert res_err["source"] == "fallback"
    assert "laptop not starting" in res_err["reply"]


def test_summarize_watsonx_success(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = (
        "Issue: Employee's laptop is not starting.\n"
        "Status: Assistant requested a brief description.\n"
        "Extra line should be ignored."
    )

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch(
            "ibm_watsonx_ai.foundation_models.ModelInference",
            return_value=fake_model,
        ) as mock_cls,
    ):
        result = summarize(SAMPLE_CONVERSATION)

    assert result["source"] == "watsonx"
    lines = result["summary"].splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("Issue:")
    assert lines[1].startswith("Status:")
    assert mock_cls.call_args.kwargs["params"]["temperature"] <= 0.2


def test_summarize_fallback_uses_intent_and_entities(monkeypatch):
    _clear_watsonx_env(monkeypatch)
    result = summarize(SAMPLE_CONVERSATION)
    assert result["source"] == "fallback"
    lines = result["summary"].splitlines()
    assert len(lines) == 2
    assert "title=laptop not starting" in lines[0]
    assert "support ticket" in lines[0].lower()
    assert lines[1].startswith("Status:")


def test_agent_endpoints_with_session_id_and_mocked_watsonx(client, monkeypatch):
    client.post(
        "/chat",
        json={
            "message": "check status of ticket #4",
            "session_id": "assist-s1",
            "employee_id": 1,
        },
    )

    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.side_effect = [
        "I'm checking ticket #4 for you right now and will update you shortly.",
        "Issue: Checking ticket #4 status.\nStatus: Pending agent review.",
    ]

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch(
            "ibm_watsonx_ai.foundation_models.ModelInference",
            return_value=fake_model,
        ),
    ):
        reply_res = client.post("/api/agent/suggest-reply", json={"session_id": "assist-s1"})
        sum_res = client.post("/api/agent/summary", json={"session_id": "assist-s1"})

    assert reply_res.status_code == 200
    assert reply_res.get_json()["source"] == "watsonx"
    assert reply_res.get_json()["session_id"] == "assist-s1"

    assert sum_res.status_code == 200
    assert sum_res.get_json()["source"] == "watsonx"
    assert len(sum_res.get_json()["summary"].splitlines()) == 2


def test_agent_endpoints_inline_and_errors(client, monkeypatch):
    _clear_watsonx_env(monkeypatch)

    inline_reply = client.post(
        "/api/agent/suggest-reply",
        json={"conversation": SAMPLE_CONVERSATION},
    )
    assert inline_reply.status_code == 200
    assert inline_reply.get_json()["source"] == "fallback"

    inline_sum = client.post(
        "/api/agent/summary",
        json={"conversation": SAMPLE_CONVERSATION},
    )
    assert inline_sum.status_code == 200
    assert inline_sum.get_json()["source"] == "fallback"

    assert client.post("/api/agent/suggest-reply", json={}).status_code == 400
    assert client.post("/api/agent/summary", json={"conversation": []}).status_code == 400
    assert (
        client.post("/api/agent/suggest-reply", json={"session_id": "unknown-s"}).status_code
        == 404
    )
    assert (
        client.post("/api/agent/summary", json={"session_id": "unknown-s"}).status_code
        == 404
    )
