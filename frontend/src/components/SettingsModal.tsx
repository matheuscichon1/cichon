import { useEffect, useState, type FormEvent } from 'react';
import { BookOpen, Building2, KeyRound, ShieldCheck, Trash2, Upload, X } from 'lucide-react';
import { api } from '../services/api';
import type { A1CertificateMeta, BaseLegalItem, CompanyItem } from '../types/api';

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
  const [legalItems, setLegalItems] = useState<BaseLegalItem[]>([]);
  const [legalLoading, setLegalLoading] = useState(false);
  const [legalError, setLegalError] = useState<string | null>(null);
  const [imapCompanyId, setImapCompanyId] = useState('');
  const [imapHost, setImapHost] = useState('');
  const [imapPort, setImapPort] = useState('');
  const [imapUsername, setImapUsername] = useState('');
  const [imapPassword, setImapPassword] = useState('');
  const [imapFolder, setImapFolder] = useState('');
  const [imapActive, setImapActive] = useState(false);
  const [imapPasswordConfigured, setImapPasswordConfigured] = useState(false);
  const [imapLoading, setImapLoading] = useState(false);
  const [imapSaving, setImapSaving] = useState(false);
  const [imapTesting, setImapTesting] = useState(false);
  const [imapError, setImapError] = useState<string | null>(null);
  const [imapInfo, setImapInfo] = useState<string | null>(null);

  // A1 upload state
  const [pfxFile, setPfxFile] = useState<File | null>(null);
  const [pfxPassword, setPfxPassword] = useState('');
  const [pfxCnpj, setPfxCnpj] = useState('');

  // Company form state
  const [compCnpj, setCompCnpj] = useState('');
  const [compName, setCompName] = useState('');
  const [compUf, setCompUf] = useState('SP');
  const [compRegime, setCompRegime] = useState('Simples Nacional');
  const [compAccessProfile, setCompAccessProfile] = useState('ADMIN');
  const [compActivity, setCompActivity] = useState('');
  const [compRules, setCompRules] = useState('');

  const [legislation, setLegislation] = useState({
    tipo: 'LEI_COMPLEMENTAR',
    numero: '',
    ano: '',
    titulo: '',
    esfera: '',
    uf: '',
    data_publicacao: '',
    inicio_vigencia: '',
    url_oficial: '',
  });
  const [legislationFile, setLegislationFile] = useState<File | null>(null);

  async function loadOverview() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.settings.overview();
      setCert(data.certificate_a1);
      setCompanies(data.companies || []);
      setImapCompanyId((current) =>
        data.companies?.some((company) => String(company.id) === current)
          ? current
          : data.companies?.[0]
            ? String(data.companies[0].id)
            : '',
      );
      onCertificateUpdated(Boolean(data.certificate_a1?.configured));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao carregar configurações.');
    } finally {
      setLoading(false);
    }
  }

  async function loadLegalBase() {
    setLegalLoading(true);
    setLegalError(null);
    try {
      const data = await api.settings.listLegislation();
      setLegalItems(data.items || data.normas || []);
    } catch (err) {
      setLegalError(err instanceof Error ? err.message : 'Erro ao carregar a Base Legal.');
    } finally {
      setLegalLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      void loadOverview();
      void loadLegalBase();
    }
  }, [open]);

  useEffect(() => {
    if (!open || !imapCompanyId) return;
    let cancelled = false;
    setImapLoading(true);
    setImapError(null);
    setImapInfo(null);
    setImapHost('');
    setImapPort('');
    setImapUsername('');
    setImapPassword('');
    setImapFolder('');
    setImapActive(false);
    setImapPasswordConfigured(false);
    void api.settings
      .getCompanyImap(Number(imapCompanyId))
      .then((data) => {
        if (cancelled) return;
        setImapHost(data.host || '');
        setImapPort(String(data.porta || ''));
        setImapUsername(data.usuario || '');
        setImapFolder(data.pasta || '');
        setImapActive(Boolean(data.ativo));
        setImapPasswordConfigured(Boolean(data.senha_configurada));
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setImapError(err instanceof Error ? err.message : 'Erro ao carregar configuração IMAP.');
        }
      })
      .finally(() => {
        if (!cancelled) setImapLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, imapCompanyId]);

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
        access_profile: compAccessProfile,
        atividade_principal: compActivity,
        regras_especificas: compRules,
      });
      setCompCnpj('');
      setCompName('');
      setCompAccessProfile('ADMIN');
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

  async function handleIngestLegislation(e: FormEvent) {
    e.preventDefault();
    if (!legislation.url_oficial.trim() && !legislationFile) {
      setError('Informe a URL oficial ou selecione um PDF da legislação.');
      return;
    }
    setLoading(true);
    setError(null);
    setInfo(null);
    try {
      const result = await api.settings.ingestLegislation({
        ...legislation,
        url_oficial: legislation.url_oficial.trim(),
        file: legislationFile,
      });
      setLegislation((current) => ({
        ...current,
        numero: '',
        titulo: '',
        uf: '',
        data_publicacao: '',
        inicio_vigencia: '',
        url_oficial: '',
      }));
      setLegislationFile(null);
      setInfo(
        result.dispositivos_indexados === undefined
          ? 'Legislação enviada e indexada na Base Legal.'
          : `Legislação processada: ${result.dispositivos_indexados} dispositivo(s) indexado(s).`,
      );
      await loadLegalBase();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao ingerir legislação.');
    } finally {
      setLoading(false);
    }
  }

  function imapPayload() {
    return {
      host: imapHost.trim(),
      port: imapPort,
      username: imapUsername.trim(),
      password: imapPassword,
      monitored_folder: imapFolder.trim(),
    };
  }

  async function handleSaveImap(e: FormEvent) {
    e.preventDefault();
    if (!imapCompanyId) return;
    setImapSaving(true);
    setImapError(null);
    setImapInfo(null);
    try {
      await api.settings.saveCompanyImap(Number(imapCompanyId), {
        ...imapPayload(),
        password: imapPassword || undefined,
        active: imapActive,
      });
      setImapPassword('');
      setImapPasswordConfigured((configured) => configured || Boolean(imapPassword));
      setImapInfo('Configuração IMAP salva para esta empresa.');
    } catch (err) {
      setImapError(err instanceof Error ? err.message : 'Erro ao salvar configuração IMAP.');
    } finally {
      setImapSaving(false);
    }
  }

  async function handleTestImap() {
    if (!imapCompanyId) return;
    if (!imapHost.trim() || !imapPort || !imapUsername.trim() || !imapPassword) {
      setImapError('Informe host, porta, usuário e senha para testar a conexão.');
      setImapInfo(null);
      return;
    }
    setImapTesting(true);
    setImapError(null);
    setImapInfo(null);
    try {
      const result = await api.settings.testImapConnection(imapPayload());
      if (result.ok === false) {
        throw new Error(result.message || 'Falha ao conectar à caixa IMAP.');
      }
      setImapInfo(result.message || 'Conexão IMAP testada com sucesso.');
    } catch (err) {
      setImapError(err instanceof Error ? err.message : 'Falha ao testar conexão IMAP.');
    } finally {
      setImapTesting(false);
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
              <BookOpen size={17} />
              <h3>Base Legal — ingestão manual</h3>
            </div>
            <p className="muted small">
              Cadastre uma norma pela URL oficial ou envie o PDF e informe os dados de identificação.
            </p>
            <form onSubmit={handleIngestLegislation} className="settings-form">
              <div className="settings-grid">
                <label className="field">
                  <span>Tipo da norma</span>
                  <select
                    value={legislation.tipo}
                    onChange={(e) => setLegislation({ ...legislation, tipo: e.target.value })}
                  >
                    <option value="LEI_COMPLEMENTAR">Lei Complementar</option>
                    <option value="EMENDA_CONSTITUCIONAL">Emenda Constitucional</option>
                    <option value="NOTA_TECNICA">Nota Técnica</option>
                    <option value="AJUSTE_SINIEF">Ajuste SINIEF</option>
                    <option value="CONVENIO_ICMS">Convênio ICMS</option>
                    <option value="INSTRUCAO_NORMATIVA">Instrução Normativa</option>
                    <option value="DECRETO">Decreto</option>
                    <option value="RICMS">RICMS</option>
                    <option value="DECRETO_ESTADUAL">Decreto Estadual</option>
                  </select>
                </label>
                <label className="field">
                  <span>Número</span>
                  <input
                    required
                    value={legislation.numero}
                    onChange={(e) => setLegislation({ ...legislation, numero: e.target.value })}
                  />
                </label>
                <label className="field">
                  <span>Ano</span>
                  <input
                    type="number"
                    min="1900"
                    max="9999"
                    required
                    value={legislation.ano}
                    onChange={(e) => setLegislation({ ...legislation, ano: e.target.value })}
                  />
                </label>
                <label className="field">
                  <span>Esfera</span>
                  <select
                    value={legislation.esfera}
                    onChange={(e) => setLegislation({ ...legislation, esfera: e.target.value })}
                  >
                    <option value="">Não informar</option>
                    <option value="NACIONAL">Nacional</option>
                    <option value="FEDERAL">Federal</option>
                    <option value="ESTADUAL">Estadual</option>
                  </select>
                </label>
                <label className="field">
                  <span>UF (se aplicável)</span>
                  <input
                    maxLength={2}
                    value={legislation.uf}
                    onChange={(e) => setLegislation({ ...legislation, uf: e.target.value.toUpperCase() })}
                    placeholder="SP"
                  />
                </label>
                <label className="field">
                  <span>Data de publicação</span>
                  <input
                    type="date"
                    required
                    value={legislation.data_publicacao}
                    onChange={(e) => setLegislation({ ...legislation, data_publicacao: e.target.value })}
                  />
                </label>
                <label className="field">
                  <span>Início da vigência</span>
                  <input
                    type="date"
                    required
                    value={legislation.inicio_vigencia}
                    onChange={(e) => setLegislation({ ...legislation, inicio_vigencia: e.target.value })}
                  />
                </label>
                <label className="field settings-field-wide">
                  <span>Título / ementa</span>
                  <input
                    required
                    value={legislation.titulo}
                    onChange={(e) => setLegislation({ ...legislation, titulo: e.target.value })}
                  />
                </label>
                <label className="field settings-field-wide">
                  <span>URL oficial (opcional se enviar PDF)</span>
                  <input
                    type="url"
                    value={legislation.url_oficial}
                    onChange={(e) => setLegislation({ ...legislation, url_oficial: e.target.value })}
                    placeholder="https://..."
                  />
                </label>
                <label className="field settings-field-wide">
                  <span>Documento PDF (opcional se informar URL)</span>
                  <input
                    key={legislationFile ? 'selected-legislation-file' : 'empty-legislation-file'}
                    type="file"
                    accept=".pdf,application/pdf"
                    onChange={(e) => setLegislationFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
              <button type="submit" className="btn btn-primary btn-sm" disabled={loading}>
                <Upload size={14} /> Ingerir legislação
              </button>
            </form>
            <div className="settings-section-title" style={{ marginTop: '18px' }}>
              <h3>Legislação indexada</h3>
            </div>
            {legalError && <div className="alert alert-error">{legalError}</div>}
            {legalLoading ? (
              <p className="muted small">Carregando Base Legal…</p>
            ) : legalItems.length > 0 ? (
              <div className="rich-table-wrap">
                <table className="rich-table">
                  <thead>
                    <tr>
                      <th>Norma</th>
                      <th>Esfera / UF</th>
                      <th>Status</th>
                      <th>Fonte</th>
                    </tr>
                  </thead>
                  <tbody>
                    {legalItems.map((item, index) => (
                      <tr key={item.id ?? `${item.tipo}-${item.numero}-${item.ano}-${index}`}>
                        <td>
                          <strong>{item.titulo}</strong>
                          <div className="muted small">{item.tipo} {item.numero}/{item.ano}</div>
                        </td>
                        <td>{[item.esfera, item.uf].filter(Boolean).join(' • ') || '-'}</td>
                        <td>{item.status_vigencia || '-'}</td>
                        <td>
                          {item.url_oficial && /^https?:\/\//i.test(item.url_oficial) ? (
                            <a
                              href={item.url_oficial}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="table-link"
                            >
                              Abrir fonte
                            </a>
                          ) : '-'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted small">Nenhuma norma indexada ainda.</p>
            )}
          </section>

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

            <div className="settings-section-title" style={{ marginTop: '20px' }}>
              <h3>Caixa de entrada IMAP por empresa</h3>
            </div>
            <p className="muted small">
              Configure a caixa monitorada para cada empresa. A senha nunca é exibida; deixe o campo vazio para manter a senha salva.
            </p>
            {companies.length > 0 ? (
              <>
                <label className="field" style={{ maxWidth: '420px', marginTop: '12px' }}>
                  <span>Empresa</span>
                  <select
                    value={imapCompanyId}
                    disabled={imapLoading || imapSaving || imapTesting}
                    onChange={(e) => setImapCompanyId(e.target.value)}
                  >
                    {companies.map((company) => (
                      <option key={company.id} value={company.id}>
                        {company.razao_social} — {company.cnpj}
                      </option>
                    ))}
                  </select>
                </label>
                {imapError && <div className="alert alert-error">{imapError}</div>}
                {imapInfo && <div className="alert alert-info">{imapInfo}</div>}
                {imapLoading ? (
                  <p className="muted small">Carregando configuração IMAP…</p>
                ) : (
                  <form onSubmit={handleSaveImap} className="settings-form">
                    <div className="settings-grid">
                      <label className="field">
                        <span>Host IMAP</span>
                        <input
                          required
                          value={imapHost}
                          onChange={(e) => setImapHost(e.target.value)}
                          placeholder="imap.exemplo.com"
                        />
                      </label>
                      <label className="field">
                        <span>Porta</span>
                        <input
                          type="number"
                          min="1"
                          max="65535"
                          required
                          value={imapPort}
                          onChange={(e) => setImapPort(e.target.value)}
                          placeholder="993"
                        />
                      </label>
                      <label className="field">
                        <span>Usuário</span>
                        <input
                          required
                          autoComplete="username"
                          value={imapUsername}
                          onChange={(e) => setImapUsername(e.target.value)}
                        />
                      </label>
                      <label className="field">
                        <span>Senha {imapPasswordConfigured ? '(já configurada)' : ''}</span>
                        <input
                          type="password"
                          autoComplete="new-password"
                          value={imapPassword}
                          onChange={(e) => setImapPassword(e.target.value)}
                          placeholder={imapPasswordConfigured ? 'Deixe vazio para manter' : 'Senha IMAP'}
                        />
                      </label>
                      <label className="field">
                        <span>Pasta monitorada</span>
                        <input
                          value={imapFolder}
                          onChange={(e) => setImapFolder(e.target.value)}
                          placeholder="INBOX"
                        />
                      </label>
                      <label className="field" style={{ justifyContent: 'end' }}>
                        <span>Monitoramento</span>
                        <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <input
                            type="checkbox"
                            style={{ width: 'auto' }}
                            checked={imapActive}
                            onChange={(e) => setImapActive(e.target.checked)}
                          />
                          Ativo
                        </span>
                      </label>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => void handleTestImap()}
                        disabled={imapTesting || imapSaving || imapLoading}
                      >
                        {imapTesting ? 'Testando…' : 'Testar conexão'}
                      </button>
                      <button
                        type="submit"
                        className="btn btn-primary btn-sm"
                        disabled={imapSaving || imapTesting || imapLoading}
                      >
                        {imapSaving ? 'Salvando…' : 'Salvar configuração IMAP'}
                      </button>
                    </div>
                  </form>
                )}
              </>
            ) : (
              <p className="muted small">Cadastre uma empresa para configurar uma caixa IMAP.</p>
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
                  <span>Perfil de Acesso</span>
                  <select
                    value={compAccessProfile}
                    onChange={(e) => setCompAccessProfile(e.target.value)}
                  >
                    <option value="ADMIN">Administrador</option>
                    <option value="OPERADOR_FISCAL">Operador Fiscal</option>
                    <option value="CONSULTA">Consulta</option>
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
