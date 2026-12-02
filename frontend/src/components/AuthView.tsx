import { useState, type FormEvent } from 'react';
import { Lock, Mail, Phone, User as UserIcon } from 'lucide-react';
import { api } from '../services/api';
import type { User } from '../types/api';

type AuthMode = 'login' | 'register' | 'forgot' | 'reset';

interface AuthViewProps {
  onSuccess: (user: User) => void;
}

export function AuthView({ onSuccess }: AuthViewProps) {
  const [mode, setMode] = useState<AuthMode>(() => {
    const path = window.location.pathname;
    if (path === '/register') return 'register';
    if (path === '/forgot-password') return 'forgot';
    if (path === '/reset-password') return 'reset';
    return 'login';
  });

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [whatsapp, setWhatsapp] = useState('');
  const [password, setPassword] = useState('');
  const [token, setToken] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('token') || '';
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      if (mode === 'login') {
        const user = await api.auth.login(email, password);
        onSuccess(user);
      } else if (mode === 'register') {
        const user = await api.auth.register(name, email, whatsapp, password);
        await api.auth.login(email, password);
        onSuccess(user);
      } else if (mode === 'forgot') {
        const res = await api.auth.forgotPassword(email);
        setInfo(res.message);
      } else if (mode === 'reset') {
        const res = await api.auth.resetPassword(token, password);
        setInfo(res.message);
        setMode('login');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro inesperado.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-brand">
          <div className="brand-icon" aria-label="KMM Sys">
            K
          </div>
          <div>
            <h1>KMM Sys</h1>
            <p>Revisor Fiscal • NF-e, NFC-e &amp; NFS-e</p>
          </div>
        </div>

        <div className="auth-tabs">
          <button
            type="button"
            className={mode === 'login' ? 'active' : ''}
            onClick={() => {
              setMode('login');
              setError(null);
              setInfo(null);
            }}
          >
            Entrar
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'active' : ''}
            onClick={() => {
              setMode('register');
              setError(null);
              setInfo(null);
            }}
          >
            Criar conta
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {info && <div className="alert alert-info">{info}</div>}

        <form onSubmit={handleSubmit} className="auth-form">
          {mode === 'register' && (
            <>
              <label className="field">
                <span>Nome</span>
                <div className="input-wrap">
                  <UserIcon size={16} />
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Seu nome completo"
                  />
                </div>
              </label>

              <label className="field">
                <span>Celular (WhatsApp)</span>
                <div className="input-wrap">
                  <Phone size={16} />
                  <input
                    type="tel"
                    required
                    minLength={10}
                    maxLength={20}
                    value={whatsapp}
                    onChange={(e) => setWhatsapp(e.target.value)}
                    placeholder="(11) 99999-9999"
                  />
                </div>
              </label>
            </>
          )}

          {(mode === 'login' || mode === 'register' || mode === 'forgot') && (
            <label className="field">
              <span>E-mail</span>
              <div className="input-wrap">
                <Mail size={16} />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="voce@empresa.com"
                />
              </div>
            </label>
          )}

          {mode === 'reset' && (
            <label className="field">
              <span>Token de recuperação</span>
              <div className="input-wrap">
                <Lock size={16} />
                <input
                  type="text"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Cole o token recebido"
                />
              </div>
            </label>
          )}

          {mode !== 'forgot' && (
            <label className="field">
              <span>{mode === 'reset' ? 'Nova senha' : 'Senha'}</span>
              <div className="input-wrap">
                <Lock size={16} />
                <input
                  type="password"
                  required
                  minLength={mode === 'login' ? 1 : 8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>
            </label>
          )}

          <button type="submit" className="btn btn-primary btn-full" disabled={loading}>
            {loading
              ? 'Processando...'
              : mode === 'login'
                ? 'Entrar'
                : mode === 'register'
                  ? 'Cadastrar'
                  : mode === 'forgot'
                    ? 'Enviar recuperação'
                    : 'Redefinir senha'}
          </button>
        </form>

        <div className="auth-footer">
          {mode === 'login' && (
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                setMode('forgot');
                setError(null);
                setInfo(null);
              }}
            >
              Esqueci minha senha
            </button>
          )}
          {(mode === 'forgot' || mode === 'reset') && (
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                setMode('login');
                setError(null);
                setInfo(null);
              }}
            >
              Voltar para o login
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
