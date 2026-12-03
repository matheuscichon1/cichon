function redirectToLoginIfUnauthorized(response) {
  if (response.status === 401) {
    window.location.href = "/login";
    return true;
  }
  return false;
}

async function loadCurrentUser() {
  try {
    const response = await fetch("/api/auth/me");
    if (!response.ok) {
      if (redirectToLoginIfUnauthorized(response)) return;
      return;
    }
    const user = await response.json();
    const userNameEl = document.getElementById("user-name");
    if (userNameEl) userNameEl.textContent = user.name;
  } catch (err) {
    // Falha silenciosa: a barra superior simplesmente não exibirá o nome.
  }
}

document.getElementById("logout-btn")?.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

loadCurrentUser();

const dropZone = document.getElementById("drop-zone");
const xmlInput = document.getElementById("xml-input");
const xsdInput = document.getElementById("xsd-input");
const jsonImportInput = document.getElementById("json-import-input");
const importJsonBtn = document.getElementById("import-json-btn");
const selectedFilesEl = document.getElementById("selected-files");
const reviewBtn = document.getElementById("review-btn");
const clearBtn = document.getElementById("clear-btn");
const errorBanner = document.getElementById("error-banner");
const resultsSection = document.getElementById("results-section");
const reportsContainer = document.getElementById("reports-container");
const dbStatusBadge = document.getElementById("db-status-badge");

const errorLookupForm = document.getElementById("error-lookup-form");
const errorCodeInput = document.getElementById("error-code-input");
const errorLookupResult = document.getElementById("error-lookup-result");

const ufSelect = document.getElementById("uf-select");
const ufResult = document.getElementById("uf-result");

let selectedFiles = [];
let currentBatch = null;
let currentFilter = "todos";

async function loadDbStatus() {
  try {
    const res = await fetch("/api/db/status");
    if (!res.ok) return;
    const data = await res.json();
    if (data.supabase_configured) {
      dbStatusBadge.textContent = "Supabase conectado";
      dbStatusBadge.classList.add("connected");
    } else {
      dbStatusBadge.textContent = "Modo local";
    }
  } catch {
    // mantém estado padrão
  }
}

async function loadUfOptions() {
  try {
    const res = await fetch("/api/legislation");
    if (!res.ok) return;
    const rules = await res.json();
    rules.forEach((rule) => {
      const opt = document.createElement("option");
      opt.value = rule.uf;
      opt.textContent = `${rule.uf} — ${rule.state_name} (ICMS ${rule.icms_internal_rate})`;
      ufSelect.appendChild(opt);
    });
  } catch {
    // ignora falha silenciosa
  }
}

async function showUfLegislation(uf) {
  if (!uf) {
    ufResult.classList.add("hidden");
    return;
  }
  ufSelect.value = uf;
  try {
    const res = await fetch(`/api/legislation/${encodeURIComponent(uf)}`);
    const data = await res.json();
    ufResult.classList.remove("hidden", "not-found");
    if (!res.ok) {
      ufResult.classList.add("not-found");
      ufResult.innerHTML = `<p>${data.detail || "Estado não encontrado."}</p>`;
      return;
    }
    ufResult.innerHTML = `
      <h3>${data.state_name} (${data.uf}) • ICMS interno: ${data.icms_internal_rate}</h3>
      <p><strong>Para você entender:</strong> ${data.client_explanation}</p>
      <p><strong>Interestadual:</strong> ${data.icms_interstate}</p>
      <p><strong>DIFAL:</strong> ${data.difal_note}</p>
      <p><a href="${data.official_portal}" target="_blank" rel="noopener">Portal oficial da SEFAZ-${data.uf}</a></p>
    `;
  } catch {
    ufResult.classList.remove("hidden");
    ufResult.classList.add("not-found");
    ufResult.innerHTML = "<p>Erro ao consultar legislação estadual.</p>";
  }
}

ufSelect.addEventListener("change", () => showUfLegislation(ufSelect.value));
document.querySelectorAll(".uf-chip").forEach((chip) => {
  chip.addEventListener("click", () => showUfLegislation(chip.dataset.uf));
});

function showError(payloadOrMessage) {
  if (typeof payloadOrMessage === "string") {
    errorBanner.innerHTML = `<strong>Atenção</strong><span>${payloadOrMessage}</span>`;
  } else {
    const title = payloadOrMessage.friendly_title || "Não foi possível concluir";
    const detail = payloadOrMessage.detail || "Erro inesperado.";
    const suggestion = payloadOrMessage.suggestion
      ? `<div><small>${payloadOrMessage.suggestion}</small></div>`
      : "";
    errorBanner.innerHTML = `<strong>${title}</strong><span>${detail}</span>${suggestion}`;
  }
  errorBanner.classList.remove("hidden");
}

