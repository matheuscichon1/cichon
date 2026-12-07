import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Info,
  XCircle,
} from 'lucide-react';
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

function ActionConfirm({
  block,
  onQuickReply,
}: {
  block: RichBlock;
  onQuickReply?: (text: string) => void;
}) {
  const [dismissed, setDismissed] = useState(false);
  if (dismissed) return null;
  const severity = block.data.severity === 'danger' ? 'danger' : 'warning';
  const title = String(block.data.title || block.title || 'Confirmação necessária');
  const description = String(block.data.description || '');
  const confirmLabel = String(block.data.confirm_label || 'Confirmar');
  const confirmQuery = String(block.data.confirm_query || '');
  const cancelLabel = String(block.data.cancel_label || 'Cancelar');
  return (
    <div className={`rich-card action-confirm-card severity-${severity}`}>
      <div className="action-confirm-head">
        {severity === 'danger' ? <XCircle size={18} /> : <AlertTriangle size={18} />}
        <strong>{title}</strong>
      </div>
      {description && <p>{description}</p>}
      <div className="action-confirm-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDismissed(true)}>
          {cancelLabel}
        </button>
        <button
          type="button"
          className={`btn btn-sm ${severity === 'danger' ? 'btn-danger' : 'btn-primary'}`}
          disabled={!confirmQuery}
          onClick={() => {
            setDismissed(true);
            onQuickReply?.(confirmQuery);
          }}
        >
          {confirmLabel}
        </button>
      </div>
    </div>
  );
}

