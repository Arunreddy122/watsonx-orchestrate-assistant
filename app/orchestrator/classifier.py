"""Intent classifier using IBM watsonx.ai or Google Gemini with regex fallback."""

from datetime import date
import json
import logging
import os
import re

import requests

from app.utils import MAX_MESSAGE_LENGTH, sanitize_for_prompt

logger = logging.getLogger(__name__)

WATSONX_MAX_NEW_TOKENS = 128
DEFAULT_GEMINI_MODEL_ID = "gemini-3.8-flash"
GEMINI_REQUEST_TIMEOUT = 10
ALLOWED_ENTITY_KEYS = ("from_date", "to_date", "reason", "title", "ticket_id")

ALLOWED_INTENTS = (
    "apply_leave",
    "check_leave_status",
    "raise_ticket",
    "check_ticket_status",
    "view_timetable",
    "greeting",
    "unknown",
)

# Order matters: more specific status intents are checked before create/apply,
# and greetings are checked after task intents so "Hi, raise a ticket" works.
_INTENT_PATTERNS: list[tuple[str, list[re.Pattern[str]]]] = [
    (
        "check_ticket_status",
        [
            re.compile(r"\bstatus\s+(?:of|for)\s+(?:my\s+)?ticket\b", re.IGNORECASE),
            re.compile(r"\b(?:check|track|view|show|get|find|lookup)\s+(?:my\s+)?ticket\b", re.IGNORECASE),
            re.compile(r"\bwhere\s+is\s+(?:my\s+)?ticket\b", re.IGNORECASE),
            re.compile(r"\bticket\s+status\b", re.IGNORECASE),
            re.compile(r"\bupdate\s+on\s+(?:my\s+)?ticket\b", re.IGNORECASE),
        ],
    ),
    (
        "raise_ticket",
        [
            re.compile(
                r"\b(?:raise|create|open|log|submit|file|make)\s+(?:a\s+|new\s+|support\s+)?ticket\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bnew\s+(?:support\s+)?ticket\b", re.IGNORECASE),
            re.compile(r"\bsupport\s+ticket\b", re.IGNORECASE),
            re.compile(r"\breport\s+(?:an?\s+)?(?:issue|problem|bug)\b", re.IGNORECASE),
        ],
    ),
    (
        "check_leave_status",
        [
            re.compile(r"\bleave\s+(?:status|requests?|history|balance)\b", re.IGNORECASE),
            re.compile(r"\bstatus\s+(?:of|for)\s+(?:my\s+)?leave\b", re.IGNORECASE),
            re.compile(
                r"\b(?:check|show|view|list|get)\s+(?:my\s+)?leaves?(?:\s+requests?)?\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bmy\s+leave\s+requests?\b", re.IGNORECASE),
            re.compile(r"\b(?:is|was)\s+my\s+leave\s+(?:approved|pending|rejected)\b", re.IGNORECASE),
            re.compile(r"\bdid\s+my\s+leave\s+get\s+approved\b", re.IGNORECASE),
        ],
    ),
    (
        "apply_leave",
        [
            re.compile(
                r"\b(?:apply|request|take|book|need|want|submit)\s+(?:for\s+)?(?:a\s+|some\s+|sick\s+|casual\s+|annual\s+)?leave\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:sick|casual|annual)\s+leave\b", re.IGNORECASE),
            re.compile(r"\bleave\s+from\b", re.IGNORECASE),
            re.compile(r"\b(?:time\s+off|days?\s+off|vacation)\b", re.IGNORECASE),
        ],
    ),
    (
        "view_timetable",
        [
            re.compile(r"\btime\s*table\b", re.IGNORECASE),
            re.compile(r"\bschedule\b", re.IGNORECASE),
            re.compile(r"\bweekly\s+plan\b", re.IGNORECASE),
            re.compile(r"\bmy\s+(?:calendar|week|shifts?|classes)\b", re.IGNORECASE),
            re.compile(r"\bwhat(?:'s|\s+is)\s+my\s+(?:week|day|agenda)\b", re.IGNORECASE),
        ],
    ),
    (
        "greeting",
        [
            re.compile(
                r"\b(?:hi|hello|hey|howdy|greetings|good\s+(?:morning|afternoon|evening))\b",
                re.IGNORECASE,
            ),
        ],
    ),
]

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_NAMES = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))
_ISO_DATE = r"\d{4}-\d{2}-\d{2}"
_DMY_DATE = rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_NAMES})(?:\s+\d{{4}})?"
_MDY_DATE = rf"(?:{_MONTH_NAMES})\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?"
_ANY_DATE = rf"(?:{_ISO_DATE}|{_DMY_DATE}|{_MDY_DATE})"