function hideError() {
  errorBanner.classList.add("hidden");
  errorBanner.innerHTML = "";
}

function renderSelectedFiles() {
  selectedFilesEl.innerHTML = "";
  selectedFiles.forEach((file) => {
    const pill = document.createElement("span");
    pill.className = "file-pill";
    pill.textContent = file.name;
    selectedFilesEl.appendChild(pill);
  });
  reviewBtn.disabled = selectedFiles.length === 0;
}

function setFiles(fileList) {
  selectedFiles = Array.from(fileList || []);
  renderSelectedFiles();
}

dropZone.addEventListener("click", () => xmlInput.click());
dropZone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    xmlInput.click();
  }
});

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("dragover");
  setFiles(e.dataTransfer.files);
});

xmlInput.addEventListener("change", (e) => setFiles(e.target.files));

clearBtn.addEventListener("click", () => {
  selectedFiles = [];
  xmlInput.value = "";
  xsdInput.value = "";
  jsonImportInput.value = "";
  renderSelectedFiles();
  hideError();
  resultsSection.classList.add("hidden");
  currentBatch = null;
});

<<<<<<< HEAD
async function submitReview() {
  if (selectedFiles.length === 0) return;
  clearError();
  reviewBtn.disabled = true;
  reviewBtn.textContent = "Analisando...";

  try {
    const formData = new FormData();
    for (const file of selectedFiles) {
      formData.append("files", file);
    }
    if (xsdInput.files?.[0]) {
      formData.append("xsd", xsdInput.files[0]);
    }

    const response = await fetch("/api/review", {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      if (redirectToLoginIfUnauthorized(response)) return;
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || `Erro HTTP ${response.status}`);
    }

    lastBatchReport = await response.json();
    renderBatchReport(lastBatchReport);
  } catch (err) {
    showError(`Falha ao revisar XML(s): ${err.message}`);
  } finally {
    reviewBtn.disabled = selectedFiles.length === 0;
    reviewBtn.textContent = "Revisar XMLs";
=======
reviewBtn.addEventListener("click", async () => {
  if (!selectedFiles.length) return;
  hideError();
  const formData = new FormData();
  selectedFiles.forEach((file) => formData.append("files", file));
  if (xsdInput.files && xsdInput.files[0]) {
    formData.append("xsd", xsdInput.files[0]);
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)
  }
  try {
<<<<<<< HEAD
    const response = await fetch(`/api/review/sample/${encodeURIComponent(sampleId)}`, {
      method: "POST",
    });
    if (!response.ok) {
      if (redirectToLoginIfUnauthorized(response)) return;
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || `Erro HTTP ${response.status}`);
=======
    const res = await fetch("/api/review", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) {
      showError(data);
      return;
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)
    }
    renderBatch(data);
  } catch {
    showError("Erro de conexão ao enviar os arquivos.");
  }
});

importJsonBtn.addEventListener("click", () => jsonImportInput.click());

jsonImportInput.addEventListener("change", async (e) => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  hideError();
  const formData = new FormData();
  formData.append("file", file);
  try {
    const res = await fetch("/api/import/json", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) {
      showError(data);
      return;
    }
    renderBatch(data);
  } catch {
    showError("Erro de conexão ao importar o JSON.");
  }
});

document.querySelectorAll(".btn-sample").forEach((btn) => {
  btn.addEventListener("click", async () => {
    hideError();
    const sampleId = btn.dataset.sample;
    try {
      const res = await fetch(`/api/review/sample/${sampleId}`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showError(data);
        return;
      }
      renderBatch(data);
    } catch {
      showError("Erro de conexão ao carregar exemplo.");
    }
  });
});

async function lookupErrorCode(code) {
  const trimmed = (code || "").trim();
  if (!trimmed) return;
  errorCodeInput.value = trimmed;
  try {
    const res = await fetch(`/api/errors/${encodeURIComponent(trimmed)}`);
    const data = await res.json();
    errorLookupResult.classList.remove("hidden", "not-found");
    if (!res.ok) {
      errorLookupResult.classList.add("not-found");
      errorLookupResult.innerHTML = `<p>${data.detail || "Código não encontrado."}</p>`;
      return;
    }
    errorLookupResult.innerHTML = `
      <h3>${data.code} — ${data.title}</h3>
      <p><strong>O que significa:</strong> ${data.description}</p>
      <p><strong>Como resolver:</strong> ${data.how_to_fix}</p>
    `;
  } catch {
    errorLookupResult.classList.remove("hidden");
    errorLookupResult.classList.add("not-found");
    errorLookupResult.innerHTML = "<p>Erro ao consultar o código.</p>";
  }
}

