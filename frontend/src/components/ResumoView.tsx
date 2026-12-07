import { ArrowLeft, Building2, Calculator, FileCheck2, FileSearch } from 'lucide-react';
import type { RichBlock } from '../types/api';
import { RichBlocks } from './RichBlocks';

interface ResumoViewProps {
  alerts: RichBlock[];
  onRunPrompt: (prompt: string) => void;
  onBackToChat: () => void;
}

const QUICK_ACTIONS = [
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

export function ResumoView({ alerts, onRunPrompt, onBackToChat }: ResumoViewProps) {
  return (
    <div className="empty-state-center">
      <div className="empty-hero" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'center', marginBottom: '0.75rem' }}>
          <button type="button" className="new-chat-btn" style={{ width: 'auto', padding: '0.45rem 0.9rem' }} onClick={onBackToChat}>
            <ArrowLeft size={16} />
            <span>Voltar ao Chat</span>
          </button>
        </div>
        <h1>Resumo</h1>
        <p>Indicadores, alertas fiscais e atalhos rápidos de conferência.</p>
      </div>

      {alerts.length > 0 && (
        <div className="empty-alerts">
          <RichBlocks blocks={alerts} onQuickReply={onRunPrompt} />
        </div>
      )}

      <div className="suggestion-grid">
        {QUICK_ACTIONS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.title}
              type="button"
              className="suggestion-card"
              onClick={() => onRunPrompt(item.title)}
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
