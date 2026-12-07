import { useEffect, useState, type FormEvent } from 'react';
import { Building2, KeyRound, ShieldCheck, Trash2, Upload, X } from 'lucide-react';
import { api } from '../services/api';
import type { A1CertificateMeta, CompanyItem } from '../types/api';

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  onCertificateUpdated: (configured: boolean) => void;
}

export function SettingsModal({
  open,
  onClose,
  onCertificateUpdated,
}: SettingsModalProps) {
  const [cert, setCert] = useState<A1CertificateMeta>({ configured: false });
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  // A1 upload state
  const [pfxFile, setPfxFile] = useState<File | null>(null);
  const [pfxPassword, setPfxPassword] = useState('');
  const [pfxCnpj, setPfxCnpj] = useState('');

  // Company form state
  const [compCnpj, setCompCnpj] = useState('');
  const [compName, setCompName] = useState('');
  const [compUf, setCompUf] = useState('SP');
  const [compRegime, setCompRegime] = useState('Simples Nacional');
  const [compActivity, setCompActivity] = useState('');
  const [compRules, setCompRules] = useState('');

  async function loadOverview() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.settings.overview();
      setCert(data.certificate_a1);
      setCompanies(data.companies || []);
      onCertificateUpdated(Boolean(data.certificate_a1?.configured));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao carregar configurações.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      void loadOverview();
    }
  }, [open]);

  if (!open) return null;

  async function handleUploadCert(e: FormEvent) {
    e.preventDefault();
    if (!pfxFile || !pfxPassword) {
      setError('Selecione o arquivo .pfx/.p12 e informe a senha.');
      return;
    }
    setLoading(true);
    setError(null);
    setInfo(null);
    try {
      const meta = await api.settings.uploadCertificate(pfxFile, pfxPassword, pfxCnpj);
      setCert(meta);
      setPfxFile(null);
      setPfxPassword('');
      setPfxCnpj('');
      onCertificateUpdated(true);
      setInfo('Certificado Digital A1 salvo e cifrado com segurança no servidor.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao validar certificado A1.');
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteCert() {
    setLoading(true);
    setError(null);
    setInfo(null);
    try {
      await api.settings.deleteCertificate();
      setCert({ configured: false });
      onCertificateUpdated(false);
      setInfo('Certificado A1 removido.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao remover certificado.');
    } finally {
      setLoading(false);
    }
  }

  async function handleAddCompany(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setInfo(null);
    try {
      await api.settings.createCompany({
        cnpj: compCnpj,
        razao_social: compName,
        uf: compUf,
        regime_tributario: compRegime,
        atividade_principal: compActivity,
        regras_especificas: compRules,
      });
      setCompCnpj('');
      setCompName('');
      setCompActivity('');
      setCompRules('');
      setInfo('Empresa cadastrada com sucesso.');
      await loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao cadastrar empresa.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div>
            <h2>Configurações da Conta Fiscal</h2>
            <p>Gerencie o Certificado Digital A1 e os dados da empresa (isolados no servidor)</p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} title="Fechar">
            <X size={18} />
          </button>
        </div>

        <div className="modal-body">
          {error && <div className="alert alert-error">{error}</div>}
          {info && <div className="alert alert-info">{info}</div>}

          <section className="settings-section">
            <div className="settings-section-title">
              <KeyRound size={17} />
              <h3>Certificado Digital A1 (.pfx / .p12)</h3>
            </div>
            <p className="muted small">
              O arquivo e a senha são cifrados no servidor e nunca são expostos ao modelo de IA.
            </p>

            {cert.configured ? (
              <div className="cert-active-card">
                <div className="cert-active-info">
                  <div className="cert-active-head">
                    <ShieldCheck size={18} className="text-success" />
                    <strong>{cert.subject_cn || cert.filename}</strong>
                  </div>
                  <div className="muted small">
                    Arquivo: {cert.filename}
                    {cert.company_cnpj ? ` • CNPJ: ${cert.company_cnpj}` : ''}
                    {cert.valid_until ? ` • Validade: ${cert.valid_until}` : ''}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => void handleDeleteCert()}
                  disabled={loading}
                >
                  <Trash2 size={14} /> Remover
                </button>
              </div>
            ) : (
              <form onSubmit={handleUploadCert} className="settings-form">
                <div className="settings-grid">
                  <label className="field">
                    <span>Arquivo (.pfx ou .p12)</span>
                    <input
                      type="file"
                      accept=".pfx,.p12"
                      onChange={(e) => setPfxFile(e.target.files?.[0] || null)}
                    />
                  </label>
                  <label className="field">
                    <span>Senha do Certificado</span>
                    <input
                      type="password"
                      value={pfxPassword}
                      onChange={(e) => setPfxPassword(e.target.value)}
                      placeholder="Senha do A1"
                    />
                  </label>
                  <label className="field">
                    <span>CNPJ vinculado (opcional)</span>
                    <input
                      type="text"
                      value={pfxCnpj}
                      onChange={(e) => setPfxCnpj(e.target.value)}
                      placeholder="00.000.000/0001-00"
                    />
                  </label>
                </div>
                <button type="submit" className="btn btn-primary btn-sm" disabled={loading}>
                  <Upload size={14} /> Salvar Certificado A1
                </button>
              </form>
            )}
          </section>

          <section className="settings-section">
            <div className="settings-section-title">
              <Building2 size={17} />
              <h3>Dados da Empresa (Multi-CNPJ)</h3>
            </div>

            {companies.length > 0 && (
              <div className="rich-table-wrap mb-12">
                <table className="rich-table">
                  <thead>
                    <tr>
                      <th>CNPJ</th>
                      <th>Razão Social</th>
                      <th>UF</th>
                      <th>Regime</th>
                    </tr>
                  </thead>
                  <tbody>
                    {companies.map((c) => (
                      <tr key={c.id}>
                        <td><code>{c.cnpj}</code></td>
                        <td>{c.razao_social}</td>
                        <td>{c.uf}</td>
                        <td>{c.regime_tributario}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <form onSubmit={handleAddCompany} className="settings-form">
              <div className="settings-grid">
                <label className="field">
                  <span>CNPJ</span>
                  <input
                    type="text"
                    required
                    value={compCnpj}
                    onChange={(e) => setCompCnpj(e.target.value)}
                    placeholder="11.222.333/0001-81"
                  />
                </label>
                <label className="field">
                  <span>Razão Social</span>
                  <input
                    type="text"
                    required
                    value={compName}
                    onChange={(e) => setCompName(e.target.value)}
                    placeholder="Empresa Exemplo LTDA"
                  />
                </label>
                <label className="field">
                  <span>UF</span>
                  <input
                    type="text"
                    maxLength={2}
                    required
                    value={compUf}
                    onChange={(e) => setCompUf(e.target.value.toUpperCase())}
                    placeholder="SP"
                  />
                </label>
                <label className="field">
                  <span>Regime Tributário</span>
                  <select
                    value={compRegime}
                    onChange={(e) => setCompRegime(e.target.value)}
                  >
                    <option value="Simples Nacional">Simples Nacional</option>
                    <option value="Lucro Presumido">Lucro Presumido</option>
                    <option value="Lucro Real">Lucro Real</option>
                    <option value="MEI">MEI</option>
                  </select>
                </label>
                <label className="field">
                  <span>Atividade Principal</span>
                  <input
                    type="text"
                    value={compActivity}
                    onChange={(e) => setCompActivity(e.target.value)}
                    placeholder="Ex.: Comércio varejista de peças"
                  />
                </label>
                <label className="field settings-field-wide">
                  <span>Regras Específicas da Operação</span>
                  <textarea
                    value={compRules}
                    onChange={(e) => setCompRules(e.target.value)}
                    placeholder="Ex.: Aplicar ST em NCM 4011; benefício fiscal estadual na operação interestadual"
                    rows={3}
                  />
                </label>
              </div>
              <button type="submit" className="btn btn-secondary btn-sm" disabled={loading}>
                Adicionar Empresa
              </button>
            </form>
          </section>
        </div>
      </div>
    </div>
  );
}
