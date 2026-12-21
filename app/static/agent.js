(() => {
  const conversationsListEl = document.getElementById("conversations-list");
  const ticketsListEl = document.getElementById("tickets-list");
  const convCountEl = document.getElementById("conv-count");
  const ticketCountEl = document.getElementById("ticket-count");
  const sessionTitleEl = document.getElementById("selected-session-title");
  const sessionMetaEl = document.getElementById("selected-session-meta");
  const messagesEl = document.getElementById("messages-container");
  const refreshBtn = document.getElementById("refresh-btn");

  const regenerateBtn = document.getElementById("regenerate-btn");
  const summaryTextEl = document.getElementById("summary-text");
  const summarySourceEl = document.getElementById("summary-source-badge");
  const replyTextareaEl = document.getElementById("reply-textarea");
  const replySourceEl = document.getElementById("reply-source-badge");
  const sendReplyBtn = document.getElementById("send-reply-btn");
  const replyStatusEl = document.getElementById("reply-status");

  const ticketSelectEl = document.getElementById("ticket-select");
  const statusSelectEl = document.getElementById("status-select");
  const selectedTicketBadgeEl = document.getElementById("selected-ticket-badge");
  const updateStatusBtn = document.getElementById("update-status-btn");
  const ticketStatusMsgEl = document.getElementById("ticket-status-msg");

  let activeSessionId = null;
  let openTickets = [];
  let activeTicketId = null;

  function formatTimestamp(isoString) {
    if (!isoString) return "";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return isoString;
    return parsed.toLocaleString();
  }

  function setSourceBadge(el, source) {
    if (!source) {
      el.className = "pill pill-source-fallback hidden";
      el.textContent = "—";
      return;
    }
    const isLlm = source === "watsonx" || source === "gemini";
    el.className = `pill ${isLlm ? "pill-source-llm" : "pill-source-fallback"}`;
    el.textContent = source;
  }

  function statusPillClass(status) {
    if (status === "Resolved") return "pill-resolved";
    if (status === "In Progress") return "pill-progress";
    return "pill-open";
  }

  function setStatusMessage(el, text, isError = false) {
    el.textContent = text;
    el.className = `action-status${isError ? " error" : ""}`;
  }

  function renderConversations(conversations) {
    conversationsListEl.innerHTML = "";
    convCountEl.textContent = String(conversations.length);

    if (conversations.length === 0) {
      const p = document.createElement("p");
      p.className = "empty-state";
      p.textContent = "No conversations recorded yet.";
      conversationsListEl.appendChild(p);
      return;
    }

    conversations.forEach((conv) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `conv-item${conv.session_id === activeSessionId ? " active" : ""}`;
      btn.dataset.sessionId = conv.session_id;

      const top = document.createElement("div");
      top.className = "item-top";

      const title = document.createElement("span");
      title.className = "item-title";
      title.textContent = conv.session_id;

      const pill = document.createElement("span");
      pill.className = "pill pill-intent";
      pill.textContent = conv.last_intent || "unknown";

      top.appendChild(title);
      top.appendChild(pill);

      const preview = document.createElement("p");
      preview.className = "item-preview";
      preview.textContent = conv.last_message || conv.last_reply || "";

      const meta = document.createElement("div");
      meta.className = "item-meta";

      const countSpan = document.createElement("span");
      countSpan.textContent = `${conv.message_count} msg${conv.message_count === 1 ? "" : "s"}`;

      const timeSpan = document.createElement("span");
      timeSpan.textContent = formatTimestamp(conv.last_updated);

      meta.appendChild(countSpan);
      meta.appendChild(timeSpan);

      btn.appendChild(top);
      btn.appendChild(preview);
      btn.appendChild(meta);

      btn.addEventListener("click", () => {
        loadConversation(conv.session_id);
      });

      conversationsListEl.appendChild(btn);
    });
  }

  function selectTicket(ticketId, statusHint = null) {
    activeTicketId = ticketId ? Number(ticketId) : null;
    ticketSelectEl.value = activeTicketId ? String(activeTicketId) : "";

    document.querySelectorAll(".ticket-item").forEach((el) => {
      el.classList.toggle(
        "active",
        activeTicketId !== null && Number(el.dataset.ticketId) === activeTicketId
      );
    });

    if (!activeTicketId) {
      updateStatusBtn.disabled = true;
      selectedTicketBadgeEl.className = "pill pill-open hidden";
      return;
    }

    const found = openTickets.find((t) => t.id === activeTicketId);
    const currentStatus = statusHint || (found ? found.status : "Open");
    statusSelectEl.value = currentStatus;
    selectedTicketBadgeEl.textContent = `#${activeTicketId} · ${currentStatus}`;
    selectedTicketBadgeEl.className = `pill ${statusPillClass(currentStatus)}`;
    updateStatusBtn.disabled = false;
  }

  function renderOpenTickets(tickets) {
    openTickets = tickets;
    ticketsListEl.innerHTML = "";
    ticketCountEl.textContent = String(tickets.length);

    const prevValue = ticketSelectEl.value;
    ticketSelectEl.innerHTML = '<option value="">Select a ticket...</option>';

    tickets.forEach((ticket) => {
      const opt = document.createElement("option");
      opt.value = String(ticket.id);
      opt.textContent = `#${ticket.id} — ${ticket.title}`;
      ticketSelectEl.appendChild(opt);

      const card = document.createElement("button");
      card.type = "button";
      card.className = `ticket-item${activeTicketId === ticket.id ? " active" : ""}`;
      card.dataset.ticketId = String(ticket.id);

      const top = document.createElement("div");
      top.className = "item-top";

      const title = document.createElement("span");
      title.className = "item-title";
      title.textContent = `#${ticket.id} ${ticket.title}`;

      const badge = document.createElement("span");
      badge.className = `pill ${statusPillClass(ticket.status)}`;
      badge.textContent = ticket.status;

      top.appendChild(title);
      top.appendChild(badge);

      const desc = document.createElement("p");
      desc.className = "item-preview";
      desc.textContent = ticket.description;

      const meta = document.createElement("div");
      meta.className = "item-meta";

      const empSpan = document.createElement("span");
      empSpan.textContent = ticket.employee_name || `Employee #${ticket.employee_id}`;

      const timeSpan = document.createElement("span");
      timeSpan.textContent = formatTimestamp(ticket.created_at);

      meta.appendChild(empSpan);
      meta.appendChild(timeSpan);

      card.appendChild(top);
      card.appendChild(desc);
      card.appendChild(meta);
      card.addEventListener("click", () => {
        setStatusMessage(ticketStatusMsgEl, "");
        selectTicket(ticket.id, ticket.status);
      });
      ticketsListEl.appendChild(card);
    });

    if (tickets.length === 0) {
      const p = document.createElement("p");
      p.className = "empty-state";
      p.textContent = "No open tickets.";
      ticketsListEl.appendChild(p);
    }

    if (prevValue && tickets.some((t) => String(t.id) === prevValue)) {
      selectTicket(prevValue);
    } else if (activeTicketId && !tickets.some((t) => t.id === activeTicketId)) {
      selectTicket(null);
    }
  }

  function renderConversationMessages(data) {
    sessionTitleEl.textContent = `Session: ${data.session_id}`;
    sessionMetaEl.textContent = `${data.message_count} exchange${data.message_count === 1 ? "" : "s"}`;
    messagesEl.innerHTML = "";

    let linkedTicketId = null;

    data.messages.forEach((item) => {
      const group = document.createElement("div");
      group.className = "exchange-group";

      if (item.message) {
        const userRow = document.createElement("div");
        userRow.className = "msg-row user";
        const userBubble = document.createElement("div");
        userBubble.className = "bubble";
        userBubble.textContent = item.message;
        userRow.appendChild(userBubble);
        group.appendChild(userRow);
      }

      if (item.reply) {
        const isAgent = item.source === "agent" || item.intent === "agent_reply";
        const botRow = document.createElement("div");
        botRow.className = `msg-row assistant${isAgent ? " agent-msg" : ""}`;
        const botBubble = document.createElement("div");
        botBubble.className = "bubble";
        botBubble.textContent = item.reply;
        botRow.appendChild(botBubble);
        group.appendChild(botRow);
      }

      const meta = document.createElement("div");
      meta.className = "exchange-meta";

      const intentBadge = document.createElement("span");
      intentBadge.className = "pill pill-intent";
      intentBadge.textContent = item.intent || "unknown";
      meta.appendChild(intentBadge);

      if (item.source) {
        const srcBadge = document.createElement("span");
        let cls = "pill-source-fallback";
        if (item.source === "watsonx" || item.source === "gemini") {
          cls = "pill-source-llm";
        } else if (item.source === "agent") {
          cls = "pill-source-agent";
        }
        srcBadge.className = `pill ${cls}`;
        srcBadge.textContent = item.source;
        meta.appendChild(srcBadge);
      }

      if (item.entities && item.entities.ticket_id !== undefined) {
        linkedTicketId = item.entities.ticket_id;
      }

      const entityKeys = item.entities ? Object.keys(item.entities) : [];
      if (entityKeys.length > 0) {
        const entCode = document.createElement("code");
        entCode.className = "entities-code";
        entCode.textContent = JSON.stringify(item.entities);
        meta.appendChild(entCode);
      }

      if (item.created_at) {
        const timeEl = document.createElement("span");
        timeEl.textContent = formatTimestamp(item.created_at);
        meta.appendChild(timeEl);
      }

      group.appendChild(meta);
      messagesEl.appendChild(group);
    });

    if (linkedTicketId !== null && openTickets.some((t) => t.id === Number(linkedTicketId))) {
      selectTicket(linkedTicketId);
    } else if (!activeTicketId && openTickets.length > 0) {
      selectTicket(openTickets[0].id);
    }
  }

  async function loadAgentAssist(sessionId) {
    regenerateBtn.disabled = true;
    sendReplyBtn.disabled = true;
    replyTextareaEl.disabled = true;
    summaryTextEl.textContent = "Generating summary...";
    replyTextareaEl.value = "";
    replyTextareaEl.placeholder = "Generating suggested reply...";
    setSourceBadge(summarySourceEl, null);
    setSourceBadge(replySourceEl, null);
    setStatusMessage(replyStatusEl, "");

    try {
      const [sumRes, repRes] = await Promise.all([
        fetch("/api/agent/summary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId }),
        }),
        fetch("/api/agent/suggest-reply", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId }),
        }),
      ]);

      const sumData = await sumRes.json().catch(() => ({}));
      const repData = await repRes.json().catch(() => ({}));

      if (sumRes.ok) {
        summaryTextEl.textContent = sumData.summary || "No summary available.";
        setSourceBadge(summarySourceEl, sumData.source || "fallback");
      } else {
        summaryTextEl.textContent = sumData.error || "Failed to generate summary.";
      }

      if (repRes.ok) {
        replyTextareaEl.value = repData.reply || "";
        setSourceBadge(replySourceEl, repData.source || "fallback");
      } else {
        replyTextareaEl.placeholder = repData.error || "Write your reply here...";
      }
    } catch (err) {
      summaryTextEl.textContent = "Unable to load summary right now.";
      replyTextareaEl.placeholder = "Write your reply here...";
    } finally {
      regenerateBtn.disabled = false;
      replyTextareaEl.disabled = false;
      sendReplyBtn.disabled = false;
    }
  }

  async function loadConversation(sessionId) {
    activeSessionId = sessionId;
    document.querySelectorAll(".conv-item").forEach((el) => {
      el.classList.toggle("active", el.dataset.sessionId === sessionId);
    });

    try {
      const response = await fetch(
        `/api/agent/conversations/${encodeURIComponent(sessionId)}`
      );
      const data = await response.json();
      if (!response.ok) {
        sessionTitleEl.textContent = `Session: ${sessionId}`;
        sessionMetaEl.textContent = data.error || "Unable to load conversation.";
        messagesEl.innerHTML = "";
        return;
      }
      renderConversationMessages(data);
      await loadAgentAssist(sessionId);
    } catch (err) {
      sessionMetaEl.textContent = "Failed to load conversation messages.";
    }
  }

  async function sendAgentReply() {
    if (!activeSessionId) return;
    const reply = replyTextareaEl.value.trim();
    if (!reply) {
      setStatusMessage(replyStatusEl, "Please enter a reply first.", true);
      return;
    }

    sendReplyBtn.disabled = true;
    setStatusMessage(replyStatusEl, "Sending...");

    try {
      const response = await fetch("/api/agent/reply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: activeSessionId, reply }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setStatusMessage(replyStatusEl, data.error || "Failed to send reply.", true);
        return;
      }

      setStatusMessage(replyStatusEl, "Reply saved to ChatLog.");
      const detailRes = await fetch(
        `/api/agent/conversations/${encodeURIComponent(activeSessionId)}`
      );
      if (detailRes.ok) {
        const detailData = await detailRes.json();
        renderConversationMessages(detailData);
        messagesEl.scrollTop = messagesEl.scrollHeight;
      }
      const listRes = await fetch("/api/agent/conversations");
      if (listRes.ok) {
        const listData = await listRes.json();
        renderConversations(listData.conversations || []);
      }
    } catch (err) {
      setStatusMessage(replyStatusEl, "Network error sending reply.", true);
    } finally {
      sendReplyBtn.disabled = false;
    }
  }

  async function updateTicketStatus() {
    if (!activeTicketId) return;
    const newStatus = statusSelectEl.value;
    updateStatusBtn.disabled = true;
    setStatusMessage(ticketStatusMsgEl, "Updating...");

    try {
      const response = await fetch(`/api/agent/tickets/${activeTicketId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: newStatus }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setStatusMessage(ticketStatusMsgEl, data.error || "Update failed.", true);
        return;
      }

      setStatusMessage(ticketStatusMsgEl, `Ticket #${data.id} set to ${data.status}.`);
      selectedTicketBadgeEl.textContent = `#${data.id} · ${data.status}`;
      selectedTicketBadgeEl.className = `pill ${statusPillClass(data.status)}`;

      const listRes = await fetch("/api/agent/conversations");
      if (listRes.ok) {
        const listData = await listRes.json();
        renderOpenTickets(listData.open_tickets || []);
      }
    } catch (err) {
      setStatusMessage(ticketStatusMsgEl, "Network error updating ticket.", true);
    } finally {
      updateStatusBtn.disabled = false;
    }
  }

  async function loadDashboard() {
    try {
      const response = await fetch("/api/agent/conversations");
      const data = await response.json();
      if (!response.ok) {
        return;
      }

      const conversations = data.conversations || [];
      renderOpenTickets(data.open_tickets || []);
      renderConversations(conversations);

      if (activeSessionId && conversations.some((c) => c.session_id === activeSessionId)) {
        await loadConversation(activeSessionId);
      } else if (conversations.length > 0) {
        await loadConversation(conversations[0].session_id);
      }
    } catch (err) {
      conversationsListEl.innerHTML =
        '<p class="empty-state">Unable to load dashboard data.</p>';
    }
  }

  ticketSelectEl.addEventListener("change", () => {
    setStatusMessage(ticketStatusMsgEl, "");
    selectTicket(ticketSelectEl.value || null);
  });

  regenerateBtn.addEventListener("click", () => {
    if (activeSessionId) {
      loadAgentAssist(activeSessionId);
    }
  });

  sendReplyBtn.addEventListener("click", sendAgentReply);
  updateStatusBtn.addEventListener("click", updateTicketStatus);
  refreshBtn.addEventListener("click", loadDashboard);

  loadDashboard();
})();
