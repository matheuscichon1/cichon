import { Building2, Calculator, FileCheck2, FileSearch, Sparkles } from 'lucide-react';
import type { ReactNode } from 'react';
import type { RichBlock } from '../types/api';
import { RichBlocks } from './RichBlocks';

interface EmptyStateProps {
  userName: string;
  onSelectSuggestion: (prompt: string) => void;
  chatInputSlot?: ReactNode;
  alerts?: RichBlock[];
  onAlertAction?: (prompt: string) => void;
}

const SUGGESTIONS = [
  {
    icon: FileSearch,
    title: 'Listar notas emitidas nos últimos 7 dias',
    subtitle: 'Consulte XMLs analisados, valores e status por período',
  },
  {
    icon: FileCheck2,
    title: 'Consultar situação de uma NF-e na SEFAZ',
    subtitle: 'Valide a chave de 44 dígitos e decodifique os dados',
  },
  {
    icon: Building2,
    title: 'Consultar dados cadastrais de um CNPJ',
    subtitle: 'Validação de dígitos verificadores e consulta BrasilAPI',
  },
  {
    icon: Calculator,
    title: 'Resumo de impostos do mês',
    subtitle: 'Apuração consolidada de ICMS, IPI, PIS, COFINS e ISS',
  },
];

export function EmptyState({
  userName,
  onSelectSuggestion,
  chatInputSlot,
  alerts = [],
  onAlertAction,
}: EmptyStateProps) {
  const displayName = userName.trim() || 'usuário';

  return (
    <div className="empty-state-center">
      <div className="empty-hero">
        <div className="empty-badge">
          <Sparkles size={16} />
          <span>Assistente Fiscal Chat-First</span>
        </div>
        <h1>Olá, {displayName}</h1>
        <p>
          Converse naturalmente, pesquise na web ou anexe arquivos (XML, PDF, DOCX, XLSX,
          CSV, JSON, TXT e imagens) para analisar e ensinar novas regras ao agente.
        </p>
      </div>

      {alerts.length > 0 && (
        <div className="empty-alerts">
          <RichBlocks blocks={alerts} onQuickReply={onAlertAction} />
        </div>
      )}

      {chatInputSlot && <div className="empty-input-slot">{chatInputSlot}</div>}

      <div className="suggestion-grid">
        {SUGGESTIONS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.title}
              type="button"
              className="suggestion-card"
              onClick={() => onSelectSuggestion(item.title)}
            >
              <div className="suggestion-icon">
                <Icon size={18} />
              </div>
              <div className="suggestion-text">
                <strong>{item.title}</strong>
                <span>{item.subtitle}</span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
