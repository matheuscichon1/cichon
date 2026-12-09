import type { ReactNode } from 'react';

interface EmptyStateProps {
  chatInputSlot?: ReactNode;
  onSelectPrompt?: (prompt: string) => void;
}

const QUICK_SHORTCUTS = [
  {
    title: 'Cruzar Reforma Tributária (4D)',
    subtitle: 'ERP × Regras × SEFAZ × MOC (IBS/CBS)',
    prompt: 'Faça o cruzamento 4D para IBS e CBS na Reforma Tributária (cClassTrib e portal SVRS/CFF).',
  },
  {
    title: 'Diagnosticar Código de Status',
    subtitle: 'Rejeições SEFAZ e ação no ERP',
    prompt: 'Quais são as causas e ações no ERP para rejeição de NF-e por divergência de alíquota?',
  },
  {
    title: 'Auditar XML de NF-e / NFS-e',
    subtitle: 'Validação estrutural e tributária',
    prompt: 'Quero auditar um XML de NF-e. Quais tags críticas devo verificar primeiro?',
  },
  {
    title: 'Consultar Dicionário do ERP',
    subtitle: 'Campos, tabelas e mapeamento XML',
    prompt: 'Consulte no dicionário de dados do ERP os campos ligados a vBC e CST.',
  },
];

export function EmptyState({ chatInputSlot, onSelectPrompt }: EmptyStateProps) {
  return (
    <div className="empty-state-center" style={{ justifyContent: 'center', minHeight: '65vh' }}>
      <div className="empty-hero" style={{ marginBottom: '1.5rem' }}>
        <h1>Como posso ajudar?</h1>
      </div>

      {chatInputSlot && <div className="empty-input-slot">{chatInputSlot}</div>}

      {onSelectPrompt && (
        <div className="empty-shortcuts-grid">
          {QUICK_SHORTCUTS.map((item) => (
            <button
              key={item.title}
              type="button"
              className="empty-shortcut-card"
              onClick={() => onSelectPrompt(item.prompt)}
            >
              <strong>{item.title}</strong>
              <span>{item.subtitle}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