function InlineChart({ block }: { block: RichBlock }) {
  const chartType = block.data.chart_type === 'line' ? 'line' : 'bar';
  const title = String(block.data.title || block.title || 'Gráfico');
  const labels = (block.data.labels as string[]) || [];
  const datasets = (
    block.data.datasets as Array<{ label: string; values: number[]; variant?: string }>
  ) || [];
  const width = 640;
  const height = 220;
  const left = 44;
  const right = 16;
  const top = 16;
  const bottom = 42;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const allValues = datasets.flatMap((dataset) => dataset.values);
  const maxValue = Math.max(1, ...allValues);
  const colors: Record<string, string> = {
    primary: '#2563eb',
    success: '#16a34a',
    warning: '#d97706',
    danger: '#dc2626',
    neutral: '#64748b',
  };

  return (
    <div className="rich-card inline-chart-card">
      <div className="rich-card-title">{title}</div>
      <svg
        className="inline-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={title}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => {
          const y = top + plotHeight - plotHeight * fraction;
          return (
            <g key={fraction}>
              <line x1={left} x2={width - right} y1={y} y2={y} stroke="var(--border)" />
              <text x={left - 8} y={y + 3} textAnchor="end" className="chart-axis-label">
                {Math.round(maxValue * fraction)}
              </text>
            </g>
          );
        })}
        {labels.map((label, index) => {
          const groupWidth = labels.length > 0 ? plotWidth / labels.length : plotWidth;
          const x = left + groupWidth * index + groupWidth / 2;
          return (
            <text
              key={`${label}-${index}`}
              x={x}
              y={height - 12}
              textAnchor="middle"
              className="chart-axis-label"
            >
              {label.length > 10 ? `${label.slice(0, 10)}…` : label}
            </text>
          );
        })}
        {datasets.map((dataset, datasetIndex) => {
          const color = colors[dataset.variant || 'primary'] || colors.primary;
          const groupWidth = labels.length > 0 ? plotWidth / labels.length : plotWidth;
          const barWidth = Math.max(8, Math.min(28, groupWidth / (datasets.length + 1)));
          return (
            <g key={`${dataset.label}-${datasetIndex}`}>
              {dataset.values.map((value, index) => {
                const groupX = left + groupWidth * index + groupWidth / 2;
                const barX =
                  chartType === 'bar'
                    ? groupX - (datasets.length * barWidth) / 2 + datasetIndex * barWidth
                    : groupX;
                const barHeight = (value / maxValue) * plotHeight;
                const y = top + plotHeight - barHeight;
                if (chartType === 'bar') {
                  return (
                    <rect
                      key={index}
                      x={barX}
                      y={y}
                      width={barWidth - 2}
                      height={barHeight}
                      rx={3}
                      fill={color}
                      opacity={0.88}
                    />
                  );
                }
                const nextValue = dataset.values[index + 1];
                if (nextValue === undefined) return null;
                const nextX = left + groupWidth * (index + 1) + groupWidth / 2;
                const nextY = top + plotHeight - (nextValue / maxValue) * plotHeight;
                return (
                  <line
                    key={index}
                    x1={groupX}
                    y1={y}
                    x2={nextX}
                    y2={nextY}
                    stroke={color}
                    strokeWidth={3}
                  />
                );
              })}
            </g>
          );
        })}
      </svg>
      {datasets.length > 0 && (
        <div className="chart-legend">
          {datasets.map((dataset, index) => (
            <span key={index}>
              <i style={{ background: colors[dataset.variant || 'primary'] || colors.primary }} />
              {dataset.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function LegalCitationCard({ block }: { block: RichBlock }) {
  const data = Object.keys(block.data || {}).length > 0 ? block.data : { ...block };
  const value = (...keys: string[]) => {
    for (const key of keys) {
      const item = data[key];
      if (item !== null && item !== undefined && String(item).trim()) return String(item);
    }
    return '';
  };
  const norm = value('norma', 'titulo');
  const article = value('artigo', 'dispositivo', 'identificador');
  const validity = value('vigencia', 'periodo_vigencia');
  const rawValidityBadge = data.vigencia_badge;
  const validityBadge =
    rawValidityBadge && typeof rawValidityBadge === 'object'
      ? rawValidityBadge as Record<string, unknown>
      : null;
  const badgeLabel =
    typeof validityBadge?.label === 'string' && validityBadge.label.trim()
      ? validityBadge.label
      : value('status', 'status_vigencia') || validity;
  const badgeVariant =
    typeof validityBadge?.variant === 'string'
      ? validityBadge.variant.replace(/[^a-z0-9_-]/gi, '')
      : 'info';
  const abrangencia = value('abrangencia');
  const source = value('url_oficial', 'url', 'fonte_url');
  const summary = value('resumo_pratico', 'resumo', 'summary', 'ementa');
  const literalText = value('texto_literal', 'texto', 'literal_text', 'texto_vigente');

  return (
    <article className="rich-card legal-citation-card">
      <div className="rich-card-title">{block.title || 'Citação legal'}</div>
      <div className="legal-citation-heading">
        {norm && <strong>{norm}</strong>}
        {article && <span>{article}</span>}
      </div>
      {(badgeLabel || abrangencia || validity) && (
        <div className="legal-citation-meta">
          {badgeLabel && (
            <span className={`status-pill badge-${badgeVariant || 'neutral'}`}>{badgeLabel}</span>
          )}
          {abrangencia && <span><strong>Abrangência:</strong> {abrangencia}</span>}
          {!validityBadge && validity && <span><strong>Vigência:</strong> {validity}</span>}
        </div>
      )}
      {summary && <p className="legal-citation-summary">{summary}</p>}
      {literalText && (
        <details className="legal-citation-literal">
          <summary>Ver redação oficial completa</summary>
          <blockquote>{literalText}</blockquote>
        </details>
      )}
      {source && /^https?:\/\//i.test(source) && (
        <a href={source} target="_blank" rel="noopener noreferrer" className="table-link">
          Consultar fonte oficial
        </a>
      )}
    </article>
  );
}

export function RichBlocks({
  blocks,
  onQuickReply,
}: {
  blocks: RichBlock[];
  onQuickReply?: (text: string) => void;
}) {
  if (!blocks || blocks.length === 0) return null;

  return (
    <div className="rich-blocks-stack">
      {blocks.map((block, idx) => {
        const blockData: Record<string, unknown> =
          Object.keys(block.data || {}).length > 0 ? block.data : { ...block };
        if (block.type === 'kpi_grid' || block.type === 'kpi_row') {
          const cards = (blockData.cards as Array<{ label: string; value: string; tone?: string }>) || [];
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
          const columns = (blockData.columns as Array<{ key: string; label: string; badge?: boolean; format?: string }>) || [];
          const rows = (
            blockData.rows as Array<
              Record<string, unknown> & {
                row_actions?: Array<{
                  label: string;
                  icon?: 'download' | 'file-text' | 'check-circle';
                  action_type: 'download_url' | 'send_query';
                  payload: string;
                }>;
              }
            >
          ) || [];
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
                      {rows.some((row) => (row.row_actions || []).length > 0) && <th>Ações</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row, rIdx) => (
                      <tr key={rIdx}>
                        {columns.map((col) => {
                          const rawVal = row[col.key];
                          const badgeValue =
                            rawVal && typeof rawVal === 'object'
                              ? (rawVal as { label?: string; variant?: string })
                              : null;
                          const textVal =
                            rawVal === null || rawVal === undefined || rawVal === ''
                              ? '-'
                              : badgeValue
                                ? String(badgeValue.label || '-')
                                : String(rawVal);
                          const isUrl = /^https?:\/\//i.test(textVal);
                          return (
                            <td key={col.key} className={col.format === 'monospace' ? 'font-mono' : ''}>
                              {col.badge || col.format === 'badge' ? (
                                badgeValue ? (
                                  <span className={`status-pill badge-${badgeValue.variant || 'neutral'}`}>
                                    {textVal}
                                  </span>
                                ) : (
                                <StatusBadge value={textVal} />
                                )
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
                        {rows.some((row) => (row.row_actions || []).length > 0) && (
                          <td className="rich-table-actions">
                            {(row.row_actions || []).map((action, aIdx) => {
                              const Icon =
                                action.icon === 'download'
                                  ? Download
                                  : action.icon === 'file-text'
                                    ? FileText
                                    : CheckCircle2;
                              if (action.action_type === 'download_url') {
                                return (
                                  <a
                                    key={aIdx}
                                    href={action.payload}
                                    className="table-action-btn"
                                    download
                                    title={action.label}
                                  >
                                    <Icon size={14} />
                                    <span>{action.label}</span>
                                  </a>
                                );
                              }
                              return (
                                <button
                                  key={aIdx}
                                  type="button"
                                  className="table-action-btn"
                                  onClick={() => onQuickReply?.(action.payload)}
                                  title={action.label}
                                >
                                  <Icon size={14} />
                                  <span>{action.label}</span>
                                </button>
                              );
                            })}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        }

        if (block.type === 'badges') {
          const items = (blockData.items as Array<{ label: string; tone?: string }>) || [];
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
            (blockData.items as Array<{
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

        if (block.type === 'alert_banner') {
          const severity = String(blockData.severity || 'info');
          const title = String(blockData.title || block.title || 'Alerta fiscal');
          const description = String(blockData.description || '');
          const actionQuery = String(blockData.action_query || '');
          const Icon =
            severity === 'critical' || severity === 'danger'
              ? XCircle
              : severity === 'warning'
                ? AlertTriangle
                : Info;
          return (
            <div key={idx} className={`rich-alert-banner severity-${severity}`}>
              <Icon size={18} />
              <div className="rich-alert-banner-body">
                <strong>{title}</strong>
                {description && <p>{description}</p>}
              </div>
              {actionQuery && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => onQuickReply?.(actionQuery)}
                >
                  Ver detalhes
                </button>
              )}
            </div>
          );
        }

        if (block.type === 'chart') {
          return <InlineChart key={idx} block={block} />;
        }

        if (block.type === 'action_confirm') {
          return <ActionConfirm key={idx} block={block} onQuickReply={onQuickReply} />;
        }

        if (block.type === 'detail_card') {
          const cause = String(blockData.causa_raiz || '');
          const origin = String(blockData.norma_origem || '');
          const message = String(blockData.mensagem_sefaz || '');
          const correction = String(blockData.como_corrigir || '');
          const tags = Array.isArray(blockData.tags_xml)
            ? blockData.tags_xml.map(String).join(', ')
            : String(blockData.tags_xml || '');
          const actionQuery = String(blockData.action_query || '');
          return (
            <article key={idx} className="rich-card sefaz-detail-card">
              <div className="rich-card-title">{block.title || 'Detalhe da rejeição'}</div>
              {cause && <p><strong>Causa raiz:</strong> {cause}</p>}
              {origin && <p><strong>Norma de origem:</strong> {origin}</p>}
              {message && <p><strong>Mensagem SEFAZ:</strong> {message}</p>}
              {tags && <p><strong>Tags XML:</strong> <code>{tags}</code></p>}
              {correction && <p><strong>Como corrigir:</strong> {correction}</p>}
              {actionQuery && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onQuickReply?.(actionQuery)}
                >
                  Enviar XML para correção
                </button>
              )}
            </article>
          );
        }

        if (block.type === 'legal_citation') {
          return <LegalCitationCard key={idx} block={{ ...block, data: blockData }} />;
        }

        if (block.type === 'file_download') {
          const downloadUrl = String(block.data.download_url || '');
          const fileSize = String(block.data.file_size || '');
          const xlsxUrl = String(block.data.xlsx_url || '');
          return (
            <div key={idx} className="rich-card rich-download-card">
              {block.title && <div className="rich-card-title">{block.title}</div>}
              <div className="rich-download-actions">
                {downloadUrl && (
                  <a className="btn btn-primary btn-sm" href={downloadUrl} download>
                    <Download size={14} /> Baixar ZIP{fileSize ? ` (${fileSize})` : ''}
                  </a>
                )}
                {xlsxUrl && (
                  <a className="btn btn-secondary btn-sm" href={xlsxUrl} download>
                    <FileText size={14} /> Baixar Excel
                  </a>
                )}
              </div>
            </div>
          );
        }

        return null;
      })}
    </div>
  );
}
