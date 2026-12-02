import { useState, type FormEvent } from 'react';
import { Bot, RefreshCw, Send } from 'lucide-react';
import { api } from '../services/api';
import type { AiAnswer } from '../types/api';

const QUICK_PROMPTS = [
  'Rejeição 204 e 539 (Duplicidade)',
  'Rejeição 610 (Total da NF difere)',
  'Rejeição 778 (NCM inexistente)',
  'Rejeição 938 (ICMS-ST retido)',
  'XML malformado / caractere & inválido',
  'Certificado digital vencido ou revogado',
  'CFOP incompatível com operação',
  'Como preencher cIndOp e cClassTrib?',
];

export function AiTab() {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<AiAnswer | null>(null);
  const [asking, setAsking] = useState(false);
  const [scraping, setScraping] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  async function askQuestion(q: string) {
    if (!q.trim()) return;
    setAsking(true);
    setError(null);
    setInfo(null);
    try {
      const res = await api.ai.ask(q);
      setAnswer(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao consultar IA fiscal.');
    } finally {
      setAsking(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void askQuestion(question);
  }

  async function handleRefreshKnowledgeBase() {
    setScraping(true);
    setError(null);
    setInfo(null);
    try {
      await api.dashboard.runFaqScraper();
      setInfo('Base de erros fiscais atualizada com sucesso.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao atualizar base de erros.');
    } finally {
      setScraping(false);
    }
  }

  return (
    <div className="tab-content">
      <div className="section-header">
        <div>
          <h2>IA Fiscal</h2>
          <p>
            Consulte rejeições SEFAZ, erros estruturais de XML, NFS-e e Reforma Tributária
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void handleRefreshKnowledgeBase()}
          disabled={scraping}
        >
          <RefreshCw size={16} className={scraping ? 'spin' : ''} />
          {scraping ? 'Atualizando base...' : 'Atualizar Base de Erros'}
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {info && <div className="alert alert-info">{info}</div>}

      <div className="panel">
        <form onSubmit={handleSubmit} className="ai-form">
          <div className="input-wrap flex-1">
            <Bot size={18} />
            <input
              type="text"
              placeholder="Descreva o erro, código de rejeição (ex: 539, 610, 778) ou dúvida fiscal..."
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={asking}>
            <Send size={15} /> {asking ? 'Consultando...' : 'Perguntar'}
          </button>
        </form>

        <div className="sample-actions" style={{ marginTop: '14px' }}>
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={asking}
              onClick={() => {
                setQuestion(prompt);
                void askQuestion(prompt);
              }}
            >
              {prompt}
            </button>
          ))}
        </div>

        {answer && (
          <div className="ai-answer-box">
            <h4>Resposta da IA Fiscal</h4>
            <p className="whitespace-pre-line">{answer.answer}</p>
            {answer.matches && answer.matches.length > 0 && (
              <div className="ai-matches" style={{ marginTop: '14px' }}>
                <span className="muted small">Erros / Referências encontradas na base:</span>
                <div className="notes-list" style={{ marginTop: '8px' }}>
                  {answer.matches.map((m, idx) => (
                    <article key={idx} className="note-item">
                      <div className="note-top">
                        <span className="badge badge-info">{m.category}</span>
                        {m.code && <code className="issue-field">{m.code}</code>}
                      </div>
                      <h4>{m.question}</h4>
                      <p>{m.answer}</p>
                    </article>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
