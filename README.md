# orchestrate-assistant

A Flask-based employee assistant that combines a plain HTML/CSS/JS chat UI, an intent orchestrator powered by **IBM watsonx.ai** or **Google Gemini** (with automatic keyword/regex fallback), REST APIs, and SQLite persistence.

Employees can apply for leave, check leave status, raise and track support tickets, and view their weekly timetable through natural-language chat or directly via REST APIs.

## Architecture

```text
+-------------------+
|        UI         |  app/templates/index.html + app/static/{style.css,chat.js}
|  (Chat + Panel)   |
+---------+---------+
          |  POST /chat  {"message", "session_id", "employee_id"}
          v
+-------------------+
|       /chat       |  app/orchestrator/router.py
|  (Chat Router)    |  sanitises input, manages session resume, logs ChatLog
+---------+---------+
          |
          v
+-----------------------------------+
|            classifier             |  app/orchestrator/classifier.py
|  1. watsonx.ai (ModelInference)   |  -> source: "watsonx"
|  2. Google Gemini (REST API)      |  -> source: "gemini"
|  3. keyword/regex fallback        |  -> source: "fallback"
+---------+-------------------------+
          |  {"intent", "entities", "source"}
          v
+-------------------+
|     workflow      |  app/orchestrator/workflows.py
|  (Slot-filling &  |  prompts for missing entities via SESSION_STORE
|   HTTP dispatch)  |
+---------+---------+
          |  HTTP requests (requests library)
          v
+-------------------+
|     REST API      |  app/api/{leave,tickets,timetable}.py
|  (Blueprints)     |  input sanitisation & validation (200/201/400/404)
+---------+---------+
          |  SQLAlchemy ORM
          v
+-------------------+
|      SQLite       |  orchestrate_assistant.db
|  (Persistence)    |  employees, leave_requests, tickets, chat_logs
+-------------------+
```

## Project Structure

```text
app/
  __init__.py            # Application factory (create_app) and error handlers
  models.py              # Employee, LeaveRequest, Ticket, ChatLog models
  utils.py               # Input sanitisation and validation helpers
  api/
    __init__.py          # Exports API blueprints
    routes.py            # GET / (UI) and GET /health
    leave.py             # /api/leave endpoints
    tickets.py           # /api/tickets endpoints
    timetable.py         # /api/timetable endpoint
  orchestrator/
    classifier.py        # watsonx.ai + Gemini + regex/keyword fallback
    workflows.py         # Per-intent workflows + in-memory SESSION_STORE
    router.py            # POST /chat blueprint + ChatLog persistence
  templates/
    index.html           # Single-page chat UI
  static/
    style.css            # Chat and inspector panel styles
    chat.js              # Plain JavaScript chat client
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

5. **Run the test suite** (63 tests)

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

## API List

| Method | Path | Description | Status Codes |
| --- | --- | --- | --- |
| `GET` | `/` | Serves the single-page chat UI. | `200` |
| `GET` | `/health` | Health check (`{"status": "ok"}`). | `200` |
| `POST` | `/chat` | Accepts `{"message", "session_id", "employee_id"}`, classifies intent, runs workflow, logs to `ChatLog`, returns `{"reply", "intent", "entities", "source"}`. | `200`, `400`, `500` |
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
