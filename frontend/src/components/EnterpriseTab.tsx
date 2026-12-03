import { useEffect, useState } from 'react';
import { Building2, KeyRound, Webhook } from 'lucide-react';

interface Company {
  id: number;
  cnpj: string;
  razao_social: string;
  uf: string;
  regime_tributario: string;
}

interface ApiKeyItem {
  id: number;
  name: string;
  key_prefix: string;
}

interface WebhookItem {
  id: number;
  url: string;
  event: string;
}

export function EnterpriseTab() {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [webhooks, setWebhooks] = useState<WebhookItem[]>([]);
  const [cnpj, setCnpj] = useState('');
  const [razao, setRazao] = useState('');
  const [uf, setUf] = useState('SP');
  const [keyName, setKeyName] = useState('ERP Principal');
  const [newRawKey, setNewRawKey] = useState<string | null>(null);
  const [whUrl, setWhUrl] = useState('');

  async function loadAll() {
    const [cRes, kRes, wRes] = await Promise.all([
      fetch('/api/enterprise/companies'),
      fetch('/api/enterprise/api-keys'),
      fetch('/api/enterprise/webhooks'),
    ]);
    if (cRes.ok) setCompanies((await cRes.json()).items || []);
    if (kRes.ok) setKeys((await kRes.json()).items || []);
    if (wRes.ok) setWebhooks((await wRes.json()).items || []);
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function addCompany() {
    const res = await fetch('/api/enterprise/companies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cnpj, razao_social: razao, uf }),
    });
    if (res.ok) {
      setCnpj('');
      setRazao('');
      await loadAll();
    }
  }

  async function addKey() {
    const res = await fetch('/api/enterprise/api-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: keyName }),
    });
    if (res.ok) {
      const data = await res.json();
      setNewRawKey(data.api_key);
      await loadAll();
    }
  }

  async function addWebhook() {
    const res = await fetch(`/api/enterprise/webhooks?url=${encodeURIComponent(whUrl)}`, { method: 'POST' });
    if (res.ok) {
      setWhUrl('');
      await loadAll();
    }
  }

  return (
    <div className="tab-content">
      <div className="panel">
        <div className="doc-title-row">
          <Building2 size={20} />
          <h3>Empresas (Multi-CNPJ)</h3>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '10px' }}>
          <input value={cnpj} onChange={(e) => setCnpj(e.target.value)} placeholder="CNPJ (14 dígitos)" />
          <input value={razao} onChange={(e) => setRazao(e.target.value)} placeholder="Razão Social" />
          <input value={uf} onChange={(e) => setUf(e.target.value)} placeholder="UF" style={{ width: '64px' }} />
          <button type="button" className="btn btn-primary" onClick={() => void addCompany()}>
            Cadastrar
          </button>
        </div>
        <div className="table-wrap" style={{ marginTop: '10px' }}>
          <table className="data-table">
            <thead>
              <tr><th>CNPJ</th><th>Razão Social</th><th>UF</th><th>Regime</th></tr>
            </thead>
            <tbody>
              {companies.map((c) => (
                <tr key={c.id}><td>{c.cnpj}</td><td>{c.razao_social}</td><td>{c.uf}</td><td>{c.regime_tributario}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="panel" style={{ marginTop: '16px' }}>
        <div className="doc-title-row">
          <KeyRound size={20} />
          <h3>API Keys para ERPs (X-API-Key)</h3>
        </div>
        <div style={{ display: 'flex', gap: '8px', marginTop: '10px' }}>
          <input value={keyName} onChange={(e) => setKeyName(e.target.value)} placeholder="Nome da integração" />
          <button type="button" className="btn btn-primary" onClick={() => void addKey()}>
            Gerar Chave
          </button>
        </div>
        {newRawKey && (
          <p className="small" style={{ marginTop: '8px' }}>
            Nova chave gerada (copie agora): <code>{newRawKey}</code>
          </p>
        )}
        <ul className="small" style={{ marginTop: '8px' }}>
          {keys.map((k) => (
            <li key={k.id}><strong>{k.name}</strong> — <code>{k.key_prefix}</code></li>
          ))}
        </ul>
      </div>

      <div className="panel" style={{ marginTop: '16px' }}>
        <div className="doc-title-row">
          <Webhook size={20} />
          <h3>Webhooks</h3>
        </div>
        <div style={{ display: 'flex', gap: '8px', marginTop: '10px' }}>
          <input value={whUrl} onChange={(e) => setWhUrl(e.target.value)} placeholder="https://seu-erp.com/webhook" style={{ flex: 1 }} />
          <button type="button" className="btn btn-primary" onClick={() => void addWebhook()}>
            Salvar Webhook
          </button>
        </div>
        <ul className="small" style={{ marginTop: '8px' }}>
          {webhooks.map((w) => (
            <li key={w.id}><strong>{w.event}</strong> — {w.url}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
