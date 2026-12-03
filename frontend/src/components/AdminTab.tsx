import { useEffect, useState } from 'react';
import { ShieldCheck, Users } from 'lucide-react';

interface AdminUser {
  id: number;
  name: string;
  email: string;
  company?: string;
  created_at: number;
}

interface AdminSummary {
  users_count: number;
  companies_count: number;
  api_keys_count: number;
  webhooks_count: number;
  scraper_interval_seconds: number;
}

export function AdminTab() {
  const [summary, setSummary] = useState<AdminSummary | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [adminError, setAdminError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetch('/api/enterprise/admin/summary'),
      fetch('/api/enterprise/admin/users'),
    ]).then(async ([sumRes, usrRes]) => {
      if (!sumRes.ok || !usrRes.ok) {
        setAdminError('Acesso restrito ao administrador principal.');
        return;
      }
      setSummary(await sumRes.json());
      const usrData = await usrRes.json();
      setUsers(usrData.items || []);
    });
  }, []);

  return (
    <div className="tab-content">
      <div className="panel">
        <div className="doc-title-row">
          <ShieldCheck size={20} />
          <h3>Painel Admin</h3>
        </div>
        {adminError ? (
          <p className="muted small">{adminError}</p>
        ) : (
          <>
            {summary && (
              <div className="kpi-row" style={{ marginTop: '12px', marginBottom: '16px' }}>
                <div className="kpi-card">
                  <span>Usuários</span>
                  <strong>{summary.users_count}</strong>
                </div>
                <div className="kpi-card">
                  <span>Empresas (CNPJ)</span>
                  <strong>{summary.companies_count}</strong>
                </div>
                <div className="kpi-card">
                  <span>API Keys</span>
                  <strong>{summary.api_keys_count}</strong>
                </div>
                <div className="kpi-card">
                  <span>Webhooks</span>
                  <strong>{summary.webhooks_count}</strong>
                </div>
              </div>
            )}
            <details style={{ marginTop: '12px' }}>
              <summary style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 600 }}>
                <Users size={18} />
                <span>Usuários Cadastrados ({users.length})</span>
              </summary>
              <div className="table-wrap" style={{ marginTop: '10px' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Nome</th>
                      <th>E-mail</th>
                      <th>Empresa</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id}>
                        <td>{u.id}</td>
                        <td>{u.name}</td>
                        <td>{u.email}</td>
                        <td>{u.company || '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}
      </div>
    </div>
  );
}