_DATE_RANGE_PATTERNS = [
    re.compile(
        rf"\bfrom\s+({_ANY_DATE})\s+(?:to|until|till|-)\s+({_ANY_DATE})\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\bbetween\s+({_ANY_DATE})\s+and\s+({_ANY_DATE})\b",
        re.IGNORECASE,
    ),
]
_SINGLE_TO_DATE_RE = re.compile(rf"\b(?:to|until|till)\s+({_ANY_DATE})\b", re.IGNORECASE)
_ALL_DATES_RE = re.compile(rf"\b({_ANY_DATE})\b", re.IGNORECASE)

_TICKET_ID_PATTERNS = [
    re.compile(r"\bticket\s*(?:id|number|no\.?|#)\s*:?\s*(\d+)\b", re.IGNORECASE),
    re.compile(r"\bticket\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"#(\d+)\b"),
]

_REASON_PATTERNS = [
    re.compile(r"\breason\s*[:=-]\s*(.+)$", re.IGNORECASE),
    re.compile(r"\b(?:because(?:\s+of)?|due\s+to)\s+(.+)$", re.IGNORECASE),
    re.compile(r"\bfor\s+(?!(?:a\s+)?leave\b|me\b|my\b)([a-zA-Z][^.,;\n]*)$", re.IGNORECASE),
]

_TITLE_PATTERNS = [
    re.compile(r"\b(?:title|subject|issue)\s*[:=-]\s*([^,;\n]+)", re.IGNORECASE),
    re.compile(r"\btitled\s+['\"]?([^'\".;\n]+)['\"]?", re.IGNORECASE),
    re.compile(r"\babout\s+([^,.;\n]+)", re.IGNORECASE),
    re.compile(
        r"\breport\s+(?:an?\s+)?(?:issue|problem|bug)(?:\s+with|\s*:)\s*([^,.;\n]+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bticket\s+for\s+([^,.;\n]+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bticket\s*[,;:]\s*([^.;\n]+)",
        re.IGNORECASE,
    ),
]


def _clean_text(value: str) -> str:
    return value.strip().strip(".,;:\"'").strip()


def _parse_date_token(token: str) -> str | None:
    """Convert an ISO or natural day-month date token to YYYY-MM-DD."""
    raw = token.strip()
    if re.fullmatch(_ISO_DATE, raw):
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            return None

    today = date.today()

    m_dmy = re.fullmatch(
        rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_NAMES})(?:\s+(\d{{4}}))?",
        raw,
        re.IGNORECASE,
    )
    if m_dmy:
        day = int(m_dmy.group(1))
        month = _MONTHS[m_dmy.group(2).lower()]
        year_str = m_dmy.group(3)
    else:
        m_mdy = re.fullmatch(
            rf"({_MONTH_NAMES})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?",
            raw,
            re.IGNORECASE,
        )
        if not m_mdy:
            return None
        month = _MONTHS[m_mdy.group(1).lower()]
        day = int(m_mdy.group(2))
        year_str = m_mdy.group(3)

    if year_str:
        year = int(year_str)
    else:
        year = today.year
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        if candidate < today:
            year += 1

    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _detect_intent(message: str) -> str:
    for intent, patterns in _INTENT_PATTERNS:
        if any(pattern.search(message) for pattern in patterns):
            return intent
    return "unknown"


