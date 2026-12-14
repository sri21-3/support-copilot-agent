const sessionId = "WEB-" + Math.random().toString(16).slice(2, 10).toUpperCase();
let attachedBase64 = null;
let isBusy = false;
let activeIncident = null;
let deferredInstallPrompt = null;
let pendingUpdates = [];

// Register Service Worker for PWA
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

// Backend health monitor
async function checkBackendHealth() {
  const dot = document.getElementById("backendDot");
  const txt = document.getElementById("backendStatusText");
  try {
    const r = await fetch("/api/health");
    if (r.ok) {
      dot.classList.remove("offline");
      txt.textContent = "BACKEND ONLINE";
      return;
    }
  } catch (_) {}
  dot.classList.add("offline");
  txt.textContent = "BACKEND OFFLINE";
}
setInterval(checkBackendHealth, 10000);
checkBackendHealth();

// PWA Install Prompt
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
  document.getElementById("installPwaBtn").classList.remove("hidden");
});

document.getElementById("installPwaBtn").addEventListener("click", async () => {
  if (!deferredInstallPrompt) return;
  deferredInstallPrompt.prompt();
  await deferredInstallPrompt.userChoice;
  deferredInstallPrompt = null;
  document.getElementById("installPwaBtn").classList.add("hidden");
});

// Theme Toggle
const themeBtn = document.getElementById("themeToggleBtn");
themeBtn.addEventListener("click", () => {
  const html = document.documentElement;
  const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
  html.setAttribute("data-theme", next);
  themeBtn.textContent = next === "dark" ? "☀ Light" : "🌙 Dark";
});

// Navigation
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