errorLookupForm.addEventListener("submit", (e) => {
  e.preventDefault();
  lookupErrorCode(errorCodeInput.value);
});

document.querySelectorAll(".chip-btn").forEach((chip) => {
  chip.addEventListener("click", () => lookupErrorCode(chip.dataset.code));
});

document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentFilter = btn.dataset.filter;
    if (currentBatch) renderReports(currentBatch.reports);
  });
});

function renderBatch(batch) {
  currentBatch = batch;
  document.getElementById("kpi-total").textContent = batch.total_files;
  document.getElementById("kpi-approved").textContent = batch.approved_count;
  document.getElementById("kpi-warning").textContent = batch.warning_count;
  document.getElementById("kpi-rejected").textContent = batch.rejected_count;
  document.getElementById("kpi-issues").textContent = batch.total_issues;
  resultsSection.classList.remove("hidden");
  renderReports(batch.reports);
}

function renderReports(reports) {
  reportsContainer.innerHTML = "";
  reports.forEach((report) => {
    const issues = currentFilter === "todos"
      ? report.issues
      : report.issues.filter((i) => i.severity === currentFilter);

    const card = document.createElement("article");
    card.className = "report-card";
    const statusLabel = {
      aprovada: "Aprovada",
      aprovada_com_alertas: "Aprovada com alertas",
      reprovada: "Reprovada",
    }[report.status] || report.status;

    const docLabel = report.document_type === "nfse_nacional"
      ? "NFS-e Nacional"
      : report.document_type.toUpperCase();

    card.innerHTML = `
      <div class="report-header">
        <strong>${report.filename} (${docLabel})</strong>
        <span class="status-badge status-${report.status}">${statusLabel}</span>
      </div>
      <div class="summary-grid">
        <div><strong>Número:</strong> ${report.summary.number || "-"}</div>
        <div><strong>Emitente:</strong> ${report.summary.emitter_name || report.summary.emitter_document || "-"}</div>
        <div><strong>Valor total:</strong> ${report.summary.total_value || "-"}</div>
        <div><strong>Ocorrências:</strong> ${issues.length}</div>
      </div>
      <div class="issue-list">
        ${issues.length === 0 ? "<p>Nenhuma ocorrência para este filtro.</p>" : issues.map((issue) => `
          <div class="issue-item ${issue.severity}">
            <div class="issue-meta">${issue.code} • ${issue.severity.toUpperCase()} • ${issue.location}</div>
            <div>${issue.message}</div>
            ${issue.suggestion ? `<div><strong>Como corrigir:</strong> ${issue.suggestion}</div>` : ""}
          </div>
        `).join("")}
      </div>
    `;
    reportsContainer.appendChild(card);
  });
}

document.getElementById("export-json-btn").addEventListener("click", () => {
  if (!currentBatch) return;
  const blob = new Blob([JSON.stringify(currentBatch, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "relatorio-notas.json";
  a.click();
});

document.getElementById("export-csv-btn").addEventListener("click", () => {
  if (!currentBatch) return;
  const rows = [["arquivo", "tipo", "status", "codigo", "severidade", "mensagem"]];
  currentBatch.reports.forEach((r) => {
    if (r.issues.length === 0) {
      rows.push([r.filename, r.document_type, r.status, "", "", "Sem ocorrências"]);
    } else {
      r.issues.forEach((i) => {
        rows.push([r.filename, r.document_type, r.status, i.code, i.severity, i.message.replaceAll('"', '""')]);
      });
    }
  });
  const csv = rows.map((row) => row.map((cell) => `"${cell}"`).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "relatorio-notas.csv";
  a.click();
});

loadDbStatus();
loadUfOptions();

// Navegação lateral
const pageTitle = document.getElementById("page-title");
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = document.getElementById(btn.dataset.panel);
    if (target) target.classList.add("active");
    pageTitle.textContent = btn.textContent;
  });
});

// Modo AMOLED
const themeBtn = document.getElementById("theme-toggle-btn");
if (localStorage.getItem("kmmsys_theme") === "amoled") {
  document.body.classList.add("amoled");
  themeBtn.textContent = "Modo Claro";
}
themeBtn.addEventListener("click", () => {
  const isAmoled = document.body.classList.toggle("amoled");
  localStorage.setItem("kmmsys_theme", isAmoled ? "amoled" : "light");
  themeBtn.textContent = isAmoled ? "Modo Claro" : "Modo AMOLED";
});

