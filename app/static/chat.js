(() => {
  const messagesEl = document.getElementById("chat-messages");
  const typingEl = document.getElementById("typing-indicator");
  const formEl = document.getElementById("chat-form");
  const inputEl = document.getElementById("message-input");
  const sendBtn = document.getElementById("send-btn");
  const quickBtns = Array.from(document.querySelectorAll(".quick-btn"));
  const newSessionBtn = document.getElementById("new-session-btn");

  const intentEl = document.getElementById("intent-value");
  const sourceEl = document.getElementById("source-value");
  const entitiesEl = document.getElementById("entities-value");
  const employeeIdInput = document.getElementById("employee-id-input");
  const sessionIdEl = document.getElementById("session-id-value");

  const WELCOME_TEXT =
    "Hello! I'm your Orchestrate Assistant. Use a quick action below or type a message to apply for leave, raise or track a ticket, or view your timetable.";

  let sessionId = createSessionId();
  sessionIdEl.textContent = sessionId;

  function createSessionId() {
    const suffix = Math.random().toString(36).slice(2, 8);
    return `web-${Date.now()}-${suffix}`;
  }

  function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendMessage(role, text, isError = false) {
    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}${isError ? " error" : ""}`;

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;

    wrapper.appendChild(bubble);
    messagesEl.appendChild(wrapper);
    scrollToBottom();
  }

  function setBusy(busy) {
    sendBtn.disabled = busy;
    inputEl.disabled = busy;
    quickBtns.forEach((btn) => {
      btn.disabled = busy;
    });
    typingEl.classList.toggle("hidden", !busy);
    if (busy) {
      scrollToBottom();
    }
  }

  function updateInspector(intent, source, entities) {
    if (intent) {
      intentEl.textContent = intent;
      intentEl.className = "pill pill-intent";
    } else {
      intentEl.textContent = "—";
      intentEl.className = "pill pill-muted";
    }

    if (source) {
      sourceEl.textContent = source;
      const normalized = source.toLowerCase();
      const sourceClass =
        normalized === "watsonx" || normalized === "gemini"
          ? "pill-source-watsonx"
          : "pill-source-fallback";
      sourceEl.className = `pill ${sourceClass}`;
    } else {
      sourceEl.textContent = "—";
      sourceEl.className = "pill pill-muted";
    }

    entitiesEl.innerHTML = "";
    const entries = entities && typeof entities === "object"
      ? Object.entries(entities)
      : [];

    if (entries.length === 0) {
      const empty = document.createElement("span");
      empty.className = "empty-state";
      empty.textContent = "No entities extracted";
      entitiesEl.appendChild(empty);
      return;
    }

    entries.forEach(([key, value]) => {
      const row = document.createElement("div");
      row.className = "entity-row";

      const keyEl = document.createElement("span");
      keyEl.className = "entity-key";
      keyEl.textContent = key;

      const valEl = document.createElement("span");
      valEl.className = "entity-val";
      valEl.textContent =
        typeof value === "object" ? JSON.stringify(value) : String(value);

      row.appendChild(keyEl);
      row.appendChild(valEl);
      entitiesEl.appendChild(row);
    });
  }

  function getEmployeeId() {
    const parsed = parseInt(employeeIdInput.value, 10);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : 1;
  }

  async function sendMessage(rawText) {
    const message = rawText.trim();
    if (!message) return;

    appendMessage("user", message);
    inputEl.value = "";
    setBusy(true);

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          session_id: sessionId,
          employee_id: getEmployeeId(),
        }),
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        const errText = data.reply || data.error || `Request failed (${response.status}).`;
        appendMessage("assistant", errText, true);
        if (data.intent || data.source) {
          updateInspector(data.intent, data.source, data.entities);
        }
        return;
      }

      appendMessage("assistant", data.reply || "(No reply returned)");
      updateInspector(data.intent, data.source, data.entities);
    } catch (err) {
      appendMessage(
        "assistant",
        "Unable to reach the assistant server. Please check that it is running.",
        true
      );
    } finally {
      setBusy(false);
      inputEl.focus();
    }
  }

  formEl.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(inputEl.value);
  });

  quickBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      sendMessage(btn.dataset.prompt || btn.textContent);
    });
  });

  newSessionBtn.addEventListener("click", () => {
    sessionId = createSessionId();
    sessionIdEl.textContent = sessionId;
    messagesEl.innerHTML = "";
    appendMessage("assistant", WELCOME_TEXT);
    updateInspector(null, null, null);
    inputEl.focus();
  });

  inputEl.focus();
})();
