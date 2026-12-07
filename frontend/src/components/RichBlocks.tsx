import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react';
import type { RichBlock } from '../types/api';

function StatusBadge({ value }: { value: string }) {
  const lower = value.toLowerCase();
  let cls = 'badge-neutral';
  if (lower.includes('autoriz') || lower.includes('aprov') || lower.includes('ativ')) {
    cls = 'badge-success';
  } else if (lower.includes('cancel') || lower.includes('rejeit') || lower.includes('reprov') || lower.includes('inválid')) {
    cls = 'badge-danger';
  } else if (lower.includes('pendent') || lower.includes('aten') || lower.includes('alert')) {
    cls = 'badge-warning';
  } else if (lower.includes('info') || lower.includes('válid') || lower.includes('oficial')) {
    cls = 'badge-info';
  }
  return <span className={`status-pill ${cls}`}>{value}</span>;
}

function toneClass(tone?: string): string {
  switch (tone) {
    case 'success':
      return 'tone-success';
    case 'warning':
      return 'tone-warning';
    case 'danger':
      return 'tone-danger';
    case 'accent':
      return 'tone-accent';
    case 'info':
      return 'tone-info';
    default:
      return 'tone-neutral';
  }
}

export function RichBlocks({ blocks }: { blocks: RichBlock[] }) {
  if (!blocks || blocks.length === 0) return null;

  return (
    <div className="rich-blocks-stack">
      {blocks.map((block, idx) => {
        if (block.type === 'kpi_grid') {
          const cards = (block.data.cards as Array<{ label: string; value: string; tone?: string }>) || [];
          return (
            <div key={idx} className="rich-card">
              {block.title && <div className="rich-card-title">{block.title}</div>}
              <div className="rich-kpi-grid">
                {cards.map((c, cIdx) => (
                  <div key={cIdx} className={`rich-kpi-item ${toneClass(c.tone)}`}>
                    <span className="rich-kpi-label">{c.label}</span>
                    <strong className="rich-kpi-value">{c.value}</strong>
                  </div>
                ))}
              </div>
            </div>
          );
        }

        if (block.type === 'table') {
          const columns = (block.data.columns as Array<{ key: string; label: string; badge?: boolean }>) || [];
          const rows = (block.data.rows as Array<Record<string, unknown>>) || [];
          return (
            <div key={idx} className="rich-card">
              {block.title && <div className="rich-card-title">{block.title}</div>}
              <div className="rich-table-wrap">
                <table className="rich-table">
                  <thead>
                    <tr>
                      {columns.map((col) => (
                        <th key={col.key}>{col.label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row, rIdx) => (
                      <tr key={rIdx}>
                        {columns.map((col) => {
                          const rawVal = row[col.key];
                          const textVal = rawVal === null || rawVal === undefined || rawVal === '' ? '-' : String(rawVal);
                          const isUrl = /^https?:\/\//i.test(textVal);
                          return (
                            <td key={col.key}>
                              {col.badge ? (
                                <StatusBadge value={textVal} />
                              ) : isUrl ? (
                                <a
                                  href={textVal}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="table-link"
                                >
                                  Abrir fonte
                                </a>
                              ) : (
                                textVal
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        }

        if (block.type === 'badges') {
          const items = (block.data.items as Array<{ label: string; tone?: string }>) || [];
          return (
            <div key={idx} className="rich-card">
              {block.title && <div className="rich-card-title">{block.title}</div>}
              <div className="rich-badges-row">
                {items.map((item, bIdx) => (
                  <span key={bIdx} className={`status-pill badge-${item.tone || 'neutral'}`}>
                    {item.label}
                  </span>
                ))}
              </div>
            </div>
          );
        }

        if (block.type === 'issue_list') {
          const items =
            (block.data.items as Array<{
              filename?: string;
              code: string;
              severity: string;
              message: string;
              location?: string;
              suggestion?: string;
            }>) || [];
          return (
            <div key={idx} className="rich-card">
              {block.title && <div className="rich-card-title">{block.title}</div>}
              <div className="rich-issues">
                {items.map((iss, iIdx) => (
                  <div key={iIdx} className={`rich-issue-row sev-${iss.severity}`}>
                    <div className="rich-issue-icon">
                      {iss.severity === 'critico' ? (
                        <XCircle size={15} />
                      ) : iss.severity === 'alerta' ? (
                        <AlertTriangle size={15} />
                      ) : (
                        <Info size={15} />
                      )}
                    </div>
                    <div className="rich-issue-body">
                      <div className="rich-issue-head">
                        <code>{iss.code}</code>
                        {iss.filename && <span className="muted small">{iss.filename}</span>}
                        {iss.location && <span className="muted small">({iss.location})</span>}
                      </div>
                      <p>{iss.message}</p>
                      {iss.suggestion && (
                        <p className="rich-issue-fix">Como corrigir: {iss.suggestion}</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        }

        if (block.type === 'alert') {
          const level = String(block.data.level || 'info');
          const message = String(block.data.message || '');
          return (
            <div key={idx} className={`rich-alert alert-${level}`}>
              {level === 'error' ? (
                <XCircle size={17} />
              ) : level === 'warning' ? (
                <AlertTriangle size={17} />
              ) : level === 'success' ? (
                <CheckCircle2 size={17} />
              ) : (
                <Info size={17} />
              )}
              <div>
                {block.title && <strong>{block.title}</strong>}
                <p>{message}</p>
              </div>
            </div>
          );
        }

        return null;
      })}
    </div>
  );
}
