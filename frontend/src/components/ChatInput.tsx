import { useRef, type ChangeEvent, type KeyboardEvent } from 'react';
import { FileCode2, Paperclip, Send, X } from 'lucide-react';
import type { ChatAttachment } from '../types/api';

interface ChatInputProps {
  value: string;
  attachments: ChatAttachment[];
  uploading: boolean;
  disabled: boolean;
  onChange: (value: string) => void;
  onAttachFiles: (files: File[]) => void;
  onRemoveAttachment: (id: string) => void;
  onSend: () => void;
}

export function ChatInput({
  value,
  attachments,
  uploading,
  disabled,
  onChange,
  onAttachFiles,
  onRemoveAttachment,
  onSend,
}: ChatInputProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function autoResize(el: HTMLTextAreaElement) {
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!disabled && (value.trim() || attachments.length > 0)) {
        onSend();
        if (textareaRef.current) {
          textareaRef.current.style.height = 'auto';
        }
      }
    }
  }

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(e.target.files || []);
    if (selected.length > 0) {
      onAttachFiles(selected);
    }
    e.target.value = '';
  }

  const canSend = !disabled && !uploading && (value.trim().length > 0 || attachments.length > 0);

  return (
    <div className="chat-input-dock">
      <div className="chat-input-box">
        {attachments.length > 0 && (
          <div className="pending-attachments">
            {attachments.map((att) => (
              <span key={att.id} className="attachment-pill pending">
                <FileCode2 size={13} />
                <span>{att.filename}</span>
                <button
                  type="button"
                  className="pill-remove"
                  onClick={() => onRemoveAttachment(att.id)}
                  title="Remover anexo"
                >
                  <X size={12} />
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="chat-input-row">
          <button
            type="button"
            className="attach-btn"
            onClick={() => fileInputRef.current?.click()}
            disabled={disabled || uploading}
            title="Anexar arquivos (XML, ZIP, PDF, DOCX, XLSX, CSV, JSON, TXT, imagens)"
          >
            <Paperclip size={18} />
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept=".xml,.zip,.pdf,.txt,.md,.csv,.json,.log,.yaml,.yml,.html,.docx,.xlsx,.png,.jpg,.jpeg,.webp"
            multiple
            hidden
            onChange={handleFileChange}
          />

          <textarea
            ref={textareaRef}
            rows={1}
            value={value}
            disabled={disabled}
            placeholder={
              uploading
                ? 'Enviando arquivo...'
                : 'Pergunte algo, cole uma URL/CNPJ/Chave ou anexe arquivos para analisar ou ensinar...'
            }
            onChange={(e) => {
              onChange(e.target.value);
              autoResize(e.target);
            }}
            onKeyDown={handleKeyDown}
          />

          <button
            type="button"
            className="send-btn"
            onClick={() => {
              onSend();
              if (textareaRef.current) {
                textareaRef.current.style.height = 'auto';
              }
            }}
            disabled={!canSend}
            title="Enviar mensagem (Enter)"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
      <div className="chat-input-hint">
        Enter para enviar • Shift+Enter quebra linha • Arraste XML, PDF, DOCX, XLSX, JSON, CSV, TXT ou imagens
      </div>
    </div>
  );
}
