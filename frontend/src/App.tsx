import { useEffect, useState, type DragEvent } from 'react';
import { Menu, UploadCloud } from 'lucide-react';
import { AuthView } from './components/AuthView';
import { ChatInput } from './components/ChatInput';
import { ChatSidebar } from './components/ChatSidebar';
import { EmptyState } from './components/EmptyState';
import { MessageList } from './components/MessageList';
import { ResumoView } from './components/ResumoView';
import { SettingsModal } from './components/SettingsModal';
import { api } from './services/api';
import type {
  ChatAttachment,
  ChatMessage,
  ChatSession,
  RichBlock,
  ToolEvent,
  User,
} from './types/api';

const ALLOWED_EXTENSIONS = [
  '.xml', '.zip', '.pdf', '.txt', '.md', '.csv', '.json',
  '.log', '.yaml', '.yml', '.html', '.docx', '.xlsx',
  '.png', '.jpg', '.jpeg', '.webp',
];

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<'chat' | 'resumo'>('chat');
  const [activeTitle, setActiveTitle] = useState<string>('Nova conversa');
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [a1Configured, setA1Configured] = useState(false);

  const [inputValue, setInputValue] = useState('');
  const [pendingAttachments, setPendingAttachments] = useState<ChatAttachment[]>([]);
  const [uploadingFiles, setUploadingFiles] = useState(false);
  const [draggingOver, setDraggingOver] = useState(false);

  const [streaming, setStreaming] = useState(false);
  const [liveStatus, setLiveStatus] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState('');
  const [streamingBlocks, setStreamingBlocks] = useState<RichBlock[]>([]);
  const [streamingToolEvents, setStreamingToolEvents] = useState<ToolEvent[]>([]);
  const [chatError, setChatError] = useState<string | null>(null);
  const [fiscalAlerts, setFiscalAlerts] = useState<RichBlock[]>([]);

  useEffect(() => {
    api.auth
      .me()
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  async function refreshSessions() {
    try {
      const res = await api.chat.listSessions();
      setSessions(res.items || []);
    } catch {
      // ignore session refresh failure
    }
  }

  useEffect(() => {
    if (!user) return;
    void refreshSessions();
    api.fiscal
      .alerts()
      .then((result) => setFiscalAlerts(result.items || []))
      .catch(() => setFiscalAlerts([]));
    api.settings
      .overview()
      .then((ov) => setA1Configured(Boolean(ov.certificate_a1?.configured)))
      .catch(() => {});
  }, [user]);

  async function handleSelectSession(sessionId: string) {
    setActiveView('chat');
    setChatError(null);
    setMobileMenuOpen(false);
    try {
      const detail = await api.chat.getSession(sessionId);
      setActiveSessionId(detail.id);
      setActiveTitle(detail.title);
      setMessages(detail.messages || []);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Erro ao carregar conversa.');
    }
  }

  function handleNewChat() {
    setActiveView('chat');
    setActiveSessionId(null);
    setActiveTitle('Nova conversa');
    setMessages([]);
    setPendingAttachments([]);
    setChatError(null);
    setMobileMenuOpen(false);
  }

  async function handleDeleteSession(sessionId: string) {
    try {
      await api.chat.deleteSession(sessionId);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (activeSessionId === sessionId) {
        handleNewChat();
      }
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Erro ao excluir conversa.');
    }
  }

  async function handleAttachFiles(files: File[]) {
    const valid = files.filter((f) => {
      const n = f.name.toLowerCase();
      return ALLOWED_EXTENSIONS.some((ext) => n.endsWith(ext));
    });
    if (valid.length === 0) {
      setChatError(
        'Formato não suportado. Use XML, ZIP, PDF, DOCX, XLSX, CSV, JSON, TXT, MD, PNG, JPG ou WEBP.',
      );
      return;
    }
    setUploadingFiles(true);
    setChatError(null);
    try {
      const res = await api.chat.uploadAttachments(valid, activeSessionId);
      setPendingAttachments((prev) => [...prev, ...(res.items || [])]);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Falha ao enviar anexo.');
    } finally {
      setUploadingFiles(false);
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDraggingOver(false);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0) {
      void handleAttachFiles(files);
    }
  }

  async function sendPrompt(overrideText?: string) {
    const rawText = (overrideText ?? inputValue).trim();
    const attachmentsToSend = overrideText ? [] : pendingAttachments;
    if ((!rawText && attachmentsToSend.length === 0) || streaming) return;

    setChatError(null);
    const displayText = rawText || `Analisar ${attachmentsToSend.map((a) => a.filename).join(', ')}`;

    const optimisticUserMsg: ChatMessage = {
      id: Date.now(),
      role: 'user',
      content: displayText,
      tool_events: [],
      rich_blocks: [],
      followups: [],
      attachments: attachmentsToSend,
      created_at: Date.now() / 1000,
    };

    setMessages((prev) => [...prev, optimisticUserMsg]);
    if (!overrideText) {
      setInputValue('');
      setPendingAttachments([]);
    }

    setStreaming(true);
    setLiveStatus('Interpretando solicitação...');
    setStreamingText('');
    setStreamingBlocks([]);
    setStreamingToolEvents([]);

    let currentSessionId = activeSessionId;

    try {
      await api.chat.streamMessage(
        {
          message: rawText,
          session_id: currentSessionId,
          attachment_ids: attachmentsToSend.map((a) => a.id),
        },
        {
          onSession: (s) => {
            currentSessionId = s.session_id;
            setActiveSessionId(s.session_id);
            setActiveTitle(s.session_title);
          },
          onStatus: (st) => {
            setLiveStatus(st.label);
          },
          onToolResult: (tr) => {
            setStreamingToolEvents((prev) => [
              ...prev,
              {
                tool: tr.tool,
                status_label: tr.status_label,
                ok: tr.ok,
                summary: tr.summary,
              },
            ]);
            if (tr.rich_blocks && tr.rich_blocks.length > 0) {
              setStreamingBlocks((prev) => [...prev, ...(tr.rich_blocks || [])]);
            }
          },
          onDelta: (chunk) => {
            setLiveStatus(null);
            setStreamingText((prev) => prev + chunk);
          },
          onDone: (done) => {
            const assistantMsg: ChatMessage = {
              id: done.message_id,
              role: 'assistant',
              content: done.reply,
              tool_events: done.tool_events || [],
              rich_blocks: done.rich_blocks || [],
              followups: done.followups || [],
              attachments: [],
              created_at: Date.now() / 1000,
            };
            setMessages((prev) => [...prev, assistantMsg]);
            setActiveSessionId(done.session_id);
            setActiveTitle(done.session_title);
            void refreshSessions();
          },
        },
      );
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Erro ao processar mensagem.');
    } finally {
      setStreaming(false);
      setLiveStatus(null);
      setStreamingText('');
      setStreamingBlocks([]);
      setStreamingToolEvents([]);
    }
  }

  async function handleLogout() {
    try {
      await api.auth.logout();
    } finally {
      setUser(null);
      setSessions([]);
      setMessages([]);
      setActiveSessionId(null);
    }
  }

  if (checkingAuth) {
    return (
      <div className="loading-screen">
        <p>Carregando Assistente Fiscal...</p>
      </div>
    );
  }

  if (!user) {
    return <AuthView onSuccess={(u) => setUser(u)} />;
  }

  return (
    <div
      className={`chat-shell ${mobileMenuOpen ? 'mobile-nav-open' : ''}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDraggingOver(true);
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDraggingOver(false);
      }}
      onDrop={handleDrop}
    >
      {draggingOver && (
        <div
          className="drop-overlay"
          onDragLeave={() => setDraggingOver(false)}
          onDrop={handleDrop}
        >
          <div className="drop-overlay-card">
            <UploadCloud size={40} />
            <strong>Solte seus arquivos aqui (XML, PDF, DOCX, XLSX, JSON, CSV, TXT, imagens)</strong>
            <span>O Agente analisará notas fiscais ou assimilará o conteúdo para aprender</span>
          </div>
        </div>
      )}

      {mobileMenuOpen && (
        <div className="mobile-backdrop" onClick={() => setMobileMenuOpen(false)} />
      )}

      <ChatSidebar
        user={user}
        sessions={sessions}
        activeSessionId={activeSessionId}
        activeView={activeView}
        collapsed={sidebarCollapsed}
        a1Configured={a1Configured}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        onNewChat={handleNewChat}
        onOpenResumo={() => {
          setActiveView('resumo');
          setMobileMenuOpen(false);
        }}
        onSelectSession={(id) => void handleSelectSession(id)}
        onDeleteSession={(id) => void handleDeleteSession(id)}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={() => void handleLogout()}
      />

      <main className="chat-main">
        <header className="chat-topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={() => setMobileMenuOpen((v) => !v)}
              title="Menu"
            >
              <Menu size={18} />
            </button>
            <span className="topbar-title">{activeView === 'resumo' ? 'Resumo' : activeTitle}</span>
          </div>
          <span className="topbar-badge">Cavok</span>
        </header>

        <div className={`chat-scroll-area ${activeView === 'chat' && messages.length === 0 && !streaming ? 'is-empty' : ''}`}>
          {chatError && <div className="alert alert-error chat-error-banner">{chatError}</div>}

          {activeView === 'resumo' ? (
            <ResumoView
              alerts={fiscalAlerts}
              onBackToChat={() => setActiveView('chat')}
              onRunPrompt={(prompt) => {
                setActiveView('chat');
                void sendPrompt(prompt);
              }}
            />
          ) : messages.length === 0 && !streaming ? (
            <EmptyState
              onSelectPrompt={(prompt) => setInputValue(prompt)}
              chatInputSlot={
                <ChatInput
                  value={inputValue}
                  attachments={pendingAttachments}
                  uploading={uploadingFiles}
                  disabled={streaming}
                  onChange={setInputValue}
                  onAttachFiles={(files) => void handleAttachFiles(files)}
                  onRemoveAttachment={(id) =>
                    setPendingAttachments((prev) => prev.filter((a) => a.id !== id))
                  }
                  onSend={() => void sendPrompt()}
                />
              }
            />
          ) : (
            <MessageList
              messages={messages}
              streaming={streaming}
              liveStatus={liveStatus}
              streamingText={streamingText}
              streamingBlocks={streamingBlocks}
              streamingToolEvents={streamingToolEvents}
              onQuickReply={(text) => void sendPrompt(text)}
            />
          )}
        </div>

        {activeView === 'chat' && (messages.length > 0 || streaming) && (
          <ChatInput
            value={inputValue}
            attachments={pendingAttachments}
            uploading={uploadingFiles}
            disabled={streaming}
            onChange={setInputValue}
            onAttachFiles={(files) => void handleAttachFiles(files)}
            onRemoveAttachment={(id) =>
              setPendingAttachments((prev) => prev.filter((a) => a.id !== id))
            }
            onSend={() => void sendPrompt()}
          />
        )}
      </main>

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onCertificateUpdated={(configured) => setA1Configured(configured)}
      />
    </div>
  );
}

export default App;
