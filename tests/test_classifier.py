"""Pytest suite for the fallback rule-based intent classifier."""

from unittest.mock import MagicMock, patch

import pytest

from app.orchestrator.classifier import ALLOWED_INTENTS, classify


@pytest.mark.parametrize(
    "message,expected_intent",
    [
        # apply_leave (3+)
        ("I want to apply for leave from 2026-12-28 to 2026-12-30 because family trip", "apply_leave"),
        ("Please request a leave from 2027-01-05 to 2027-01-06, reason: medical appointment", "apply_leave"),
        ("Need sick leave on 2026-12-24 due to fever", "apply_leave"),
        # check_leave_status (3+)
        ("Check my leave status", "check_leave_status"),
        ("Show my leave requests", "check_leave_status"),
        ("What is the status of my leave?", "check_leave_status"),
        # raise_ticket (3+)
        ("Raise a ticket titled VPN not working", "raise_ticket"),
        ("Create a ticket about laptop battery draining fast", "raise_ticket"),
        ("Open a ticket: title: Printer offline", "raise_ticket"),
        # check_ticket_status (3+)
        ("Check status of ticket #4", "check_ticket_status"),
        ("What is the status for ticket 12?", "check_ticket_status"),
        ("Track ticket ID: 7", "check_ticket_status"),
        # view_timetable (3+)
        ("Show my timetable", "view_timetable"),
        ("What is my weekly schedule?", "view_timetable"),
        ("View my time table for this week", "view_timetable"),
        # greeting (3+)
        ("Hi there!", "greeting"),
        ("Good morning", "greeting"),
        ("Hey, how are you?", "greeting"),
        # unknown (3+)
        ("What is the weather in Tokyo?", "unknown"),
        ("Tell me a joke", "unknown"),
        ("Who won the match yesterday?", "unknown"),
    ],
)
def test_classify_intents(message, expected_intent):
    result = classify(message)
    assert result["intent"] in ALLOWED_INTENTS
    assert result["intent"] == expected_intent
    assert result["source"] == "fallback"
    assert isinstance(result["entities"], dict)


def test_extract_leave_entities():
    result = classify(
        "Apply for leave from 2026-12-28 to 2026-12-30 because family trip"
    )
    assert result == {
        "intent": "apply_leave",
        "entities": {
            "from_date": "2026-12-28",
            "to_date": "2026-12-30",
            "reason": "family trip",
        },
        "source": "fallback",
    }


def test_extract_leave_reason_colon_and_single_date():
    result = classify("Need sick leave on 2026-12-24, reason: fever")
    assert result["intent"] == "apply_leave"
    assert result["entities"] == {"from_date": "2026-12-24", "reason": "fever"}


def test_extract_ticket_title_entities():
    assert classify("Raise a ticket titled VPN not working")["entities"] == {
        "title": "VPN not working"
    }
    assert classify("Create a ticket about laptop battery draining fast")["entities"] == {
        "title": "laptop battery draining fast"
    }
    assert classify("Open a ticket: title: Printer offline")["entities"] == {
        "title": "Printer offline"
    }


def test_extract_ticket_id_entities():
    assert classify("Check status of ticket #4")["entities"] == {"ticket_id": 4}
    assert classify("What is the status for ticket 12?")["entities"] == {"ticket_id": 12}
    assert classify("Track ticket ID: 7")["entities"] == {"ticket_id": 7}


def test_greeting_does_not_override_task_intent():
    result = classify("Hi, please check status of ticket #9")
    assert result["intent"] == "check_ticket_status"
    assert result["entities"] == {"ticket_id": 9}


def test_empty_and_invalid_input():
    assert classify("") == {"intent": "unknown", "entities": {}, "source": "fallback"}
    assert classify("   ") == {"intent": "unknown", "entities": {}, "source": "fallback"}


def test_natural_dates_and_comma_ticket_title():
    leave = classify("apply leave from 5 Jan to 7 Jan for a family function")
    assert leave["intent"] == "apply_leave"
    assert leave["entities"]["from_date"].endswith("-01-05")
    assert leave["entities"]["to_date"].endswith("-01-07")
    assert leave["entities"]["reason"] == "a family function"

    ticket = classify("raise a ticket, laptop not starting")
    assert ticket["intent"] == "raise_ticket"
    assert ticket["entities"] == {"title": "laptop not starting"}


def _set_watsonx_env(monkeypatch):
    monkeypatch.setenv("WATSONX_API_KEY", "test-api-key")
    monkeypatch.setenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "test-project-id")
    monkeypatch.setenv("WATSONX_MODEL_ID", "ibm/granite-3-8b-instruct")