function switchView(viewKey) {
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewKey);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewKey}`);
  });
  if (viewKey === "kb") loadKbList();
  if (viewKey === "records") loadRecords();
}

function setBusy(busy, statusText) {
  isBusy = busy;
  document.getElementById("liveStatusText").textContent = statusText;
  document.getElementById("statusBar").classList.toggle("hidden", !busy);
  document.getElementById("sendBtn").disabled = busy;
}

// ---------------- CHAT UI ----------------
const chatFeed = document.getElementById("chatFeed");
const chatInput = document.getElementById("chatInput");

function addWelcome() {
  addBotBubble(
    "Neural Triage Online.\n\n" +
      "Describe any computer issue, paste a screenshot (Ctrl+V), or command me to deploy, remove, or patch Windows applications."
  );
}

function addUserBubble(text, imgDataUrl = null) {
  const row = document.createElement("div");
  row.className = "msg-row user";
  const bubble = document.createElement("div");
  bubble.className = "bubble";

  if (imgDataUrl) {
    const img = document.createElement("img");
    img.src = imgDataUrl;
    img.className = "chat-thumb";
    bubble.appendChild(img);
  }
  if (text) {
    const span = document.createElement("div");
    span.textContent = text;
    bubble.appendChild(span);
  }
  row.appendChild(bubble);
  chatFeed.appendChild(row);
  chatFeed.scrollTop = chatFeed.scrollHeight;
  return row;
}

function addBotBubble(text, actions = []) {
  const row = document.createElement("div");
  row.className = "msg-row bot";
  const bubble = document.createElement("div");
  bubble.className = "bubble";

  const author = document.createElement("div");
  author.className = "bubble-author";
  author.textContent = "Support Copilot AI";
  bubble.appendChild(author);

  const body = document.createElement("div");
  body.textContent = text;
  bubble.appendChild(body);

  if (actions.length > 0) {
    const actRow = document.createElement("div");
    actRow.className = "bubble-actions";
    actions.forEach((act, idx) => {
      const btn = document.createElement("button");
      btn.className = idx === 0 ? "neon-btn" : "ghost-btn";
      btn.textContent = act.label;
      btn.addEventListener("click", () => {
        actRow.querySelectorAll("button").forEach((b) => (b.disabled = true));
        act.onClick();
      });
      actRow.appendChild(btn);
    });
    bubble.appendChild(actRow);
  }

  row.appendChild(bubble);
  chatFeed.appendChild(row);
  chatFeed.scrollTop = chatFeed.scrollHeight;
  return row;
}

// Screenshot paste & upload
chatInput.addEventListener("paste", (e) => {
  const items = (e.clipboardData || {}).items || [];
  for (const item of items) {
    if (item.type.startsWith("image/")) {
      const file = item.getAsFile();
      if (file) readScreenshotFile(file, "Clipboard capture");
      e.preventDefault();
      break;
    }
  }
});

document.getElementById("screenshotFileInput").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (file) readScreenshotFile(file, file.name);
});

function readScreenshotFile(file, label) {
  const reader = new FileReader();
  reader.onload = () => {
    attachedBase64 = reader.result;
    document.getElementById("attachThumb").src = reader.result;
    document.getElementById("attachName").textContent = label;
    document.getElementById("attachPreview").classList.remove("hidden");
  };
  reader.readAsDataURL(file);
}

function clearAttachment() {
  attachedBase64 = null;
  document.getElementById("screenshotFileInput").value = "";
  document.getElementById("attachPreview").classList.add("hidden");
}

document.getElementById("removeAttachBtn").addEventListener("click", clearAttachment);

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    if (isBusy) return;
    chatInput.value = chip.dataset.prompt;
    sendChatMessage();
  });
});

document.getElementById("newChatBtn").addEventListener("click", () => {
  if (isBusy) return;
  chatFeed.innerHTML = "";
  activeIncident = null;
  clearAttachment();
  addWelcome();
});

chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendChatMessage();
  }
});

document.getElementById("sendBtn").addEventListener("click", sendChatMessage);

async function apiJson(url, options = {}) {
  const resp = await fetch(url, options);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data;
}

async function sendChatMessage() {
  if (isBusy) return;
  const text = chatInput.value.trim();
  if (!text && !attachedBase64) return;

  const imgSnap = attachedBase64;
  chatInput.value = "";
  clearAttachment();

  addUserBubble(text || "Shared a screenshot", imgSnap);
  setBusy(true, "Checking your computer...");
  const checkingRow = addBotBubble("Let me check your computer first...");

  try {
    const res = await apiJson("/api/chat/classify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        message: text,
        screenshot_base64: imgSnap,
      }),
    });

    checkingRow.remove();
    setBusy(false, "Awaiting command...");

    if (res.mode === "REPLY") {
      addBotBubble(res.message);
    } else if (res.mode === "CONFIRM_UNINSTALL") {
      addBotBubble(res.message, [
        { label: "Yes, Uninstall", onClick: () => runChatUninstall(res.request_text) },
        { label: "Cancel", onClick: () => addBotBubble("Cancelled program removal.") },
      ]);
    } else if (res.mode === "UPDATES_LIST") {
      const updates = res.updates || [];
      if (updates.length === 0) {
        addBotBubble(res.message || "System is up to date.");
      } else {
        const listText = updates
          .slice(0, 8)
          .map((u) => `• ${u.name} (${u.current} → ${u.available})`)
          .join("\n");
        addBotBubble(`${res.message}\n\n${listText}`, [
          { label: `Patch All (${updates.length})`, onClick: () => runChatUpdates(updates) },
          { label: "Open Patch Hub", onClick: () => switchView("apps") },
        ]);
      }
    } else if (res.mode === "CONFIRM_FIX") {
      addBotBubble(res.message, [
        {
          label: "Yes, Fix It",
          onClick: () => runAutonomousFix(res.combined_input, res.classification),
        },
        { label: "No, Cancel", onClick: () => addBotBubble("Standing by — no changes made.") },
      ]);
    }
  } catch (err) {
    checkingRow.remove();
    setBusy(false, "Error detected.");
    addBotBubble(`Error: ${err.message}\n\nCheck your Groq API key in Config if needed.`);
  }
}

async function runChatUninstall(requestText) {
  setBusy(true, "Removing program...");
  try {
    const res = await apiJson("/api/apps/uninstall", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_name: requestText }),
    });
    setBusy(false, "Awaiting command...");
    addBotBubble(res.user_message);
  } catch (err) {
    setBusy(false, "Error.");
    addBotBubble(`Error: ${err.message}`);
  }
}

async function runChatUpdates(updates) {
  setBusy(true, `Patching ${updates.length} items...`);
  try {
    const res = await apiJson("/api/updates/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ updates, user_approved: true }),
    });
    setBusy(false, "Awaiting command...");
    addBotBubble(res.user_message);
  } catch (err) {
    setBusy(false, "Error.");
    addBotBubble(`Error: ${err.message}`);
  }
}

async function runAutonomousFix(combinedInput, classification) {
  setBusy(true, "Running diagnostics & safe remediation...");
  try {
    const res = await apiJson("/api/chat/fix", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        combined_input: combinedInput,
        classification,
      }),
    });
    setBusy(false, "Awaiting command...");
    activeIncident = {
      incident_id: res.incident_id,
      started_at: res.started_at,
      error_summary: combinedInput,
      tech_report: res.tech_team_report,
    };

    const promptText =
      res.outcome === "NEEDS_TECH_TEAM"
        ? `${res.user_message}\n\nEscalation recommended. Draft Gmail report for the tech team?`
        : `${res.user_message}\n\nDid that resolve the issue?`;

    addBotBubble(promptText, [
      { label: "Yes, Problem Solved", onClick: markIncidentSolved },
      { label: "Draft Email to Tech Team", onClick: draftTechEmail },
    ]);
  } catch (err) {
    setBusy(false, "Error.");
    addBotBubble(`Error: ${err.message}`);
  }
}

async function markIncidentSolved() {
  if (!activeIncident) return;
  const incId = activeIncident.incident_id;
  activeIncident = null;
  const res = await apiJson("/api/chat/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, incident_id: incId }),
  });
  addBotBubble(res.message);
}

async function draftTechEmail() {
  if (!activeIncident) return;
  const payload = activeIncident;
  activeIncident = null;
  setBusy(true, "Generating escalation draft...");
  try {
    const res = await apiJson("/api/chat/escalate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    setBusy(false, "Escalation ready.");
    const d = res.draft;
    // The local backend already opens Gmail in the system browser.
    if (res.gmail_info && !res.gmail_info.browser_opened && res.gmail_info.gmail_url) {
      window.open(res.gmail_info.gmail_url, "_blank");
    }
    addBotBubble(
      `Escalation drafted and Gmail opened.\n\nTo: ${d.to}\nSubject: ${d.subject}\n\n${d.body}`
    );
  } catch (err) {
    setBusy(false, "Error.");
    addBotBubble(`Error: ${err.message}`);
  }
}

// ---------------- APP & PATCH HUB ----------------
document.getElementById("installAppBtn").addEventListener("click", async () => {
  const name = document.getElementById("appNameInput").value.trim();
  if (!name) return;
  setBusy(true, `Deploying ${name}...`);
  document.getElementById("appActionResult").textContent = `Deploying ${name}...`;
  try {
    const res = await apiJson("/api/apps/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_name: name }),
    });
    document.getElementById("appActionResult").textContent = res.user_message;
  } catch (err) {
    document.getElementById("appActionResult").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

document.getElementById("uninstallAppBtn").addEventListener("click", async () => {
  const name = document.getElementById("appNameInput").value.trim();
  if (!name || !confirm(`Uninstall ${name} from your computer?`)) return;
  setBusy(true, `Removing ${name}...`);
  document.getElementById("appActionResult").textContent = `Removing ${name}...`;
  try {
    const res = await apiJson("/api/apps/uninstall", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_name: name }),
    });
    document.getElementById("appActionResult").textContent = res.user_message;
  } catch (err) {
    document.getElementById("appActionResult").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

document.getElementById("checkUpdatesBtn").addEventListener("click", async () => {
  setBusy(true, "Scanning for updates...");
  document.getElementById("updatesStatus").textContent = "Scanning for updates...";
  const listEl = document.getElementById("updatesList");
  listEl.innerHTML = "";
  try {
    const res = await apiJson("/api/updates");
    pendingUpdates = res.updates || [];
    document.getElementById("updatesStatus").textContent = res.user_message;
    document.getElementById("applyUpdatesBtn").disabled = pendingUpdates.length === 0;
    pendingUpdates.forEach((u, idx) => {
      const lbl = document.createElement("label");
      lbl.className = "list-item";
      lbl.innerHTML = `<input type="checkbox" checked data-idx="${idx}" /> <span><strong>${u.name}</strong> (${u.current} → ${u.available})</span>`;
      listEl.appendChild(lbl);
    });
  } catch (err) {
    document.getElementById("updatesStatus").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

document.getElementById("applyUpdatesBtn").addEventListener("click", async () => {
  const checked = [...document.querySelectorAll("#updatesList input:checked")].map(
    (el) => pendingUpdates[Number(el.dataset.idx)]
  );
  if (checked.length === 0) return;
  setBusy(true, `Patching ${checked.length} item(s)...`);
  try {
    const res = await apiJson("/api/updates/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ updates: checked, user_approved: true }),
    });
    document.getElementById("updatesStatus").textContent = res.user_message;
  } catch (err) {
    document.getElementById("updatesStatus").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

// ---------------- RUNBOOK VAULT ----------------
async function loadKbList() {
  const res = await apiJson("/api/kb");
  document.getElementById("kbStatusMsg").textContent = `KB Vault: ${res.kb_dir}`;
  const listEl = document.getElementById("kbFilesList");
  listEl.innerHTML = "";
  (res.files || []).forEach((f) => {
    const div = document.createElement("div");
    div.className = "list-item";
    div.textContent = `❖ ${f.name} (${f.size_kb} KB)`;
    listEl.appendChild(div);
  });
}

document.getElementById("refreshKbBtn").addEventListener("click", loadKbList);

document.getElementById("kbFileInput").addEventListener("change", async (e) => {
  const files = [...e.target.files];
  if (files.length === 0) return;
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  setBusy(true, "Vectorizing Markdown into FAISS...");
  try {
    const res = await apiJson("/api/kb/upload", { method: "POST", body: form });
    document.getElementById("kbStatusMsg").textContent =
      `Vectorized ${res.doc_count} runbook(s) (${res.vector_count} chunks) into FAISS.`;
    await loadKbList();
  } catch (err) {
    document.getElementById("kbStatusMsg").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

document.getElementById("saveKbBtn").addEventListener("click", async () => {
  const filename = document.getElementById("kbFilenameInput").value.trim();
  const content = document.getElementById("kbContentInput").value.trim();
  if (!filename || !content) return;
  setBusy(true, "Saving & vectorizing runbook...");
  try {
    const res = await apiJson("/api/kb/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, content }),
    });
    document.getElementById("kbStatusMsg").textContent =
      `Saved ${res.saved_file}. Vectorized ${res.doc_count} runbook(s) (${res.vector_count} chunks).`;
    await loadKbList();
  } catch (err) {
    document.getElementById("kbStatusMsg").textContent = `Error: ${err.message}`;
  } finally {
    setBusy(false, "Awaiting command...");
  }
});

// ---------------- TELEMETRY & LOGS ----------------
async function loadRecords() {
  const res = await apiJson("/api/records");
  const s = res.stats;
  document.getElementById("statSolved").textContent = s.total_solved;
  document.getElementById("statTotal").textContent = s.total_issues;
  document.getElementById("statStored").textContent = `${s.stored_count} / ${s.max_stored}`;

  const byType = s.by_type || {};
  const parts = Object.entries(byType).map(
    ([k, v]) => `${k}: ${v.solved} solved / ${v.total} total`
  );
  document.getElementById("statByType").textContent =
    parts.length > 0 ? `By Issue Type: ${parts.join("   •   ")}` : "By Issue Type: No issues logged yet.";

  const tbody = document.getElementById("recordsTableBody");
  tbody.innerHTML = "";
  (res.records || []).forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${r.incident_id}</td>
      <td>${r.error_title}</td>
      <td>${r.issue_type || "App"}</td>
      <td>${r.status}</td>
      <td>${r.duration_seconds ?? "-"}</td>
    `;
    tbody.appendChild(tr);
  });
}

document.getElementById("refreshRecordsBtn").addEventListener("click", loadRecords);

// ---------------- SETTINGS MODAL ----------------
const modal = document.getElementById("settingsModal");

document.getElementById("openSettingsBtn").addEventListener("click", async () => {
  const s = await apiJson("/api/settings");
  document.getElementById("settingsApiKey").value = "";
  document.getElementById("settingsModel").value = s.llm_model;
  document.getElementById("settingsEmail").value = s.tech_team_email;
  document.getElementById("settingsStatus").textContent = s.has_api_key
    ? `Current key: ${s.masked_api_key}`
    : "No Groq API key configured yet.";
  modal.classList.remove("hidden");
});

document.getElementById("closeSettingsBtn").addEventListener("click", () => {
  modal.classList.add("hidden");
});

document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
  try {
    await apiJson("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        groq_api_key: document.getElementById("settingsApiKey").value,
        llm_model: document.getElementById("settingsModel").value,
        tech_team_email: document.getElementById("settingsEmail").value,
      }),
    });
    modal.classList.add("hidden");
  } catch (err) {
    document.getElementById("settingsStatus").textContent = err.message;
  }
});

addWelcome();
