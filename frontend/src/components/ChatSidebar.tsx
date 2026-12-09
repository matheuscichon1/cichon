import { useEffect, useRef, useState } from 'react';
import {
  BarChart3,
  LogOut,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  ShieldCheck,
  Sun,
  Trash2,
} from 'lucide-react';
import type { ChatSession, User } from '../types/api';

interface ChatSidebarProps {
  user: User;
  sessions: ChatSession[];
  activeSessionId: string | null;
  activeView: 'chat' | 'resumo';
  collapsed: boolean;
  a1Configured: boolean;
  onToggleCollapse: () => void;
  onNewChat: () => void;
  onOpenResumo: () => void;
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export function ChatSidebar({
  user,
  sessions,
  activeSessionId,
  activeView,
  collapsed,
  a1Configured,
  onToggleCollapse,
  onNewChat,
  onOpenResumo,
  onSelectSession,
  onDeleteSession,
  onOpenSettings,
  onLogout,
}: ChatSidebarProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [darkMode, setDarkMode] = useState(() => {
    if (typeof window === 'undefined') return false;
    return localStorage.getItem('cavok_theme') === 'dark';
  });
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = darkMode ? 'dark' : 'light';
    localStorage.setItem('cavok_theme', darkMode ? 'dark' : 'light');
  }, [darkMode]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchRef.current?.focus();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const filteredSessions = searchQuery.trim()
    ? sessions.filter((s) => (s.title || '').toLowerCase().includes(searchQuery.trim().toLowerCase()))
    : sessions;

  return (
    <aside className={`chat-sidebar ${collapsed ? 'collapsed' : ''}`}>
      <div className="sidebar-top">
        {!collapsed && (
          <div className="sidebar-brand">
            <div className="brand-icon-sm">C</div>
            <div>
              <strong>Cavok</strong>
              <span>Agente Fiscal</span>
            </div>
          </div>
        )}
        <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
          {!collapsed && (
            <button
              type="button"
              className="icon-btn"
              onClick={() => setDarkMode((prev) => !prev)}
              title={darkMode ? 'Modo claro' : 'Modo escuro'}
            >
              {darkMode ? <Sun size={16} /> : <Moon size={16} />}
            </button>
          )}
          <button
            type="button"
            className="icon-btn"
            onClick={onToggleCollapse}
            title={collapsed ? 'Expandir barra lateral' : 'Recolher barra lateral'}
          >
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        </div>
      </div>

      <div className="sidebar-actions">
        <button
          type="button"
          className="new-chat-btn"
          onClick={onNewChat}
          title="Nova Conversa"
        >
          <Plus size={17} />
          {!collapsed && <span>Nova Conversa</span>}
        </button>
        <button
          type="button"
          className={`new-chat-btn ${activeView === 'resumo' ? 'active' : ''}`}
          style={{ marginTop: '0.4rem' }}
          onClick={onOpenResumo}
          title="Resumo"
        >
          <BarChart3 size={17} />
          {!collapsed && <span>Resumo</span>}
        </button>
      </div>

      {!collapsed && (
        <>
          <div className="sidebar-search-wrap">
            <input
              ref={searchRef}
              type="search"
              className="sidebar-search-input"
              placeholder="Buscar histórico (Ctrl+K)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          <div className="sidebar-history">
          <div className="sidebar-section-label">Histórico</div>
          {sessions.length === 0 ? (
            <p className="sidebar-empty">Nenhuma conversa anterior</p>
          ) : (
            <ul className="session-list">
              {filteredSessions.map((sess) => (
                <li
                  key={sess.id}
                  className={`session-item ${sess.id === activeSessionId ? 'active' : ''}`}
                >
                  <button
                    type="button"
                    className="session-select"
                    onClick={() => onSelectSession(sess.id)}
                    title={sess.title}
                  >
                    <MessageSquare size={15} />
                    <span>{sess.title}</span>
                  </button>
                  <button
                    type="button"
                    className="session-delete"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteSession(sess.id);
                    }}
                    title="Excluir conversa"
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        </>
      )}

      <div className="sidebar-bottom">
        <button
          type="button"
          className="settings-trigger-btn"
          onClick={onOpenSettings}
          title="Configurações (Certificado A1 e Empresa)"
        >
          <Settings size={17} />
          {!collapsed && (
            <>
              <span>Configurações</span>
              {a1Configured && (
                <span className="a1-mini-badge" title="Certificado A1 ativo">
                  <ShieldCheck size={13} /> A1
                </span>
              )}
            </>
          )}
        </button>

        <div className="sidebar-user-row">
          {!collapsed && (
            <div className="sidebar-user-meta">
              <strong>{user.name}</strong>
              <span>{user.email}</span>
            </div>
          )}
          <button
            type="button"
            className="icon-btn"
            onClick={onLogout}
            title="Sair"
          >
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </aside>
  );
}
