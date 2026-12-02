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
const selectedFilesEl = document.getElementById("selected-files");
const reviewBtn = document.getElementById("review-btn");
const clearBtn = document.getElementById("clear-btn");
const errorBanner = document.getElementById("error-banner");
const resultsSection = document.getElementById("results-section");
const reportsContainer = document.getElementById("reports-container");

let selectedFiles = [];
let lastBatchReport = null;
let currentFilter = "todos";

const STATUS_LABELS = {
  aprovada: "Aprovada",
  aprovada_com_alertas: "Aprovada com alertas",
  reprovada: "Reprovada",
};

const SEVERITY_LABELS = {
  critico: "Crítico",
  alerta: "Alerta",
  info: "Info",
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showError(message) {
  errorBanner.textContent = message;
  errorBanner.classList.remove("hidden");
}

function clearError() {
  errorBanner.textContent = "";
  errorBanner.classList.add("hidden");
}

function renderSelectedFiles() {
  selectedFilesEl.innerHTML = "";
  for (const file of selectedFiles) {
    const chip = document.createElement("span");
    chip.className = "file-chip";
    chip.textContent = file.name;
    selectedFilesEl.appendChild(chip);
  }
  reviewBtn.disabled = selectedFiles.length === 0;
}

function setSelectedFiles(fileList) {
  selectedFiles = Array.from(fileList || []);
  renderSelectedFiles();
}

dropZone.addEventListener("click", () => xmlInput.click());
dropZone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    xmlInput.click();
  }
});

xmlInput.addEventListener("change", (event) => {
  setSelectedFiles(event.target.files);
});

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  if (event.dataTransfer?.files?.length) {
    setSelectedFiles(event.dataTransfer.files);
  }
});

clearBtn.addEventListener("click", () => {
  selectedFiles = [];
  xmlInput.value = "";
  xsdInput.value = "";
  lastBatchReport = null;
  renderSelectedFiles();
  clearError();
  resultsSection.classList.add("hidden");
  reportsContainer.innerHTML = "";
});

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
  }
}

async function runSample(sampleId) {
  clearError();
  try {
    const response = await fetch(`/api/review/sample/${encodeURIComponent(sampleId)}`, {
      method: "POST",
    });
    if (!response.ok) {
      if (redirectToLoginIfUnauthorized(response)) return;
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || `Erro HTTP ${response.status}`);
    }
    lastBatchReport = await response.json();
    renderBatchReport(lastBatchReport);
  } catch (err) {
    showError(`Falha ao executar exemplo: ${err.message}`);
  }
}

reviewBtn.addEventListener("click", submitReview);

document.querySelectorAll(".btn-sample").forEach((btn) => {
  btn.addEventListener("click", () => runSample(btn.dataset.sample));
});

document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentFilter = btn.dataset.filter;
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    if (lastBatchReport) {
      renderBatchReport(lastBatchReport);
    }
  });
});

function renderBatchReport(batch) {
  resultsSection.classList.remove("hidden");
  document.getElementById("kpi-total").textContent = batch.total_files;
  document.getElementById("kpi-approved").textContent = batch.approved_count;
  document.getElementById("kpi-warning").textContent = batch.warning_count;
  document.getElementById("kpi-rejected").textContent = batch.rejected_count;
  document.getElementById("kpi-issues").textContent = batch.total_issues;

  reportsContainer.innerHTML = batch.reports.map(renderSingleReport).join("");
}

