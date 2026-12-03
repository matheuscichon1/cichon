import { useState } from 'react';
import { GitCompare } from 'lucide-react';

function detectFormat(text: string): string {
  const t = text.trim();
  if (!t) return 'Aguardando';
  if (t.startsWith('{') || t.startsWith('[')) {
    try {
      JSON.parse(t);
      return 'JSON detectado';
    } catch {
      return 'JSON (inválido)';
    }
  }
  if (t.startsWith('<')) return 'XML detectado';
  return 'Texto';
}

function normalizeLines(text: string, fmt: string): string[] {
  const t = text.trim();
  if (!t) return [];
  if (fmt === 'JSON detectado') {
    try {
      return JSON.stringify(JSON.parse(t), null, 2).split('\n');
    } catch {
      return t.split('\n');
    }
  }
  if (fmt === 'XML detectado') {
    return t.replace(/(>)(<)(\/*)/g, '$1\n$2$3').split('\n').map((l) => l.trim());
  }
  return t.split('\n');
}

export function ComparatorTab() {
  const [left, setLeft] = useState('');
  const [right, setRight] = useState('');
  const [diffLines, setDiffLines] = useState<Array<{ type: 'same' | 'del' | 'add'; text: string }>>([]);
  const [summary, setSummary] = useState('');

  const leftFmt = detectFormat(left);
  const rightFmt = detectFormat(right);

  function handleFile(file: File | undefined, setter: (v: string) => void) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setter(String(reader.result || ''));
    reader.readAsText(file, 'utf-8');
  }

  function handleCompare() {
    const a = normalizeLines(left, leftFmt);
    const b = normalizeLines(right, rightFmt);
    const maxLen = Math.max(a.length, b.length);
    const out: Array<{ type: 'same' | 'del' | 'add'; text: string }> = [];
    let diffs = 0;
    for (let i = 0; i < maxLen; i += 1) {
      if (a[i] === b[i]) {
        out.push({ type: 'same', text: a[i] ?? '' });
      } else {
        diffs += 1;
        if (a[i] !== undefined) out.push({ type: 'del', text: a[i] });
        if (b[i] !== undefined) out.push({ type: 'add', text: b[i] });
      }
    }
    setDiffLines(out);
    setSummary(
      diffs === 0
        ? `Nenhuma diferença encontrada (${leftFmt} × ${rightFmt}).`
        : `${diffs} linha(s) com diferença (${leftFmt} × ${rightFmt}).`
    );
  }

  return (
    <div className="tab-content">
      <div className="section-header">
        <div>
          <h2>Comparador XML / JSON</h2>
          <p>Cole ou importe dois arquivos (.xml ou .json). O formato é identificado automaticamente.</p>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button type="button" className="btn btn-primary" onClick={handleCompare}>
            <GitCompare size={16} /> Comparar
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              setLeft('');
              setRight('');
              setDiffLines([]);
              setSummary('');
            }}
          >
            Limpar
          </button>
        </div>
      </div>

      <div className="panel" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '16px' }}>
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
            <strong>Original (Esquerda)</strong>
            <span className="badge badge-info">{leftFmt}</span>
          </div>
          <input type="file" accept=".xml,.json,.txt" onChange={(e) => handleFile(e.target.files?.[0], setLeft)} style={{ marginBottom: '8px' }} />
          <textarea
            rows={10}
            value={left}
            onChange={(e) => setLeft(e.target.value)}
            placeholder="Cole aqui o XML ou JSON original..."
            style={{ width: '100%', fontFamily: 'monospace', fontSize: '0.84rem' }}
          />
        </div>
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
            <strong>Modificado (Direita)</strong>
            <span className="badge badge-info">{rightFmt}</span>
          </div>
          <input type="file" accept=".xml,.json,.txt" onChange={(e) => handleFile(e.target.files?.[0], setRight)} style={{ marginBottom: '8px' }} />
          <textarea
            rows={10}
            value={right}
            onChange={(e) => setRight(e.target.value)}
            placeholder="Cole aqui o XML ou JSON modificado..."
            style={{ width: '100%', fontFamily: 'monospace', fontSize: '0.84rem' }}
          />
        </div>
      </div>

      {summary && <p className="muted small" style={{ margin: '12px 0 8px' }}>{summary}</p>}
      {diffLines.length > 0 && (
        <pre className="panel" style={{ overflowX: 'auto', fontSize: '0.82rem', maxHeight: '420px' }}>
          {diffLines.map((line, idx) => (
            <div
              key={idx}
              style={{
                color: line.type === 'del' ? '#ef4444' : line.type === 'add' ? '#10b981' : 'inherit',
              }}
            >
              {line.type === 'del' ? '- ' : line.type === 'add' ? '+ ' : '  '}
              {line.text}
            </div>
          ))}
        </pre>
      )}
    </div>
  );
}
