import { useEffect, useState } from 'react';
import { Calculator, ShieldCheck, Users } from 'lucide-react';

interface AdminUser {
  id: number;
  name: string;
  email: string;
  created_at: number;
}

interface AdminSummary {
  users_count: number;
  companies_count: number;
  api_keys_count: number;
  webhooks_count: number;
  scraper_interval_seconds: number;
}

interface SplitProjection {
  year: number;
  cbs_rate: number;
  ibs_rate: number;
  desc: string;
  cbs_value: number;
  ibs_value: number;
  total_value: number;
  split_payment_retido: number;
  valor_liquido_recebido: number;
}

export function AdminTab() {
  const [summary, setSummary] = useState<AdminSummary | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [adminError, setAdminError] = useState<string | null>(null);
  const [simResult, setSimResult] = useState<{
    filename: string;
    base_value: number;
    projections: SplitProjection[];
  } | null>(null);
  const [simLoading, setSimLoading] = useState(false);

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

  async function handleSimulateXml(file: File | undefined) {
    if (!file) return;
    setSimLoading(true);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await fetch('/api/reforma/simulate-xml', { method: 'POST', body: form });
      if (res.ok) {
        setSimResult(await res.json());
      }
    } finally {
      setSimLoading(false);
    }
  }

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
            <div className="doc-title-row" style={{ marginTop: '12px' }}>
              <Users size={18} />
              <h4>Usuários Cadastrados ({users.length})</h4>
            </div>
            <div className="table-wrap" style={{ marginTop: '8px' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Nome</th>
                    <th>E-mail</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td>{u.id}</td>
                      <td>{u.name}</td>
                      <td>{u.email}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      <div className="panel" style={{ marginTop: '16px' }}>
        <div className="doc-title-row">
          <Calculator size={20} />
          <h3>Simulador Split Payment &amp; Transição IBS/CBS (por XML)</h3>
        </div>
        <p className="muted small" style={{ marginTop: '6px' }}>
          Envie um XML de NF-e, NFC-e ou NFS-e para simular a retenção via Split Payment (2026–2033).
        </p>
        <input
          type="file"
          accept=".xml"
          style={{ marginTop: '10px' }}
          onChange={(e) => handleSimulateXml(e.target.files?.[0])}
        />
        {simLoading && <p className="muted small">Calculando projeção...</p>}
        {simResult && (
          <div style={{ marginTop: '14px' }}>
            <p className="small">
              <strong>{simResult.filename}</strong> • Valor base da nota:{' '}
              <strong>R$ {simResult.base_value.toFixed(2)}</strong>
            </p>
            <div className="table-wrap" style={{ marginTop: '8px' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ano</th>
                    <th>CBS</th>
                    <th>IBS</th>
                    <th>Split Payment Retido</th>
                    <th>Líquido Recebido</th>
                  </tr>
                </thead>
                <tbody>
                  {simResult.projections.map((p) => (
                    <tr key={p.year}>
                      <td><strong>{p.year}</strong></td>
                      <td>R$ {p.cbs_value.toFixed(2)} ({p.cbs_rate}%)</td>
                      <td>R$ {p.ibs_value.toFixed(2)} ({p.ibs_rate}%)</td>
                      <td><strong>R$ {p.split_payment_retido.toFixed(2)}</strong></td>
                      <td>R$ {p.valor_liquido_recebido.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