function renderSingleReport(report) {
  const s = report.summary || {};
  const filteredIssues = report.issues.filter(
    (issue) => currentFilter === "todos" || issue.severity === currentFilter
  );

  const issuesHtml =
    filteredIssues.length === 0
      ? `<div class="empty-issues">${
          report.issues.length === 0
            ? "Nenhuma inconsistência encontrada neste XML."
            : "Nenhuma ocorrência para o filtro selecionado."
        }</div>`
      : filteredIssues
          .map(
            (issue) => `
          <div class="issue-card issue-${escapeHtml(issue.severity)}">
            <div class="issue-meta">
              <span class="sev-pill sev-${escapeHtml(issue.severity)}">${escapeHtml(
                SEVERITY_LABELS[issue.severity] || issue.severity
              )}</span>
              <span class="issue-code">${escapeHtml(issue.code)}</span>
              <span class="issue-loc">${escapeHtml(issue.location)}</span>
            </div>
            <p class="issue-msg">${escapeHtml(issue.message)}</p>
            ${
              issue.expected || issue.actual
                ? `<div class="issue-diff">
                    ${issue.expected ? `<strong>Esperado:</strong> ${escapeHtml(issue.expected)} ` : ""}
                    ${issue.actual ? `<strong>Encontrado:</strong> ${escapeHtml(issue.actual)}` : ""}
                  </div>`
                : ""
            }
            ${
              issue.suggestion
                ? `<div class="issue-suggestion"><strong>Sugestão:</strong> ${escapeHtml(issue.suggestion)}</div>`
                : ""
            }
          </div>
        `
          )
          .join("");

  return `
    <article class="report-card">
      <div class="report-header">
        <div class="report-title-wrap">
          <div class="report-title">
            <span>${escapeHtml(report.filename)}</span>
            <span class="doc-tag">${escapeHtml(report.document_type)}</span>
          </div>
          <small style="color: var(--muted);">
            Críticos: ${report.counts.critico} · Alertas: ${report.counts.alerta} · Info: ${report.counts.info}
          </small>
        </div>
        <span class="status-badge status-${escapeHtml(report.status)}">
          ${escapeHtml(STATUS_LABELS[report.status] || report.status)}
        </span>
      </div>

      <div class="summary-grid">
        <div class="summary-item"><span>Número / Série</span><strong>${escapeHtml(s.number || "—")}${s.series ? ` / ${escapeHtml(s.series)}` : ""}</strong></div>
        <div class="summary-item"><span>Emitente / Prestador</span><strong>${escapeHtml(s.emitter_name || "—")}${s.emitter_document ? ` (${escapeHtml(s.emitter_document)})` : ""}</strong></div>
        <div class="summary-item"><span>Destinatário / Tomador</span><strong>${escapeHtml(s.recipient_name || "—")}${s.recipient_document ? ` (${escapeHtml(s.recipient_document)})` : ""}</strong></div>
        <div class="summary-item"><span>Itens</span><strong>${escapeHtml(s.items_count ?? 0)}</strong></div>
        <div class="summary-item"><span>Valor Total</span><strong>R$ ${escapeHtml(s.total_value || "0.00")}</strong></div>
        <div class="summary-item"><span>Chave / Código</span><strong>${escapeHtml(s.access_key || "—")}</strong></div>
      </div>

      <div class="issues-list">
        ${issuesHtml}
      </div>
    </article>
  `;
}

function downloadBlob(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

document.getElementById("export-json-btn").addEventListener("click", () => {
  if (!lastBatchReport) return;
  downloadBlob(
    JSON.stringify(lastBatchReport, null, 2),
    "relatorio-revisao-nf.json",
    "application/json"
  );
});

document.getElementById("export-csv-btn").addEventListener("click", () => {
  if (!lastBatchReport) return;
  const rows = [["arquivo", "tipo", "status", "severidade", "categoria", "codigo", "localizacao", "mensagem", "esperado", "encontrado", "sugestao"]];
  for (const report of lastBatchReport.reports) {
    if (report.issues.length === 0) {
      rows.push([report.filename, report.document_type, report.status, "ok", "", "", "", "Sem inconsistências", "", "", ""]);
      continue;
    }
    for (const issue of report.issues) {
      rows.push([
        report.filename,
        report.document_type,
        report.status,
        issue.severity,
        issue.category,
        issue.code,
        issue.location,
        issue.message,
        issue.expected || "",
        issue.actual || "",
        issue.suggestion || "",
      ]);
    }
  }
  const csv = rows
    .map((cols) => cols.map((col) => `"${String(col).replace(/"/g, '""')}"`).join(";"))
    .join("\n");
  downloadBlob(csv, "relatorio-revisao-nf.csv", "text/csv;charset=utf-8");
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
