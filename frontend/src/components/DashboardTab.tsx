import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileText,
  RefreshCw,
  Search,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { DashboardSummary, TechnicalNote } from '../types/api';

export function DashboardTab() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [notes, setNotes] = useState<TechnicalNote[]>([]);
  const [category, setCategory] = useState('ALL');
  const [query, setQuery] = useState('');
  const [days, setDays] = useState(0);
  const [docType, setDocType] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [scraping, setScraping] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadData(cat = category, q = query, d = days, dt = docType) {
    setLoading(true);
    setError(null);
    try {
      const [sumRes, notesRes] = await Promise.all([
        fetch(`/api/dashboard/summary?days=${d}&doc_type=${encodeURIComponent(dt)}`).then((r) => r.json()),
        api.dashboard.technicalNotes(cat, q),
      ]);
      setSummary(sumRes);
      setNotes(notesRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao carregar dashboard.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadData();
  }, []);

  async function handleRunScraper() {
    setScraping(true);
    try {
      await api.dashboard.runSefazScraper();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao atualizar notas técnicas.');
    } finally {
      setScraping(false);
    }
  }

  return (
    <div className="tab-content">
      <div className="section-header">
        <div>
          <h2>Dashboard Fiscal</h2>
          <p>Visão geral das revisões e comunicados da SEFAZ / Comitê IBS-CBS • Raspador automático: 2h em 2h</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <select
            value={days}
            onChange={(e) => {
              const next = Number(e.target.value);
              setDays(next);
              void loadData(category, query, next, docType);
            }}
            aria-label="Período"
          >
            <option value={0}>Todo o período</option>
            <option value={1}>Últimas 24h</option>
            <option value={7}>Últimos 7 dias</option>
            <option value={30}>Últimos 30 dias</option>
          </select>
          <select
            value={docType}
            onChange={(e) => {
              const next = e.target.value;
              setDocType(next);
              void loadData(category, query, days, next);
            }}
            aria-label="Tipo de documento"
          >
            <option value="ALL">Todos os tipos</option>
            <option value="nfe">NF-e</option>
            <option value="nfce">NFC-e</option>
            <option value="nfse">NFS-e</option>
          </select>
          <button
            type="button"
            className="btn btn-secondary"
          onClick={handleRunScraper}
          disabled={scraping}
        >
          <RefreshCw size={16} className={scraping ? 'spin' : ''} />
          {scraping ? 'Atualizando SEFAZ...' : 'Atualizar Notas Técnicas'}
        </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-icon neutral">
            <FileText size={20} />
          </div>
          <div>
            <span className="kpi-label">Notas Analisadas</span>
            <strong className="kpi-value">{summary?.total_documents ?? 0}</strong>
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-icon success">
            <CheckCircle2 size={20} />
          </div>
          <div>
            <span className="kpi-label">Aprovadas</span>
            <strong className="kpi-value">{summary?.approved_count ?? 0}</strong>
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-icon warning">
            <AlertTriangle size={20} />
          </div>
          <div>
            <span className="kpi-label">Com Alertas</span>
            <strong className="kpi-value">{summary?.warning_count ?? 0}</strong>
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-icon danger">
            <XCircle size={20} />
          </div>
          <div>
            <span className="kpi-label">Rejeitadas</span>
            <strong className="kpi-value">{summary?.rejected_count ?? 0}</strong>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h3>Notas Técnicas SEFAZ &amp; Reforma Tributária</h3>
          <div className="filter-row">
            <div className="input-wrap">
              <Search size={15} />
              <input
                type="text"
                placeholder="Buscar nota técnica..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void loadData(category, query);
                }}
              />
            </div>
            <select
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                void loadData(e.target.value, query);
              }}
            >
              <option value="ALL">Todas as categorias</option>
              <option value="SEFAZ">SEFAZ</option>
              <option value="REFORMA">Reforma Tributária</option>
              <option value="IBS_CBS">IBS / CBS</option>
            </select>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void loadData(category, query)}
            >
              Filtrar
            </button>
          </div>
        </div>

        {loading ? (
          <p className="muted">Carregando...</p>
        ) : notes.length === 0 ? (
          <p className="muted">Nenhuma nota técnica encontrada para os filtros atuais.</p>
        ) : (
          <div className="notes-list">
            {notes.map((note, idx) => (
              <article key={note.id ?? idx} className="note-item">
                <div className="note-top">
                  <span className="badge badge-info">{note.category}</span>
                  {note.published_at && (
                    <span className="muted small">{note.published_at}</span>
                  )}
                </div>
                <h4>
                  {note.url ? (
                    <a
                      href={note.id ? `/api/technical-notes/${note.id}/pdf` : note.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="note-link"
                    >
                      {note.title} <ExternalLink size={14} />
                    </a>
                  ) : (
                    note.title
                  )}
                </h4>
                <p>{note.summary}</p>
                {note.url && (
                  <a
                    href={note.id ? `/api/technical-notes/${note.id}/pdf` : note.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="note-link"
                  >
                    Abrir PDF da NT <ExternalLink size={13} />
                  </a>
                )}
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