def test_watsonx_classify_success(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = (
        '{"intent": "apply_leave", "entities": '
        '{"from_date": "2027-01-10", "to_date": "2027-01-12", "reason": "wedding"}}'
    )

    with (
        patch("ibm_watsonx_ai.Credentials") as mock_creds,
        patch("ibm_watsonx_ai.foundation_models.ModelInference", return_value=fake_model) as mock_cls,
    ):
        result = classify("I need leave from 10 Jan to 12 Jan for wedding")

    assert result == {
        "intent": "apply_leave",
        "entities": {
            "from_date": "2027-01-10",
            "to_date": "2027-01-12",
            "reason": "wedding",
        },
        "source": "watsonx",
    }
    mock_creds.assert_called_once_with(
        url="https://us-south.ml.cloud.ibm.com", api_key="test-api-key"
    )
    init_kwargs = mock_cls.call_args.kwargs
    assert init_kwargs["model_id"] == "ibm/granite-3-8b-instruct"
    assert init_kwargs["project_id"] == "test-project-id"
    assert init_kwargs["params"]["temperature"] == 0
    assert init_kwargs["params"]["max_new_tokens"] <= 256

    sent_prompt = fake_model.generate_text.call_args.kwargs["prompt"]
    for intent in ALLOWED_INTENTS:
        assert intent in sent_prompt
    assert "Example 1:" in sent_prompt
    assert "Example 2:" in sent_prompt


def test_watsonx_classify_handles_fenced_json(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = (
        '```json\n{"intent": "check_ticket_status", "entities": {"ticket_id": "12"}}\n```'
    )

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch("ibm_watsonx_ai.foundation_models.ModelInference", return_value=fake_model),
    ):
        result = classify("check ticket 12")

    assert result == {
        "intent": "check_ticket_status",
        "entities": {"ticket_id": 12},
        "source": "watsonx",
    }


def test_watsonx_missing_credentials_falls_back(monkeypatch):
    for var in (
        "WATSONX_API_KEY",
        "WATSONX_URL",
        "WATSONX_PROJECT_ID",
        "WATSONX_MODEL_ID",
        "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    with patch("ibm_watsonx_ai.foundation_models.ModelInference") as mock_cls:
        result = classify("Show my timetable")

    mock_cls.assert_not_called()
    assert result == {"intent": "view_timetable", "entities": {}, "source": "fallback"}


def test_watsonx_invalid_json_falls_back(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = "Sure! Here is your intent: view_timetable"

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch("ibm_watsonx_ai.foundation_models.ModelInference", return_value=fake_model),
    ):
        result = classify("Show my timetable")

    assert result == {"intent": "view_timetable", "entities": {}, "source": "fallback"}


def test_watsonx_invalid_intent_falls_back(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.return_value = '{"intent": "book_flight", "entities": {}}'

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch("ibm_watsonx_ai.foundation_models.ModelInference", return_value=fake_model),
    ):
        result = classify("Show my timetable")

    assert result == {"intent": "view_timetable", "entities": {}, "source": "fallback"}


def test_watsonx_exception_falls_back(monkeypatch):
    _set_watsonx_env(monkeypatch)
    fake_model = MagicMock()
    fake_model.generate_text.side_effect = RuntimeError("service unavailable")

    with (
        patch("ibm_watsonx_ai.Credentials"),
        patch("ibm_watsonx_ai.foundation_models.ModelInference", return_value=fake_model),
    ):
        result = classify("Check status of ticket #4")

    assert result == {
        "intent": "check_ticket_status",
        "entities": {"ticket_id": 4},
        "source": "fallback",
    }


def _clear_watsonx_env(monkeypatch):
    for var in ("WATSONX_API_KEY", "WATSONX_URL", "WATSONX_PROJECT_ID", "WATSONX_MODEL_ID"):
        monkeypatch.delenv(var, raising=False)


def test_gemini_classify_success(monkeypatch):
    _clear_watsonx_env(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL_ID", "gemini-3.8-flash")

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                '{"intent": "raise_ticket", '
                                '"entities": {"title": "Wi-Fi keeps dropping"}}'
                            )
                        }
                    ]
                }
            }
        ]
    }

    with patch("app.orchestrator.classifier.requests.post", return_value=fake_resp) as mock_post:
        result = classify("my wifi keeps dropping, open a ticket")

    assert result == {
        "intent": "raise_ticket",
        "entities": {"title": "Wi-Fi keeps dropping"},
        "source": "gemini",
    }
    call_args = mock_post.call_args
    assert "gemini-3.8-flash:generateContent" in call_args.args[0]
    assert call_args.kwargs["headers"]["x-goog-api-key"] == "test-gemini-key"
    assert call_args.kwargs["json"]["generationConfig"]["temperature"] == 0
    assert (
        call_args.kwargs["json"]["generationConfig"]["responseMimeType"]
        == "application/json"
    )


def test_gemini_http_error_falls_back(monkeypatch):
    _clear_watsonx_env(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    fake_resp = MagicMock()
    fake_resp.status_code = 429

    with patch("app.orchestrator.classifier.requests.post", return_value=fake_resp):
        result = classify("Show my timetable")

    assert result == {"intent": "view_timetable", "entities": {}, "source": "fallback"}


def test_gemini_invalid_json_falls_back(monkeypatch):
    _clear_watsonx_env(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "not valid json"}]}}]
    }

    with patch("app.orchestrator.classifier.requests.post", return_value=fake_resp):
        result = classify("Show my timetable")

    assert result == {"intent": "view_timetable", "entities": {}, "source": "fallback"}
