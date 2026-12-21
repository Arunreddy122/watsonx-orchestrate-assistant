# watsonx-orchestrate-assistant

A Flask-based employee assistant that combines a plain HTML/CSS/JS chat UI, an intent orchestrator powered by **IBM watsonx.ai** or **Google Gemini** (with automatic keyword/regex fallback), REST APIs, and SQLite persistence.

Employees can apply for leave, check leave status, raise and track support tickets, and view their weekly timetable through natural-language chat or directly via REST APIs.

## Features

### User Assist (`/`)
- Single-page chat UI with message bubbles, typing indicator, quick-action buttons (**Apply for leave**, **Raise a ticket**, **My timetable**), and an **Orchestrator Inspector** showing intent, extracted entities, and classifier source.
- Multi-turn slot filling via an in-memory `SESSION_STORE` keyed by `session_id`.
- Calls REST APIs to submit/list leave requests, create/check support tickets, and fetch the weekly timetable.
- Logs every exchange (`session_id`, `message`, `intent`, `entities_json`, `reply`, `source`) to `ChatLog` in SQLite.

### Agent Assist (`/agent`)
- 3-column support agent dashboard: **Conversations & Open Tickets** on the left, **Conversation Messages** in the center, and **Agent Assist** on the right.
- Groups `ChatLog` rows by `session_id` and displays open support tickets from SQLite.
- Auto-generates a **2-line AI summary** (`Issue:` / `Status:`) and a **short, polite suggested reply** using IBM watsonx.ai (low temperature `0.1`), with automatic fallback to template/intent-based output.
- Clearly badges whether each suggestion/summary came from `watsonx` or `fallback`.
- Editable reply box with **Send reply** (saves the human agent's reply to `ChatLog` with `source="agent"`).
- **Ticket Status** dropdown (`Open`, `In Progress`, `Resolved`) that updates the ticket in SQLite via `PATCH /api/agent/tickets/<id>/status`.

## Architecture

```text
User Assist (/)                                   Agent Assist (/agent)
  index.html + chat.js                              agent.html + agent.js
         |                                                 |
         | POST /chat                                      | GET /api/agent/conversations[/<session_id>]
         v                                                 | POST /api/agent/{summary,suggest-reply,reply}
  router.py  ---> classifier.py ---> workflows.py          | PATCH /api/agent/tickets/<id>/status
         |        (watsonx / gemini / fallback)            v
         |                                           agent.py ---> agent_assist.py
         |                                                 |       (watsonx / fallback)
         |         requests                                |
         +------------------> REST API (/api/*) <----------+
                                   |
                                   v
                         SQLite (ChatLog, Ticket, LeaveRequest, Employee)
```

### How a User Chat Reaches the Agent Dashboard
1. A user sends a message from `/` to `POST /chat` with a `session_id` (generated per chat tab, or `"default"` if omitted).
2. `router.py` classifies the message, runs the workflow, and saves the exchange to the `chat_logs` table with that `session_id`.
3. Opening `/agent` calls `GET /api/agent/conversations`, which groups `chat_logs` rows by `session_id` and lists all `Open` tickets.
4. Clicking a conversation calls `GET /api/agent/conversations/<session_id>` to display the full thread in chronological order.

### How the Suggested Reply and Summary Are Generated
1. When an agent selects a conversation (or clicks **Regenerate**), the dashboard calls `POST /api/agent/summary` and `POST /api/agent/suggest-reply` with `{"session_id": "..."}` (both endpoints also accept an inline `{"conversation": [...]}` list).
2. `app/orchestrator/agent_assist.py` formats the recent transcript and calls **IBM watsonx.ai** (`ModelInference` with `temperature: 0.1`, `decoding_method: "greedy"`, and small `max_new_tokens`).
3. If watsonx.ai succeeds, the response includes `"source": "watsonx"`.
4. If credentials are missing or the watsonx.ai call fails/returns empty text, it falls back cleanly (`"source": "fallback"`):
   - **Suggested reply:** a polite, intent- and entity-specific template reply.
   - **Summary:** a 2-line `Issue:` / `Status:` summary built from the last intent, entities, and assistant reply.

## Project Structure

```text
app/
  __init__.py            # Application factory (create_app) and error handlers
  models.py              # Employee, LeaveRequest, Ticket, ChatLog models
  utils.py               # Input sanitisation and validation helpers
  api/
    __init__.py          # Exports API blueprints
    routes.py            # GET / (UI), GET /agent (dashboard), GET /health
    agent.py             # /api/agent endpoints (conversations, assist, reply, status)
    leave.py             # /api/leave endpoints
    tickets.py           # /api/tickets endpoints
    timetable.py         # /api/timetable endpoint
  orchestrator/
    classifier.py        # watsonx.ai + Gemini + regex/keyword fallback
    agent_assist.py      # watsonx.ai suggest_reply() & summarize() + fallbacks
    workflows.py         # Per-intent workflows + in-memory SESSION_STORE
    router.py            # POST /chat blueprint + ChatLog persistence
  templates/
    index.html           # Single-page User Assist chat UI
    agent.html           # Agent Assist dashboard UI
  static/
    style.css            # Chat and inspector panel styles
    chat.js              # Plain JavaScript chat client
    agent.css            # Agent dashboard styles
    agent.js             # Plain JavaScript agent dashboard client
tests/                   # Pytest suite
run.py                   # Entry point with logging setup
seed.py                  # Seeds 3 sample employees and 3 sample tickets
requirements.txt         # Pinned Python dependencies
.env.example             # Environment variable template
.gitignore               # Ignores .env, venv, *.db, caches, instance/
```

## Setup Steps

1. **Create and activate a virtual environment**

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

2. **Install dependencies**

   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure environment variables**

   ```powershell
   Copy-Item .env.example .env
   ```

   Edit `.env` to add your **IBM watsonx.ai** or **Google Gemini** API key (optional — without them, the app automatically uses the fallback keyword/regex classifier).

4. **Initialize and seed the database**

   ```powershell
   python seed.py
   ```

   This creates the tables and idempotently inserts 3 sample employees (Alice Johnson, Bob Smith, Carol Patel) and 3 sample tickets.

5. **Run the test suite** (74 tests)

   ```powershell
   pytest -v
   ```

## `.env` Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `FLASK_DEBUG` | No | `false` | Enables Flask debug mode when set to `true` / `1` / `yes`. |
| `SECRET_KEY` | No | `dev-secret-key` | Flask secret key. |
| `PORT` | No | `5000` | Port the Flask server listens on. |
| `DATABASE_URL` | No | `sqlite:///orchestrate_assistant.db` (project root) | SQLAlchemy database URI. Note: relative `sqlite:///name.db` in Flask-SQLAlchemy 3.x resolves inside `instance/`. |
| `API_BASE_URL` | No | `http://127.0.0.1:<PORT>` | Base URL used by workflows when calling the REST APIs. |
| `GEMINI_API_KEY` | For Gemini (optional) | *(empty)* | Free-tier Google AI Studio API key (no card required; never logged). |
| `GEMINI_MODEL_ID` | For Gemini (optional) | `gemini-3.8-flash` | Gemini model ID used when `GEMINI_API_KEY` is set. |
| `WATSONX_API_KEY` | For watsonx.ai | *(empty)* | IBM Cloud API key for watsonx.ai (never logged). |
| `WATSONX_URL` | For watsonx.ai | `https://us-south.ml.cloud.ibm.com` | Regional watsonx.ai service endpoint URL. |
| `WATSONX_PROJECT_ID` | For watsonx.ai | *(empty)* | IBM watsonx.ai project ID. |
| `WATSONX_MODEL_ID` | For watsonx.ai | `ibm/granite-3-8b-instruct` | Foundation model ID used by `ModelInference`. |

## Example Conversations

**Apply for leave (all details in one message)**
> **User:** `apply leave from 5 Jan to 7 Jan for a family function`
> **Assistant:** `Your leave request (#2) from 2027-01-05 to 2027-01-07 has been submitted for 'a family function' with status: Pending.`
> **Inspector:** intent `apply_leave` · entities `from_date: 2027-01-05, to_date: 2027-01-07, reason: a family function`

**Raise a ticket (multi-turn follow-up)**
> **User:** `raise a ticket, laptop not starting`
> **Assistant:** `Got it — title: 'laptop not starting'. Could you briefly describe the issue?`
> **User:** `Power button does not respond even when plugged in.`
> **Assistant:** `Ticket #5 ('laptop not starting') has been created with status: Open.`
> **Inspector:** intent `raise_ticket` · entities `title: laptop not starting, description: Power button does not respond even when plugged in.`

**Check ticket status**
> **User:** `check status of ticket #4`
> **Assistant:** `Ticket #4 ('Keyboard replacement') is currently Open. Details: Spacebar is sticking.`
> **Inspector:** intent `check_ticket_status` · entities `ticket_id: 4`

**View weekly timetable**
> **User:** `show my timetable`
> **Assistant:** formatted Monday–Friday schedule for the active employee.
> **Inspector:** intent `view_timetable` · entities *(none)*

**End-to-end User Assist → Agent Assist flow**
> 1. On `/`, Alice sends: `check status of ticket #1` → Assistant replies with Ticket #1 (`VPN access issue`, status `Open`) and logs the exchange under her `session_id` in `ChatLog`.
> 2. On `/agent`, the support agent clicks Alice's conversation on the left.
> 3. The **Agent Assist** panel displays:
>    - **Summary:** `Issue: Employee is checking support ticket status (ticket_id=1).` / `Status: Last assistant reply — Ticket #1 ('VPN access issue') is currently Open...`
>    - **Suggested Reply:** editable box pre-filled with a polite response (`watsonx` or `fallback` badge).
> 4. The agent edits the reply if needed and clicks **Send reply** → saved to `ChatLog` with `source="agent"` and shown in the thread.
> 5. The agent changes **Ticket Status** for `#1` to **In Progress** (or **Resolved**) and clicks **Update status** → persisted in SQLite and removed from Open Tickets.

## API List

| Method | Path | Description | Status Codes |
| --- | --- | --- | --- |
| `GET` | `/` | Serves the single-page User Assist chat UI. | `200` |
| `GET` | `/agent` | Serves the Agent Assist dashboard UI. | `200` |
| `GET` | `/health` | Health check (`{"status": "ok"}`). | `200` |
| `POST` | `/chat` | Accepts `{"message", "session_id", "employee_id"}`, classifies intent, runs workflow, logs to `ChatLog`, returns `{"reply", "intent", "entities", "source"}`. | `200`, `400`, `500` |
| `GET` | `/api/agent/conversations` | Lists conversations grouped by `session_id` and all `Open` tickets. | `200` |
| `GET` | `/api/agent/conversations/<session_id>` | Returns chronological `ChatLog` messages for a session. | `200`, `400`, `404` |
| `POST` | `/api/agent/suggest-reply` | Generates one short, polite agent reply for `{"session_id"}` or `{"conversation": [...]}`. | `200`, `400`, `404` |
| `POST` | `/api/agent/summary` | Generates a 2-line `Issue:` / `Status:` summary for `{"session_id"}` or `{"conversation": [...]}`. | `200`, `400`, `404` |
| `POST` | `/api/agent/reply` | Saves a human agent's reply (`{"session_id", "reply"}`) to `ChatLog`. | `201`, `400`, `500` |
| `PATCH` | `/api/agent/tickets/<id>/status` | Updates a ticket's status to `Open`, `In Progress`, or `Resolved`. | `200`, `400`, `404`, `500` |
| `POST` | `/api/leave` | Creates a leave request (`employee_id`, `from_date`, `to_date`, `reason`). | `201`, `400`, `404`, `500` |
| `GET` | `/api/leave/<employee_id>` | Lists leave requests for an employee. | `200`, `404` |
| `POST` | `/api/tickets` | Creates a support ticket (`employee_id`, `title`, `description`). | `201`, `400`, `404`, `500` |
| `GET` | `/api/tickets/<id>` | Returns ticket details and status. | `200`, `404` |
| `GET` | `/api/timetable/<employee_id>` | Returns the hardcoded weekly timetable JSON for an employee. | `200`, `404` |

## How the LLM Classifier Works (watsonx.ai & Gemini)

1. `classify(message)` in `app/orchestrator/classifier.py` first reads `WATSONX_API_KEY`, `WATSONX_URL`, `WATSONX_PROJECT_ID`, and `WATSONX_MODEL_ID` from the environment.
2. If any watsonx.ai variable is missing, it checks `GEMINI_API_KEY` (with optional `GEMINI_MODEL_ID`, default `gemini-3.8-flash`) and calls the Gemini `generateContent` REST API using the `x-goog-api-key` header (`temperature: 0`, `maxOutputTokens: 128`, `responseMimeType: "application/json"`).
3. When all four watsonx.ai variables are set, it constructs `ibm_watsonx_ai.Credentials` and `ibm_watsonx_ai.foundation_models.ModelInference` with deterministic generation settings:
   - `decoding_method`: `"greedy"`
   - `temperature`: `0`
   - `max_new_tokens`: `128`
4. Both providers receive the same sanitised prompt listing the 7 allowed intents (`apply_leave`, `check_leave_status`, `raise_ticket`, `check_ticket_status`, `view_timetable`, `greeting`, `unknown`), extractable entities (`from_date`, `to_date`, `reason`, `title`, `ticket_id`), and 2 few-shot examples, instructing the model to return **only** JSON: `{"intent": "...", "entities": {...}}`.
5. The raw output is safely parsed (supporting plain JSON and optional markdown code fences), validated against `ALLOWED_INTENTS`, filtered to known entity keys, and coerced (`ticket_id` → `int`).
6. On valid output, `classify()` returns `{"intent": ..., "entities": ..., "source": "watsonx"}` or `"gemini"`. On missing credentials, any exception, invalid JSON, or disallowed intent, it logs a warning (never logging API keys) and falls back cleanly to the keyword/regex classifier with `source: "fallback"`.

## Run the App

```powershell
python run.py
```

Then open **http://127.0.0.1:5000/** in your browser.
