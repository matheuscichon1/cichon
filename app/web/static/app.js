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
