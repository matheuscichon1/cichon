import { useRef, useState, type DragEvent } from 'react';
import {
  AlertTriangle,
  Bot,
  Calculator,
  CheckCircle2,
  Download,
  FileCode2,
  Printer,
  Info,
  Play,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { BatchReviewReport, DocumentReview, Issue } from '../types/api';

const SAMPLES = [
  { id: 'nfe', label: 'NF-e (Exemplo)' },
  { id: 'nfce', label: 'NFC-e (Exemplo)' },
  { id: 'nfse', label: 'NFS-e (Exemplo)' },
  { id: 'todos', label: 'Testar Todos' },
];

export function ReviewerTab() {
  const [files, setFiles] = useState<File[]>([]);
  const [xsdFile, setXsdFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<BatchReviewReport | null>(null);
  const [splitSim, setSplitSim] = useState<{
    filename: string;
    base_value: number;
    projections: Array<{
      year: number;
      cbs_rate: number;
      ibs_rate: number;
      cbs_value: number;
      ibs_value: number;
      split_payment_retido: number;
      valor_liquido_recebido: number;
    }>;
  } | null>(null);
  const [splitLoading, setSplitLoading] = useState(false);
  const [aiExplanation, setAiExplanation] = useState<string | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  async function handleSimulateSplitPayment(file: File | undefined) {
    if (!file) return;
    setSplitLoading(true);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await fetch('/api/reforma/simulate-xml', { method: 'POST', body: form });
      if (res.ok) {
        setSplitSim(await res.json());
      }
    } finally {
      setSplitLoading(false);
    }
  }

  const xmlInputRef = useRef<HTMLInputElement>(null);
  const xsdInputRef = useRef<HTMLInputElement>(null);

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    const dropped = Array.from(e.dataTransfer.files).filter((f) =>
      f.name.toLowerCase().endsWith('.xml'),
    );
    if (dropped.length > 0) {
      setFiles(dropped);
    }
  }

  async function handleUpload() {
    if (files.length === 0) {
      setError('Selecione ao menos um arquivo XML.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.review.upload(files, xsdFile);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao revisar XMLs.');
    } finally {
      setLoading(false);
    }
  }

  async function handleSample(sampleId: string) {
    setLoading(true);
    setError(null);
    try {
      const res = await api.review.sample(sampleId);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao testar exemplo.');
    } finally {
      setLoading(false);
    }
  }

  function renderSeverityIcon(severity: Issue['severity']) {
    if (severity === 'ERROR') return <XCircle size={16} className="text-danger" />;
    if (severity === 'WARNING') return <AlertTriangle size={16} className="text-warning" />;
    return <Info size={16} className="text-info" />;
  }

  function renderStatusBadge(status: DocumentReview['status']) {
    if (status === 'APROVADA') return <span className="badge badge-success">APROVADA</span>;
    if (status === 'ALERTAS') return <span className="badge badge-warning">ALERTAS</span>;
    return <span className="badge badge-danger">REJEITADA</span>;
  }

  return (
    <div className="tab-content">
      <div className="section-header">
        <div>
          <h2>Revisor de XML</h2>
          <p>Validação estrutural, fiscal e matemática para NF-e, NFC-e e NFS-e</p>
        </div>
        <div className="sample-actions">
          {SAMPLES.map((s) => (
            <button
              key={s.id}
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void handleSample(s.id)}
              disabled={loading}
            >
              <Play size={14} /> {s.label}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="panel">
        <div
          className={`dropzone ${dragging ? 'dragging' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          onClick={() => xmlInputRef.current?.click()}
        >
          <UploadCloud size={36} />
          <p>
            <strong>Arraste seus arquivos XML ou ZIP aqui</strong> ou clique para selecionar
          </p>
          <span className="muted small">
            {files.length > 0
              ? `${files.length} arquivo(s) selecionado(s): ${files.map((f) => f.name).join(', ')}`
              : 'Suporta múltiplos XMLs (até 10 MB cada)'}
          </span>
          <input
            ref={xmlInputRef}
            type="file"
            accept=".xml"
            multiple
            hidden
            onChange={(e) => setFiles(Array.from(e.target.files || []))}
          />
        </div>

        <div className="upload-footer">
          <div className="xsd-picker">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => xsdInputRef.current?.click()}
            >
              <FileCode2 size={15} />
              {xsdFile ? `XSD: ${xsdFile.name}` : 'Anexar XSD (opcional)'}
            </button>
            {xsdFile && (
              <button
                type="button"
                className="link-btn small"
                onClick={() => setXsdFile(null)}
              >
                Remover
              </button>
            )}
            <input
              ref={xsdInputRef}
              type="file"
              accept=".xsd"
              hidden
              onChange={(e) => setXsdFile(e.target.files?.[0] || null)}
            />
          </div>

          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleUpload()}
            disabled={loading || files.length === 0}
          >
            {loading ? 'Analisando...' : 'Revisar XMLs'}
          </button>
        </div>
      </div>

      {report && (
        <div className="report-section">
          <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', marginBottom: '12px' }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={async () => {
                const res = await fetch('/api/review/export-csv', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify(report),
                });
                if (!res.ok) return;
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'relatorio_revisao_fiscal.csv';
                a.click();
                URL.revokeObjectURL(url);
              }}
            >
              <Download size={15} /> Exportar CSV
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={async () => {
                const res = await fetch('/api/review/export-print', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify(report),
                });
                if (!res.ok) return;
                const html = await res.text();
                const win = window.open('', '_blank');
                if (win) {
                  win.document.write(html);
                  win.document.close();
                  win.print();
                }
              }}
            >
              <Printer size={15} /> Espelho PDF
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={aiLoading}
              onClick={async () => {
                setAiLoading(true);
                try {
                  const res = await fetch('/api/ai/explain-review', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(report),
                  });
                  if (res.ok) {
                    const data = await res.json();
                    setAiExplanation(data.explanation || '');
                  }
                } finally {
                  setAiLoading(false);
                }
              }}
            >
              <Bot size={15} /> {aiLoading ? 'Analisando...' : 'Explicar Erros com IA'}
            </button>
          </div>
          {aiExplanation && (
            <div className="panel" style={{ marginBottom: '14px', whiteSpace: 'pre-wrap' }}>
              <strong>Plano de Ação (IA Fiscal):</strong>
              <p className="small" style={{ marginTop: '6px' }}>{aiExplanation}</p>
            </div>
          )}
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-icon neutral">
                <FileCode2 size={20} />
              </div>
              <div>
                <span className="kpi-label">Total no Lote</span>
                <strong className="kpi-value">{report.total_documents}</strong>
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-icon success">
                <CheckCircle2 size={20} />
              </div>
              <div>
                <span className="kpi-label">Aprovadas</span>
                <strong className="kpi-value">{report.approved_count}</strong>
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-icon warning">
                <AlertTriangle size={20} />
              </div>
              <div>
                <span className="kpi-label">Com Alertas</span>
                <strong className="kpi-value">{report.warning_count}</strong>
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-icon danger">
                <XCircle size={20} />
              </div>
              <div>
                <span className="kpi-label">Rejeitadas</span>
                <strong className="kpi-value">{report.rejected_count}</strong>
              </div>
            </div>
          </div>

          <div className="docs-list">
            {(report.documents || (report as unknown as { reports?: typeof report.documents }).reports || []).map((doc, idx) => (
              <div key={`${doc.filename}-${idx}`} className="panel doc-card">
                <div className="doc-header">
                  <div>
                    <div className="doc-title-row">
                      <span className="badge badge-info">{doc.doc_type || (doc as unknown as { document_type?: string }).document_type}</span>
                      <h4>{doc.filename}</h4>
                      {renderStatusBadge(doc.status)}
                    </div>
                    <div className="doc-meta muted small">
                      {(doc.emitter || (doc as unknown as { summary?: { emitter_name?: string } }).summary?.emitter_name) && (
                        <span>Emitente: {doc.emitter || (doc as unknown as { summary?: { emitter_name?: string } }).summary?.emitter_name}</span>
                      )}
                      {doc.recipient && <span>Destinatário: {doc.recipient}</span>}
                      {doc.total_value != null && (
                        <span>
                          Valor: R$ {doc.total_value.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="doc-counts">
                    <span className="text-danger">{doc.error_count} erros</span>
                    <span className="text-warning">{doc.warning_count} alertas</span>
                    <span className="text-info">{doc.info_count} infos</span>
                  </div>
                </div>

                {doc.issues.length === 0 ? (
                  <p className="muted small">Nenhuma inconsistência encontrada.</p>
                ) : (
                  <ul className="issues-list">
                    {doc.issues.map((issue, iIdx) => (
                      <li key={`${issue.code}-${iIdx}`} className={`issue-item severity-${issue.severity.toLowerCase()}`}>
                        <div className="issue-head">
                          {renderSeverityIcon(issue.severity)}
                          <strong>{issue.code}</strong>
                          <span className="badge badge-neutral">{issue.category}</span>
                          {(issue.location || issue.field) && (
                            <code className="issue-field">{issue.location || issue.field}</code>
                          )}
                        </div>
                        <p>{issue.message}</p>
                        {(issue.expected || issue.actual) && (
                          <p className="muted small">
                            {issue.expected && <span><strong>Esperado:</strong> {issue.expected} </span>}
                            {issue.actual && <span><strong>Encontrado:</strong> {issue.actual}</span>}
                          </p>
                        )}
                        {issue.suggestion && (
                          <p className="issue-suggestion">
                            <strong>Sugestão:</strong> {issue.suggestion}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="panel" style={{ marginTop: '16px' }}>
        <div className="doc-title-row">
          <Calculator size={20} />
          <h3>Revisor Split Payment &amp; Transição IBS/CBS (por XML)</h3>
        </div>
        <p className="muted small" style={{ marginTop: '6px' }}>
          Simule a retenção de IBS/CBS via Split Payment (2026–2033) diretamente sobre um XML.
        </p>
        <input
          type="file"
          accept=".xml"
          style={{ marginTop: '10px' }}
          onChange={(e) => handleSimulateSplitPayment(e.target.files?.[0])}
        />
        {splitLoading && <p className="muted small">Calculando projeção...</p>}
        {splitSim && (
          <div style={{ marginTop: '14px' }}>
            <p className="small">
              <strong>{splitSim.filename}</strong> • Valor base:{' '}
              <strong>R$ {splitSim.base_value.toFixed(2)}</strong>
            </p>
            <div className="table-wrap" style={{ marginTop: '8px' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ano</th>
                    <th>CBS</th>
                    <th>IBS</th>
                    <th>Split Payment Retido</th>
                    <th>Líquido Recebido</th>
                  </tr>
                </thead>
                <tbody>
                  {splitSim.projections.map((p) => (
                    <tr key={p.year}>
                      <td><strong>{p.year}</strong></td>
                      <td>R$ {p.cbs_value.toFixed(2)} ({p.cbs_rate}%)</td>
                      <td>R$ {p.ibs_value.toFixed(2)} ({p.ibs_rate}%)</td>
                      <td><strong>R$ {p.split_payment_retido.toFixed(2)}</strong></td>
                      <td>R$ {p.valor_liquido_recebido.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
