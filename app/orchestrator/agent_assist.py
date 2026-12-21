"""Agent-assist helpers using IBM watsonx.ai with template fallbacks."""

import logging
import os

from app.utils import sanitize_for_prompt

logger = logging.getLogger(__name__)

SUGGEST_REPLY_MAX_TOKENS = 120
SUMMARY_MAX_TOKENS = 150
AGENT_ASSIST_TEMPERATURE = 0.1


def _call_watsonx(prompt: str, max_new_tokens: int) -> str | None:
    """Call watsonx.ai ModelInference with low temperature. Never logs API keys."""
    api_key = os.getenv("WATSONX_API_KEY", "").strip()
    url = os.getenv("WATSONX_URL", "").strip()
    project_id = os.getenv("WATSONX_PROJECT_ID", "").strip()
    model_id = os.getenv("WATSONX_MODEL_ID", "").strip()

    if not all((api_key, url, project_id, model_id)):
        logger.debug("watsonx credentials incomplete; using agent-assist fallback.")
        return None

    try:
        from ibm_watsonx_ai import Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        credentials = Credentials(url=url, api_key=api_key)
        params = {
            "decoding_method": "greedy",
            "temperature": AGENT_ASSIST_TEMPERATURE,
            "max_new_tokens": max_new_tokens,
        }
        model = ModelInference(
            model_id=model_id,
            credentials=credentials,
            project_id=project_id,
            params=params,
        )
        raw = model.generate_text(prompt=prompt)
    except Exception:
        logger.warning("watsonx agent-assist call failed; using fallback.", exc_info=True)
        return None

    if not isinstance(raw, str) or not raw.strip():
        logger.warning("watsonx agent-assist returned empty response; using fallback.")
        return None

    return raw.strip().strip('"').strip()


def _format_transcript(conversation: list[dict]) -> str:
    lines: list[str] = []
    for item in conversation[-10:]:
        if not isinstance(item, dict):
            continue
        user_msg = sanitize_for_prompt(str(item.get("message", "")), max_length=400)
        bot_reply = sanitize_for_prompt(str(item.get("reply", "")), max_length=400)
        if user_msg:
            lines.append(f"Employee: {user_msg}")
        if bot_reply:
            lines.append(f"Assistant: {bot_reply}")
    return "\n".join(lines)


def _last_turn(conversation: list[dict]) -> tuple[str, dict, str]:
    for item in reversed(conversation):
        if isinstance(item, dict):
            intent = str(item.get("intent") or "unknown")
            entities = item.get("entities") if isinstance(item.get("entities"), dict) else {}
            reply = str(item.get("reply") or "").strip()
            return intent, entities, reply
    return "unknown", {}, ""


def _fallback_suggested_reply(conversation: list[dict]) -> str:
    intent, entities, _ = _last_turn(conversation)

    if intent == "apply_leave":
        from_date = entities.get("from_date")
        to_date = entities.get("to_date")
        if from_date and to_date:
            return (
                f"Thanks for reaching out! We've noted your leave request from "
                f"{from_date} to {to_date} and will review it shortly."
            )
        return (
            "Thanks for reaching out! Could you please confirm the exact dates "
            "and reason for your leave so I can assist you right away?"
        )

    if intent == "check_leave_status":
        return (
            "Hi! I'm checking on your leave request status now and will share "
            "an update shortly."
        )

    if intent == "raise_ticket":
        title = entities.get("title")
        if title:
            return (
                f"Thanks for reporting '{title}'. I've escalated your ticket and "
                "our support team will follow up with you soon."
            )
        return (
            "Thanks for contacting support! Could you share a brief title and "
            "description of the issue so we can get this resolved?"
        )

    if intent == "check_ticket_status":
        ticket_id = entities.get("ticket_id")
        if ticket_id is not None:
            return (
                f"Hi! I'm reviewing ticket #{ticket_id} and will update you as "
                "soon as there is any progress."
            )
        return (
            "Hi! Please share your ticket ID and I'll be happy to check the "
            "latest status for you."
        )

    if intent == "view_timetable":
        return (
            "Let me know if you need any changes or have questions about your "
            "weekly timetable!"
        )

    if intent == "greeting":
        return "Hello! How can I assist you today?"

    return (
        "Thanks for your message! Could you share a bit more detail so I can "
        "assist you effectively?"
    )


def _fallback_summary(conversation: list[dict]) -> str:
    intent, entities, reply = _last_turn(conversation)

    entity_parts = [f"{k}={v}" for k, v in entities.items() if v is not None and v != ""]
    entity_text = ", ".join(entity_parts) if entity_parts else "none captured"

    issue_labels = {
        "apply_leave": "Employee is applying for leave",
        "check_leave_status": "Employee is checking leave request status",
        "raise_ticket": "Employee is raising a support ticket",
        "check_ticket_status": "Employee is checking support ticket status",
        "view_timetable": "Employee requested their weekly timetable",
        "greeting": "Employee initiated a conversation with a greeting",
        "unknown": "Employee sent a general or unrecognized request",
    }
    issue_line = f"Issue: {issue_labels.get(intent, f'Intent {intent}')} ({entity_text})."

    if reply:
        short_reply = reply.replace("\n", " ").strip()
        if len(short_reply) > 120:
            short_reply = short_reply[:117].rstrip() + "..."
        status_line = f"Status: Last assistant reply — {short_reply}"
    else:
        status_line = "Status: Awaiting agent follow-up."

    return f"{issue_line}\n{status_line}"


def suggest_reply(conversation: list[dict]) -> dict:
    """Return one short, polite reply a support agent could send."""
    if not isinstance(conversation, list) or not conversation:
        return {
            "reply": "Hello! How can I assist you today?",
            "source": "fallback",
        }

    transcript = _format_transcript(conversation)
    prompt = (
        "You are a helpful IT and HR support assistant helping a human agent.\n"
        "Based on the conversation below, write ONE short, polite reply that the "
        "support agent can send directly to the employee.\n"
        "Do not include quotes, labels, or explanations.\n\n"
        f"{transcript}\n\n"
        "Suggested agent reply:"
    )

    generated = _call_watsonx(prompt, max_new_tokens=SUGGEST_REPLY_MAX_TOKENS)
    if generated is not None:
        return {"reply": generated, "source": "watsonx"}

    return {"reply": _fallback_suggested_reply(conversation), "source": "fallback"}


def summarize(conversation: list[dict]) -> dict:
    """Return a 2-line summary with the user's issue and current status."""
    if not isinstance(conversation, list) or not conversation:
        return {
            "summary": "Issue: No messages yet.\nStatus: Awaiting employee input.",
            "source": "fallback",
        }

    transcript = _format_transcript(conversation)
    prompt = (
        "You are a helpful support assistant summarizing a conversation for a human agent.\n"
        "Write EXACTLY 2 short lines:\n"
        "Line 1: Issue: <brief description of the user's issue>\n"
        "Line 2: Status: <current status or next step>\n"
        "Do not include any extra text.\n\n"
        f"{transcript}\n\n"
        "Summary:"
    )

    generated = _call_watsonx(prompt, max_new_tokens=SUMMARY_MAX_TOKENS)
    if generated is not None:
        lines = [line.strip() for line in generated.splitlines() if line.strip()]
        summary_text = "\n".join(lines[:2]) if len(lines) >= 2 else generated
        return {"summary": summary_text, "source": "watsonx"}

    return {"summary": _fallback_summary(conversation), "source": "fallback"}