// Diários Oficiais
async function searchGazettes(query = "") {
  const res = await fetch(`/api/gazettes?q=${encodeURIComponent(query)}`);
  const items = await res.json();
  const container = document.getElementById("gazette-results");
  container.innerHTML = items.length
    ? items.map((g) => `
        <div class="gazette-item">
          <strong>${g.name}</strong> (${g.uf} • ${g.scope})
          <p>${g.summary}</p>
          <a href="${g.portal_url}" target="_blank" rel="noopener">Acessar Diário Oficial</a>
        </div>
      `).join("")
    : "<p>Nenhum diário encontrado.</p>";
}

document.getElementById("gazette-form").addEventListener("submit", (e) => {
  e.preventDefault();
  searchGazettes(document.getElementById("gazette-query-input").value);
});
searchGazettes();

// Reforma Tributária
async function loadTaxReformNotes() {
  const res = await fetch("/api/tax-reform");
  if (!res.ok) return;
  const notes = await res.json();
  document.getElementById("tax-reform-list").innerHTML = notes.map((n) => `
    <div class="gazette-item">
      <strong>${n.code} — ${n.title}</strong> (${n.effective_period})
      <p>${n.summary}</p>
      <small><strong>Campos:</strong> ${n.required_fields.join(", ")}</small>
    </div>
  `).join("");
}
loadTaxReformNotes();

// Login e envio automático de senha
const authFeedback = document.getElementById("auth-feedback");
document.getElementById("request-pass-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("auth-email-input").value.trim();
  const res = await fetch("/api/auth/request-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  const data = await res.json();
  authFeedback.classList.remove("hidden", "not-found");
  if (!res.ok) authFeedback.classList.add("not-found");
  authFeedback.innerHTML = `<p>${data.message || data.detail}</p>`;
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("auth-email-input").value.trim();
  const password = document.getElementById("auth-pass-input").value.trim();
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await res.json();
  authFeedback.classList.remove("hidden", "not-found");
  if (!res.ok) {
    authFeedback.classList.add("not-found");
    authFeedback.innerHTML = `<p>${data.detail || "Falha no login."}</p>`;
    return;
  }
  authFeedback.innerHTML = `<p>${data.message}</p>`;
  const badge = document.getElementById("user-session-badge");
  badge.textContent = data.email;
  badge.classList.remove("hidden");
  badge.classList.add("connected");
});

document.getElementById("apply-json-fix-btn").addEventListener("click", async () => {
  hideError();
  const origRaw = document.getElementById("json-original-input").value.trim();
  const modRaw = document.getElementById("json-modified-input").value.trim();
  if (!origRaw || !modRaw) {
    showError("Preencha o JSON Original e o JSON Corrigido para comparar.");
    return;
  }
  let original, modified;
  try {
    original = JSON.parse(origRaw);
    modified = JSON.parse(modRaw);
  } catch {
    showError("Um dos campos JSON não está em formato JSON válido.");
    return;
  }
  try {
    const res = await fetch("/api/json/apply-fix", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ original, modified }),
    });
    const data = await res.json();
    if (!res.ok) {
      showError(data);
      return;
    }
    const diffEl = document.getElementById("git-diff-output");
    diffEl.classList.remove("hidden");
    diffEl.innerHTML = data.diff_lines.length
      ? data.diff_lines.map((line) => {
          const cls = line.startsWith("+") ? "diff-add" : line.startsWith("-") ? "diff-del" : "diff-ctx";
          return `<span class="${cls}">${line.replaceAll("<", "&lt;")}</span>`;
        }).join("")
      : '<span class="diff-ctx">Nenhuma diferença encontrada.</span>';

    const msgBox = document.getElementById("accounting-msg-box");
    msgBox.classList.remove("hidden");
    msgBox.innerHTML = `
      <h3>Mensagem de Validação para Contabilidade (${data.changed_fields_count} alteração(ões))</h3>
      <p>${data.accounting_message}</p>
    `;
    renderBatch(data.review);
  } catch {
    showError("Erro de conexão ao enviar correção via API.");
  }
});

document.getElementById("chat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("chat-input");
  const text = input.value.trim();
  if (!text) return;
  const messagesEl = document.getElementById("chat-messages");
  const userBubble = document.createElement("div");
  userBubble.className = "chat-bubble user";
  userBubble.textContent = text;
  messagesEl.appendChild(userBubble);
  input.value = "";

  try {
    const res = await fetch("/api/assistant/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });
    const data = await res.json();
    const botBubble = document.createElement("div");
    botBubble.className = "chat-bubble bot";
    botBubble.textContent = data.reply || "Sem resposta.";
    messagesEl.appendChild(botBubble);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  } catch {
    const botBubble = document.createElement("div");
    botBubble.className = "chat-bubble bot";
    botBubble.textContent = "Erro ao consultar o assistente.";
    messagesEl.appendChild(botBubble);
  }
});