def _extract_dates(message: str, entities: dict) -> None:
    for pattern in _DATE_RANGE_PATTERNS:
        match = pattern.search(message)
        if match:
            start = _parse_date_token(match.group(1))
            end = _parse_date_token(match.group(2))
            if start:
                entities["from_date"] = start
            if end:
                entities["to_date"] = end
            if start or end:
                return

    parsed_dates = [
        parsed
        for token in _ALL_DATES_RE.findall(message)
        if (parsed := _parse_date_token(token)) is not None
    ]
    if len(parsed_dates) >= 2:
        entities["from_date"] = parsed_dates[0]
        entities["to_date"] = parsed_dates[1]
    elif len(parsed_dates) == 1:
        to_match = _SINGLE_TO_DATE_RE.search(message)
        if to_match and _parse_date_token(to_match.group(1)) == parsed_dates[0]:
            entities["to_date"] = parsed_dates[0]
        else:
            entities["from_date"] = parsed_dates[0]


def _extract_ticket_id(message: str, entities: dict) -> None:
    for pattern in _TICKET_ID_PATTERNS:
        match = pattern.search(message)
        if match:
            entities["ticket_id"] = int(match.group(1))
            return


def _extract_reason(message: str, entities: dict) -> None:
    for pattern in _REASON_PATTERNS:
        match = pattern.search(message)
        if match:
            cleaned = _clean_text(match.group(1))
            if cleaned:
                entities["reason"] = cleaned
                return


def _extract_title(message: str, entities: dict) -> None:
    for pattern in _TITLE_PATTERNS:
        match = pattern.search(message)
        if match:
            cleaned = _clean_text(match.group(1))
            if cleaned:
                entities["title"] = cleaned
                return


def _build_prompt(message: str) -> str:
    safe_message = sanitize_for_prompt(message, max_length=MAX_MESSAGE_LENGTH)
    intents_list = ", ".join(ALLOWED_INTENTS)
    return (
        "You are an intent classifier for an employee assistant.\n"
        f"Allowed intents: {intents_list}\n"
        "Extract entities when present: from_date (YYYY-MM-DD), to_date (YYYY-MM-DD), "
        "reason, title, ticket_id (integer). Omit entities that are not present.\n"
        'Return ONLY valid JSON in the format: {"intent": "...", "entities": {...}}\n'
        "Do not include any explanation or extra text.\n\n"
        "Example 1:\n"
        'Message: "apply leave from 2027-01-05 to 2027-01-07 for a family function"\n'
        'Output: {"intent": "apply_leave", "entities": {"from_date": "2027-01-05", '
        '"to_date": "2027-01-07", "reason": "a family function"}}\n\n'
        "Example 2:\n"
        'Message: "check status of ticket #4"\n'
        'Output: {"intent": "check_ticket_status", "entities": {"ticket_id": 4}}\n\n'
        f'Message: "{safe_message}"\n'
        "Output:"
    )


def _extract_json_object(raw_text: str) -> str | None:
    text = raw_text.strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return match.group(0) if match else None


def _parse_llm_json(raw_text) -> dict | None:
    if not isinstance(raw_text, str):
        return None
    json_str = _extract_json_object(raw_text)
    if not json_str:
        return None
    try:
        parsed = json.loads(json_str)
    except (ValueError, TypeError):
        return None

    if not isinstance(parsed, dict):
        return None

    intent = parsed.get("intent")
    if not isinstance(intent, str) or intent not in ALLOWED_INTENTS:
        return None

    raw_entities = parsed.get("entities", {})
    if raw_entities is None:
        raw_entities = {}
    if not isinstance(raw_entities, dict):
        return None

    entities: dict = {}
    for key in ALLOWED_ENTITY_KEYS:
        value = raw_entities.get(key)
        if value is None or value == "":
            continue
        if key == "ticket_id":
            if isinstance(value, bool):
                continue
            try:
                entities[key] = int(value)
            except (ValueError, TypeError):
                continue
        else:
            entities[key] = value

    return {"intent": intent, "entities": entities}


