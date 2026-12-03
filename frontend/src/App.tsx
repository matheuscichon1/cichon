import { useEffect, useState } from 'react';
import {
  Bot,
  Building2,
  GitCompare,
  LayoutDashboard,
  LogOut,
  ShieldCheck,
  Table2,
  UploadCloud,
} from 'lucide-react';
import { AdminTab } from './components/AdminTab';
import { AiTab } from './components/AiTab';
import { AuthView } from './components/AuthView';
import { ComparatorTab } from './components/ComparatorTab';
import { DashboardTab } from './components/DashboardTab';
import { EnterpriseTab } from './components/EnterpriseTab';
import { ReviewerTab } from './components/ReviewerTab';
import { TablesTab } from './components/TablesTab';
import { api } from './services/api';
import type { User } from './types/api';

type ActiveTab = 'dashboard' | 'reviewer' | 'comparator' | 'ai' | 'tables' | 'enterprise' | 'admin';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [activeTab, setActiveTab] = useState<ActiveTab>('reviewer');

  useEffect(() => {
    api.auth
      .me()
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  async function handleLogout() {
    try {
      await api.auth.logout();
    } finally {
      setUser(null);
    }
  }

  if (checkingAuth) {
    return (
      <div className="loading-screen">
        <p>Carregando Revisor Fiscal...</p>
      </div>
    );
  }

  if (!user) {
    return <AuthView onSuccess={(u) => setUser(u)} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-icon" aria-label="KMM Sys">
            K
          </div>
          <div>
            <strong>KMM Sys</strong>
            <span>Revisor Fiscal • NF-e/NFS-e</span>
          </div>
        </div>

        <nav className="sidebar-nav">
          <button
            type="button"
            className={activeTab === 'dashboard' ? 'active' : ''}
            onClick={() => setActiveTab('dashboard')}
          >
            <LayoutDashboard size={18} />
            <span>Dashboard</span>
          </button>
          <button
            type="button"
            className={activeTab === 'reviewer' ? 'active' : ''}
            onClick={() => setActiveTab('reviewer')}
          >
            <UploadCloud size={18} />
            <span>Revisor XML</span>
          </button>
          <button
            type="button"
            className={activeTab === 'ai' ? 'active' : ''}
            onClick={() => setActiveTab('ai')}
          >
            <Bot size={18} />
            <span>IA Fiscal</span>
          </button>
          <button
            type="button"
            className={activeTab === 'tables' ? 'active' : ''}
            onClick={() => setActiveTab('tables')}
          >
            <Table2 size={18} />
            <span>Tabelas Fiscais</span>
          </button>
          <button
            type="button"
            className={activeTab === 'comparator' ? 'active' : ''}
            onClick={() => setActiveTab('comparator')}
          >
            <GitCompare size={18} />
            <span>Comparador XML/JSON</span>
          </button>
          <button
            type="button"
            className={activeTab === 'enterprise' ? 'active' : ''}
            onClick={() => setActiveTab('enterprise')}
          >
            <Building2 size={18} />
            <span>Empresas &amp; API</span>
          </button>
          <button
            type="button"
            className={activeTab === 'admin' ? 'active' : ''}
            onClick={() => setActiveTab('admin')}
          >
            <ShieldCheck size={18} />
            <span>Admin</span>
          </button>
        </nav>

        <div className="sidebar-footer">
          <div className="user-info">
            <strong>{user.name}</strong>
            <span>{user.email}</span>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setActiveTab('admin')}
            title="Painel Admin"
          >
            <ShieldCheck size={15} />
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void handleLogout()}
            title="Ir para Login / Sair"
          >
            <LogOut size={15} />
          </button>
        </div>
      </aside>

      <main className="main-content">
        {activeTab === 'dashboard' && <DashboardTab />}
        {activeTab === 'reviewer' && <ReviewerTab />}
        {activeTab === 'ai' && <AiTab />}
        {activeTab === 'tables' && <TablesTab />}
        {activeTab === 'comparator' && <ComparatorTab />}
        {activeTab === 'enterprise' && <EnterpriseTab />}
        {activeTab === 'admin' && <AdminTab />}
      </main>
    </div>
  );
}

export default App;