// --- Navegação por abas e novos módulos ---
(function initExtendedModules() {
  const navTabs = document.querySelectorAll(".nav-tab");
  const panels = document.querySelectorAll(".tab-panel");

  function switchTab(tabId) {
    navTabs.forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tabId));
    panels.forEach((panel) => panel.classList.toggle("hidden", panel.id !== tabId));

    if (tabId === "tab-dashboard") loadDashboard();
    if (tabId === "tab-reforma") loadReformaNotes();
    if (tabId === "tab-ai") loadFaqs();
    if (tabId === "tab-cfop") loadCfop();
    if (tabId === "tab-ncm") loadNcm();
  }

  navTabs.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function loadDashboard() {
    const cardsEl = document.getElementById("dashboard-cards");
    const recentEl = document.getElementById("dashboard-recent-notes");
    const sefazEl = document.getElementById("dashboard-sefaz-notes");
    if (!cardsEl) return;

    try {
      const resp = await fetch("/api/dashboard/summary");
      if (!resp.ok) return;
      const data = await resp.json();
      const s = data.notes_summary;

      cardsEl.innerHTML = `
        <div class="summary-card"><span>Notas Analisadas</span><strong>${s.total_notes}</strong></div>
        <div class="summary-card"><span>Aprovadas</span><strong style="color:#22c55e">${s.approved}</strong></div>
        <div class="summary-card"><span>Com Avisos</span><strong style="color:#f59e0b">${s.with_warnings}</strong></div>
        <div class="summary-card"><span>Rejeitadas</span><strong style="color:#ef4444">${s.rejected}</strong></div>
        <div class="summary-card"><span>Valor Total</span><strong>R$ ${Number(s.total_value || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2 })}</strong></div>
      `;

      if (!data.recent_notes.length) {
        recentEl.innerHTML = `<p class="muted">Nenhuma nota analisada ainda. Acesse a aba <strong>Revisor XML</strong> para enviar ou testar um XML.</p>`;
      } else {
        recentEl.innerHTML = `
          <table class="data-table">
            <thead><tr><th>Arquivo</th><th>Tipo</th><th>Status</th><th>Erros</th><th>Avisos</th></tr></thead>
            <tbody>
              ${data.recent_notes
                .map(
                  (n) => `<tr>
                    <td>${esc(n.filename)}</td>
                    <td>${esc(n.doc_type)}</td>
                    <td>${esc(n.status)}</td>
                    <td>${n.errors_count}</td>
                    <td>${n.warnings_count}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        `;
      }

      sefazEl.innerHTML = data.sefaz_summary
        .map(
          (nt) => `
          <div class="note-item">
            <div class="note-item-header"><span>${esc(nt.source)} • ${esc(nt.code)}</span><span>${esc(nt.published_at)}</span></div>
            <h4>${esc(nt.title)}</h4>
            <p>${esc(nt.summary)}</p>
          </div>
        `
        )
        .join("");
    } catch (err) {
      console.error("Erro ao carregar dashboard", err);
    }
  }

  document.getElementById("refresh-dashboard-btn")?.addEventListener("click", loadDashboard);

  async function runSefazScraper(btn) {
    if (btn) btn.disabled = true;
    try {
      await fetch("/api/scrapers/sefaz/run", { method: "POST" });
      await loadDashboard();
      await loadReformaNotes();
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  document.getElementById("run-sefaz-scraper-btn")?.addEventListener("click", (e) => runSefazScraper(e.target));
  document.getElementById("reforma-scrape-btn")?.addEventListener("click", (e) => runSefazScraper(e.target));
  document.getElementById("reforma-notes-search")?.addEventListener("input", loadReformaNotes);

  async function loadReformaNotes() {
    const listEl = document.getElementById("reforma-notes-list");
    if (!listEl) return;
    const q = document.getElementById("reforma-notes-search")?.value || "";
    const resp = await fetch(`/api/technical-notes?category=ALL&q=${encodeURIComponent(q)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    listEl.innerHTML = data.items
      .map(
        (nt) => `
        <div class="note-item">
          <div class="note-item-header"><span>${esc(nt.source)} • ${esc(nt.code)} (${esc(nt.category)})</span><span>${esc(nt.published_at)}</span></div>
          <h4>${nt.url ? `<a href="${esc(nt.url)}" target="_blank" rel="noopener noreferrer">${esc(nt.title)} ↗</a>` : esc(nt.title)}</h4>
          <p>${esc(nt.summary)}</p>
        </div>
      `
      )
      .join("");
  }

  function updateSimulator() {
    const valor = parseFloat(document.getElementById("sim-valor")?.value || "0") || 0;
    const ano = document.getElementById("sim-ano")?.value || "2026";
    const rates = {
      "2026": { cbs: 0.9, ibs: 0.1, desc: "Alíquota-teste compensável com PIS/COFINS" },
      "2027": { cbs: 8.8, ibs: 0.1, desc: "Entrada da CBS plena + extinção de PIS/COFINS" },
      "2029": { cbs: 8.8, ibs: 1.77, desc: "10% de transição do IBS (redução de 10% ICMS/ISS)" },
      "2030": { cbs: 8.8, ibs: 3.54, desc: "20% de transição do IBS" },
      "2031": { cbs: 8.8, ibs: 5.31, desc: "30% de transição do IBS" },
      "2032": { cbs: 8.8, ibs: 7.08, desc: "40% de transição do IBS" },
      "2033": { cbs: 8.8, ibs: 17.7, desc: "Transição concluída (extinção total ICMS/ISS)" },
    };
    const r = rates[ano] || rates["2026"];
    const valCbs = (valor * r.cbs) / 100;
    const valIbs = (valor * r.ibs) / 100;
    const outEl = document.getElementById("sim-result");
    if (outEl) {
      outEl.innerHTML = `
        <strong>${esc(r.desc)}</strong><br>
        CBS (${r.cbs}%): <strong>R$ ${valCbs.toFixed(2)}</strong> &nbsp;|&nbsp;
        IBS (${r.ibs}%): <strong>R$ ${valIbs.toFixed(2)}</strong> &nbsp;|&nbsp;
        Total IBS+CBS: <strong>R$ ${(valCbs + valIbs).toFixed(2)}</strong>
      `;
    }
  }

  document.getElementById("sim-valor")?.addEventListener("input", updateSimulator);
  document.getElementById("sim-ano")?.addEventListener("change", updateSimulator);
  updateSimulator();

  async function loadFaqs(q = "") {
    const listEl = document.getElementById("faq-list");
    if (!listEl) return;
    const resp = await fetch(`/api/ai/faqs?q=${encodeURIComponent(q)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    listEl.innerHTML = data.items
      .map(
        (f) => `
        <div class="note-item">
          <div class="note-item-header"><span>${esc(f.code)} • ${esc(f.doc_type)}</span><span>${esc(f.category)}</span></div>
          <h4>${esc(f.title)}</h4>
          <p>${esc(f.description)}</p>
          <p style="margin-top:6px; color:#93c5fd;"><strong>Solução:</strong> ${esc(f.solution)}</p>
        </div>
      `
      )
      .join("");
  }

  document.getElementById("faq-filter-input")?.addEventListener("input", (e) => loadFaqs(e.target.value));
  document.getElementById("faq-scrape-btn")?.addEventListener("click", async () => {
    await fetch("/api/scrapers/faq/run", { method: "POST" });
    await loadFaqs(document.getElementById("faq-filter-input")?.value || "");
  });

  document.getElementById("ai-ask-btn")?.addEventListener("click", async () => {
    const q = document.getElementById("ai-question-input")?.value || "";
    const box = document.getElementById("ai-answer-box");
    if (!box) return;
    const resp = await fetch("/api/ai/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    box.classList.remove("hidden");
    box.innerHTML = esc(data.answer).replace(/\n/g, "<br>");
  });

  async function loadCfop() {
    const q = document.getElementById("cfop-search-input")?.value || "";
    const opType = document.getElementById("cfop-type-select")?.value || "ALL";
    const out = document.getElementById("cfop-results");
    if (!out) return;
    const resp = await fetch(`/api/cfop?q=${encodeURIComponent(q)}&op_type=${encodeURIComponent(opType)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    out.innerHTML = `
      <table class="data-table">
        <thead><tr><th>CFOP</th><th>Tipo</th><th>Descrição</th><th>Aplicação</th></tr></thead>
        <tbody>
          ${data.items
            .map(
              (c) => `<tr>
                <td><strong>${esc(c.code)}</strong></td>
                <td>${esc(c.type)}</td>
                <td>${esc(c.description)}</td>
                <td class="muted">${esc(c.notes)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  document.getElementById("cfop-search-input")?.addEventListener("input", loadCfop);
  document.getElementById("cfop-type-select")?.addEventListener("change", loadCfop);

  async function loadNcm() {
    const q = document.getElementById("ncm-search-input")?.value || "";
    const out = document.getElementById("ncm-results");
    const badge = document.getElementById("ncm-source-badge");
    if (!out) return;
    const resp = await fetch(`/api/ncm?q=${encodeURIComponent(q)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (badge) {
      badge.textContent = `Fonte: ${data.source === "brasilapi" ? "BrasilAPI (Tabela Oficial)" : "Base Local"} • ${data.items.length} resultado(s)`;
    }
    out.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Código NCM</th><th>Descrição</th><th>Unidade</th></tr></thead>
        <tbody>
          ${data.items
            .map(
              (n) => `<tr>
                <td><strong>${esc(n.code)}</strong></td>
                <td>${esc(n.description)}</td>
                <td>${esc(n.unit)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  document.getElementById("ncm-search-btn")?.addEventListener("click", loadNcm);
  document.getElementById("ncm-search-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadNcm();
  });

  async function loadReformaTabela() {
    const q = document.getElementById("reforma-search-input")?.value || "";
    const cst = document.getElementById("reforma-cst-select")?.value || "ALL";
    const out = document.getElementById("reforma-results");
    if (!out) return;
    const resp = await fetch(`/api/reforma?q=${encodeURIComponent(q)}&cst=${encodeURIComponent(cst)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    out.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>cIndOp</th>
            <th>Operação / Local (Art. 11)</th>
            <th>CST</th>
            <th>cClassTrib</th>
            <th>Base Legal</th>
          </tr>
        </thead>
        <tbody>
          ${data.items
            .map(
              (r) => `<tr>
                <td><strong>${esc(r.cIndOp)}</strong></td>
                <td><strong>${esc(r.operacao)}</strong><br><span class="muted">${esc(r.local_operacao)}</span></td>
                <td><strong>${esc(r.cst)}</strong><br><span class="muted">${esc(r.cst_desc)}</span></td>
                <td><strong>${esc(r.cClassTrib)}</strong><br><span class="muted">${esc(r.cClassTrib_desc)}</span></td>
                <td>${esc(r.base_legal)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  document.getElementById("reforma-search-btn")?.addEventListener("click", loadReformaTabela);
  document.getElementById("reforma-search-input")?.addEventListener("input", loadReformaTabela);
  document.getElementById("reforma-cst-select")?.addEventListener("change", loadReformaTabela);
  document.querySelector('[data-tab="tab-reforma-tabela"]')?.addEventListener("click", loadReformaTabela);

  async function loadNfseServices() {
    const q = document.getElementById("nfse-service-search-input")?.value || "";
    const group = document.getElementById("nfse-service-group-select")?.value || "ALL";
    const out = document.getElementById("nfse-service-results");
    if (!out) return;
    const resp = await fetch(`/api/nfse-services?q=${encodeURIComponent(q)}&group=${encodeURIComponent(group)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    out.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Item LC 116</th>
            <th>Grupo</th>
            <th>Descrição do Serviço</th>
            <th>NBS</th>
            <th>cIndOp</th>
            <th>ISS Padrão</th>
          </tr>
        </thead>
        <tbody>
          ${data.items
            .map(
              (s) => `<tr>
                <td><strong>${esc(s.code)}</strong></td>
                <td>${esc(s.group)}</td>
                <td>${esc(s.description)}</td>
                <td>${esc(s.nbs)}</td>
                <td><strong>${esc(s.cIndOp)}</strong></td>
                <td>${esc(s.aliquota)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  document.getElementById("nfse-service-search-btn")?.addEventListener("click", loadNfseServices);
  document.getElementById("nfse-service-search-input")?.addEventListener("input", loadNfseServices);
  document.getElementById("nfse-service-group-select")?.addEventListener("change", loadNfseServices);
  document.querySelector('[data-tab="tab-nfse-services"]')?.addEventListener("click", loadNfseServices);

  // Carrega o Dashboard inicialmente
  loadDashboard();

  const themeSelect = document.getElementById("theme-select");
  const savedTheme = localStorage.getItem("cichon-theme") || "system";
  document.documentElement.setAttribute("data-theme", savedTheme);
  if (themeSelect) {
    themeSelect.value = savedTheme;
    themeSelect.addEventListener("change", () => {
      const next = themeSelect.value || "system";
      localStorage.setItem("cichon-theme", next);
      document.documentElement.setAttribute("data-theme", next);
    });
  }

  // Comparador XML / JSON com auto-detecção
  function detectFormat(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) return "empty";
    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      try {
        JSON.parse(trimmed);
        return "JSON";
      } catch {
        return "JSON (inválido)";
      }
    }
    if (trimmed.startsWith("<")) {
      return "XML";
    }
    return "Texto";
  }

  function formatXmlString(xml) {
    const reg = /(>)(<)(\/*)/g;
    const formatted = xml.replace(reg, "$1\n$2$3");
    let pad = 0;
    return formatted
      .split("\n")
      .map((line) => {
        let indent = 0;
        if (line.match(/.+<\/\w[^>]*>$/)) {
          indent = 0;
        } else if (line.match(/^<\/\w/)) {
          if (pad > 0) pad -= 1;
        } else if (line.match(/^<\w([^>]*[^/])?>.*$/)) {
          indent = 1;
        }
        const out = "  ".repeat(pad) + line.trim();
        pad += indent;
        return out;
      })
      .join("\n");
  }

  function normalizeForDiff(text, fmt) {
    const trimmed = (text || "").trim();
    if (!trimmed) return [];
    if (fmt === "JSON") {
      try {
        return JSON.stringify(JSON.parse(trimmed), null, 2).split("\n");
      } catch {
        return trimmed.split("\n");
      }
    }
    if (fmt === "XML") {
      return formatXmlString(trimmed).split("\n");
    }
    return trimmed.split("\n");
  }

  function updateCompBadge(textareaId, badgeId) {
    const text = document.getElementById(textareaId)?.value || "";
    const badge = document.getElementById(badgeId);
    if (!badge) return "";
    const fmt = detectFormat(text);
    badge.textContent = fmt === "empty" ? "Aguardando" : `${fmt} detectado`;
    return fmt;
  }

  function bindCompFile(fileInputId, textareaId, badgeId) {
    document.getElementById(fileInputId)?.addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const ta = document.getElementById(textareaId);
        if (ta) {
          ta.value = String(reader.result || "");
          updateCompBadge(textareaId, badgeId);
        }
      };
      reader.readAsText(file, "utf-8");
    });
  }

  bindCompFile("comp-file-left", "comp-left", "comp-badge-left");
  bindCompFile("comp-file-right", "comp-right", "comp-badge-right");
  document.getElementById("comp-left")?.addEventListener("input", () => updateCompBadge("comp-left", "comp-badge-left"));
  document.getElementById("comp-right")?.addEventListener("input", () => updateCompBadge("comp-right", "comp-badge-right"));

  document.getElementById("comp-compare-btn")?.addEventListener("click", () => {
    const leftText = document.getElementById("comp-left")?.value || "";
    const rightText = document.getElementById("comp-right")?.value || "";
    const fmtLeft = updateCompBadge("comp-left", "comp-badge-left");
    const fmtRight = updateCompBadge("comp-right", "comp-badge-right");

    const linesA = normalizeForDiff(leftText, fmtLeft);
    const linesB = normalizeForDiff(rightText, fmtRight);
    const maxLen = Math.max(linesA.length, linesB.length);
    const out = [];
    let diffs = 0;

    for (let i = 0; i < maxLen; i += 1) {
      const a = linesA[i];
      const b = linesB[i];
      if (a === b) {
        out.push(`  ${esc(a ?? "")}`);
      } else {
        diffs += 1;
        if (a !== undefined) out.push(`<span style="color: var(--err);">- ${esc(a)}</span>`);
        if (b !== undefined) out.push(`<span style="color: var(--ok);">+ ${esc(b)}</span>`);
      }
    }

    const summary = document.getElementById("comp-summary");
    if (summary) {
      summary.textContent = diffs === 0
        ? `Nenhuma diferença encontrada (${fmtLeft} × ${fmtRight}).`
        : `${diffs} linha(s) com diferença (${fmtLeft} × ${fmtRight}).`;
    }
    const diffEl = document.getElementById("comp-diff-output");
    if (diffEl) {
      diffEl.innerHTML = out.join("\n") || "Nenhum conteúdo para comparar.";
    }
  });

  document.getElementById("comp-clear-btn")?.addEventListener("click", () => {
    ["comp-left", "comp-right"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    ["comp-file-left", "comp-file-right"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    updateCompBadge("comp-left", "comp-badge-left");
    updateCompBadge("comp-right", "comp-badge-right");
    const summary = document.getElementById("comp-summary");
    if (summary) summary.textContent = "";
    const diffEl = document.getElementById("comp-diff-output");
    if (diffEl) diffEl.innerHTML = "";
  });
})();
