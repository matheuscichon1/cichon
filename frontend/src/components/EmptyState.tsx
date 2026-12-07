import type { ReactNode } from 'react';

interface EmptyStateProps {
  chatInputSlot?: ReactNode;
}

export function EmptyState({ chatInputSlot }: EmptyStateProps) {
  return (
    <div className="empty-state-center" style={{ justifyContent: 'center', minHeight: '65vh' }}>
      <div className="empty-hero" style={{ marginBottom: '1.5rem' }}>
        <h1>Como posso ajudar?</h1>
      </div>

      {chatInputSlot && <div className="empty-input-slot">{chatInputSlot}</div>}
    </div>
  );
}
