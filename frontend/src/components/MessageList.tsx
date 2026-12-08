import { useEffect, useRef } from 'react';
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  FileCode2,
  Loader2,
  User as UserIcon,
} from 'lucide-react';
import type { ChatMessage, RichBlock, ToolEvent } from '../types/api';
import { MarkdownText } from './MarkdownText';
import { RichBlocks } from './RichBlocks';

interface MessageListProps {
  messages: ChatMessage[];
  streaming: boolean;
  liveStatus: string | null;
  streamingText: string;
  streamingBlocks: RichBlock[];
  streamingToolEvents: ToolEvent[];
  onQuickReply: (text: string) => void;
}

export function MessageList({
  messages,
  streaming,
  liveStatus,
  streamingText,
  streamingBlocks,
  streamingToolEvents,
  onQuickReply,
}: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, streaming, liveStatus, streamingText, streamingBlocks]);

  const lastAssistantIdx = [...messages]
    .reverse()
    .findIndex((m) => m.role === 'assistant');
  const latestAssistantPos =
    lastAssistantIdx === -1 ? -1 : messages.length - 1 - lastAssistantIdx;

  return (
    <div className="message-list">
      {messages.map((msg, idx) => {
        const isUser = msg.role === 'user';
        const showFollowups =
          !isUser &&
          !streaming &&
          idx === latestAssistantPos &&
          msg.followups &&
          msg.followups.length > 0;

        return (
          <div
            key={msg.id || idx}
            className={`message-row ${isUser ? 'role-user' : 'role-assistant'}`}
          >
            <div className="message-avatar">
              {isUser ? <UserIcon size={16} /> : <Bot size={16} />}
            </div>

            <div className="message-body">
              {msg.attachments && msg.attachments.length > 0 && (
                <div className="msg-attachments">
                  {msg.attachments.map((att, aIdx) => (
                    <span key={att.id || aIdx} className="attachment-pill">
                      <FileCode2 size={13} />
                      <span>{att.filename || 'anexo'}</span>
                    </span>
                  ))}
                </div>
              )}

              {isUser ? (
                <div className="user-bubble">{msg.content}</div>
              ) : (
                <>
                  <div className="assistant-content">
                    <MarkdownText content={msg.content} />
                  </div>
                  {((msg.rich_blocks && msg.rich_blocks.length > 0) ||
                    (msg.tool_events && msg.tool_events.length > 0)) && (
                    <details className="technical-details-box">
                      <summary className="technical-details-summary">
                        <span>Detalhes técnicos</span>
                        <span className="technical-details-count">
                          {(msg.rich_blocks?.length || 0) + (msg.tool_events?.length || 0)}
                        </span>
                      </summary>
                      <div className="technical-details-content">
                        {msg.tool_events && msg.tool_events.length > 0 && (
                          <div className="tool-trace-row">
                            {msg.tool_events.map((ev, eIdx) => (
                              <span
                                key={`${ev.tool}-${eIdx}`}
                                className={`tool-trace-chip ${ev.ok ? 'ok' : 'warn'}`}
                              >
                                <CheckCircle2 size={12} />
                                <span>{ev.status_label}</span>
                              </span>
                            ))}
                          </div>
                        )}
                        <RichBlocks blocks={msg.rich_blocks} onQuickReply={onQuickReply} />
                      </div>
                    </details>
                  )}
                </>
              )}

              {showFollowups && (
                <div className="followup-row">
                  {msg.followups.slice(0, 3).map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="followup-btn"
                      onClick={() => onQuickReply(prompt)}
                    >
                      <span>{prompt}</span>
                      <ArrowRight size={13} />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        );
      })}

      {streaming && (
        <div className="message-row role-assistant">
          <div className="message-avatar">
            <Bot size={16} />
          </div>
          <div className="message-body">
            {liveStatus && (
              <div className="live-status-pill">
                <Loader2 size={14} className="spin" />
                <span>{liveStatus}</span>
              </div>
            )}

            {streamingText && (
              <div className="assistant-content">
                <MarkdownText content={streamingText} />
              </div>
            )}
            {(streamingBlocks.length > 0 || streamingToolEvents.length > 0) && (
              <details className="technical-details-box">
                <summary className="technical-details-summary">
                  <span>Detalhes técnicos</span>
                  <span className="technical-details-count">
                    {streamingBlocks.length + streamingToolEvents.length}
                  </span>
                </summary>
                <div className="technical-details-content">
                  {streamingToolEvents.length > 0 && (
                    <div className="tool-trace-row">
                      {streamingToolEvents.map((ev, eIdx) => (
                        <span
                          key={`${ev.tool}-${eIdx}`}
                          className={`tool-trace-chip ${ev.ok ? 'ok' : 'warn'}`}
                        >
                          <CheckCircle2 size={12} />
                          <span>{ev.status_label}</span>
                        </span>
                      ))}
                    </div>
                  )}
                  {streamingBlocks.length > 0 && (
                    <RichBlocks blocks={streamingBlocks} onQuickReply={onQuickReply} />
                  )}
                </div>
              </details>
            )}
          </div>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}
