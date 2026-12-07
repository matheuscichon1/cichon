import {
  LogOut,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import type { ChatSession, User } from '../types/api';

interface ChatSidebarProps {
  user: User;
  sessions: ChatSession[];
  activeSessionId: string | null;
  collapsed: boolean;
  a1Configured: boolean;
  onToggleCollapse: () => void;
  onNewChat: () => void;
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export function ChatSidebar({
  user,
  sessions,
  activeSessionId,
  collapsed,
  a1Configured,
  onToggleCollapse,
  onNewChat,
  onSelectSession,
  onDeleteSession,
  onOpenSettings,
  onLogout,
}: ChatSidebarProps) {
  return (
    <aside className={`chat-sidebar ${collapsed ? 'collapsed' : ''}`}>
      <div className="sidebar-top">
        {!collapsed && (
          <div className="sidebar-brand">
            <div className="brand-icon-sm">K</div>
            <div>
              <strong>KMM Sys</strong>
              <span>Agente Fiscal</span>
            </div>
          </div>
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
      </div>

      {!collapsed && (
        <div className="sidebar-history">
          <div className="sidebar-section-label">Histórico</div>
          {sessions.length === 0 ? (
            <p className="sidebar-empty">Nenhuma conversa anterior</p>
          ) : (
            <ul className="session-list">
              {sessions.map((sess) => (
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