def _classify_with_watsonx(message: str) -> dict | None:
    api_key = os.getenv("WATSONX_API_KEY", "").strip()
    url = os.getenv("WATSONX_URL", "").strip()
    project_id = os.getenv("WATSONX_PROJECT_ID", "").strip()
    model_id = os.getenv("WATSONX_MODEL_ID", "").strip()

    if not all((api_key, url, project_id, model_id)):
        logger.debug("watsonx credentials incomplete; skipping watsonx classifier.")
        return None

    try:
        from ibm_watsonx_ai import Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        credentials = Credentials(url=url, api_key=api_key)
        params = {
            "decoding_method": "greedy",
            "temperature": 0,
            "max_new_tokens": WATSONX_MAX_NEW_TOKENS,
        }
        model = ModelInference(
            model_id=model_id,
            credentials=credentials,
            project_id=project_id,
            params=params,
        )
        raw_response = model.generate_text(prompt=_build_prompt(message))
    except Exception:
        logger.warning("watsonx classification call failed; falling back.", exc_info=True)
        return None

    parsed = _parse_llm_json(raw_response)
    if parsed is None:
        logger.warning("watsonx returned invalid JSON or intent; falling back.")
        return None

    return {
        "intent": parsed["intent"],
        "entities": parsed["entities"],
        "source": "watsonx",
    }


def _classify_with_gemini(message: str) -> dict | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_id = os.getenv("GEMINI_MODEL_ID", "").strip() or DEFAULT_GEMINI_MODEL_ID

    if not api_key:
        logger.debug("GEMINI_API_KEY not set; skipping Gemini classifier.")
        return None

    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_id}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": _build_prompt(message)}]}],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": WATSONX_MAX_NEW_TOKENS,
            "responseMimeType": "application/json",
        },
    }

    try:
        response = requests.post(
            endpoint,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            json=payload,
            timeout=GEMINI_REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        logger.warning("Gemini classification request failed; falling back.", exc_info=True)
        return None

    if response.status_code != 200:
        logger.warning(
            "Gemini classification returned HTTP %s; falling back.",
            response.status_code,
        )
        return None

    try:
        body = response.json()
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
    except (ValueError, KeyError, IndexError, TypeError):
        logger.warning("Gemini response had unexpected structure; falling back.")
        return None

    parsed = _parse_llm_json(raw_text)
    if parsed is None:
        logger.warning("Gemini returned invalid JSON or intent; falling back.")
        return None

    return {
        "intent": parsed["intent"],
        "entities": parsed["entities"],
        "source": "gemini",
    }


def _classify_fallback(text: str) -> dict:
    intent = _detect_intent(text)
    entities: dict = {}

    _extract_dates(text, entities)
    _extract_ticket_id(text, entities)

    if intent == "apply_leave":
        _extract_reason(text, entities)
    elif intent == "raise_ticket":
        _extract_title(text, entities)
    else:
        if re.search(r"\breason\s*[:=-]", text, re.IGNORECASE):
            _extract_reason(text, entities)
        if re.search(r"\b(?:title|subject|titled)\b", text, re.IGNORECASE):
            _extract_title(text, entities)

    return {"intent": intent, "entities": entities, "source": "fallback"}


def classify(message: str) -> dict:
    """Classify a user message using watsonx.ai, Gemini, or regex fallback."""
    if not isinstance(message, str) or not message.strip():
        return {"intent": "unknown", "entities": {}, "source": "fallback"}

    text = message.strip()

    watsonx_result = _classify_with_watsonx(text)
    if watsonx_result is not None:
        return watsonx_result

    gemini_result = _classify_with_gemini(text)
    if gemini_result is not None:
        return gemini_result

    return _classify_fallback(text)
