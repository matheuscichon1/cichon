import { useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { api } from '../services/api';
import type {
  CfopItem,
  NcmItem,
  NfseServiceItem,
  ReformaItem,
} from '../types/api';

type TableSubTab = 'cfop' | 'ncm' | 'reforma' | 'nfse';

export function TablesTab() {
  const [subTab, setSubTab] = useState<TableSubTab>('cfop');
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('ALL');
  const [liveNcm, setLiveNcm] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [cfops, setCfops] = useState<CfopItem[]>([]);
  const [ncms, setNcms] = useState<NcmItem[]>([]);
  const [reformas, setReformas] = useState<ReformaItem[]>([]);
  const [nfseServices, setNfseServices] = useState<NfseServiceItem[]>([]);

  async function searchCurrentTab(
    targetTab = subTab,
    q = query,
    f = filter,
    live = liveNcm,
  ) {
    setLoading(true);
    setError(null);
    try {
      if (targetTab === 'cfop') {
        const res = await api.tables.cfop(q, f);
        setCfops(res.items || []);
      } else if (targetTab === 'ncm') {
        const res = await api.tables.ncm(q, live);
        setNcms(res.items || []);
      } else if (targetTab === 'reforma') {
        const res = await api.tables.reforma(q, f);
        setReformas(res.items || []);
      } else {
        const res = await api.tables.nfseServices(q, f);
        setNfseServices(res.items || []);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao consultar tabela.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void searchCurrentTab(subTab, '', 'ALL', liveNcm);
  }, [subTab]);

  function switchTab(next: TableSubTab) {
    setSubTab(next);
    setQuery('');
    setFilter('ALL');
  }

  return (
    <div className="tab-content">
      <div className="section-header">
        <div>
          <h2>Tabelas Fiscais</h2>
          <p>Consulte CFOP, NCM, Reforma Tributária (IBS/CBS) e Serviços NFS-e (LC 116)</p>
        </div>
      </div>

      <div className="subtabs">
        <button
          type="button"
          className={subTab === 'cfop' ? 'active' : ''}
          onClick={() => switchTab('cfop')}
        >
          CFOP
        </button>
        <button
          type="button"
          className={subTab === 'ncm' ? 'active' : ''}
          onClick={() => switchTab('ncm')}
        >
          NCM
        </button>
        <button
          type="button"
          className={subTab === 'reforma' ? 'active' : ''}
          onClick={() => switchTab('reforma')}
        >
          Reforma (IBS/CBS)
        </button>
        <button
          type="button"
          className={subTab === 'nfse' ? 'active' : ''}
          onClick={() => switchTab('nfse')}
        >
          Serviços NFS-e
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="panel">
        <div className="filter-row mb-16">
          <div className="input-wrap flex-1">
            <Search size={15} />
            <input
              type="text"
              placeholder="Digite código ou descrição..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void searchCurrentTab();
              }}
            />
          </div>

          {subTab === 'cfop' && (
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="ALL">Todos</option>
              <option value="ENTRADA">Entrada</option>
              <option value="SAIDA">Saída</option>
            </select>
          )}

          {subTab === 'ncm' && (
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={liveNcm}
                onChange={(e) => setLiveNcm(e.target.checked)}
              />
              Consultar BrasilAPI
            </label>
          )}

          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void searchCurrentTab()}
          >
            Buscar
          </button>
        </div>

        {loading ? (
          <p className="muted">Consultando...</p>
        ) : (
          <div className="table-wrap">
            {subTab === 'cfop' && (
              <table>
                <thead>
                  <tr>
                    <th>Código</th>
                    <th>Tipo</th>
                    <th>Descrição</th>
                  </tr>
                </thead>
                <tbody>
                  {cfops.map((item, i) => (
                    <tr key={`${item.code}-${i}`}>
                      <td><code>{item.code}</code></td>
                      <td>{item.type}</td>
                      <td>{item.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {subTab === 'ncm' && (
              <table>
                <thead>
                  <tr>
                    <th>Código</th>
                    <th>Descrição</th>
                  </tr>
                </thead>
                <tbody>
                  {ncms.map((item, i) => (
                    <tr key={`${item.code}-${i}`}>
                      <td><code>{item.code}</code></td>
                      <td>{item.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {subTab === 'reforma' && (
              <table>
                <thead>
                  <tr>
                    <th>cIndOp</th>
                    <th>cClassTrib</th>
                    <th>CST</th>
                    <th>Operação</th>
                    <th>Local da Operação</th>
                  </tr>
                </thead>
                <tbody>
                  {reformas.map((item, i) => (
                    <tr key={`${item.cIndOp}-${i}`}>
                      <td><code>{item.cIndOp}</code></td>
                      <td><code>{item.cClassTrib}</code></td>
                      <td><code>{item.cst}</code></td>
                      <td>{item.operacao}</td>
                      <td>{item.local_operacao || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {subTab === 'nfse' && (
              <table>
                <thead>
                  <tr>
                    <th>Código</th>
                    <th>Grupo</th>
                    <th>NBS</th>
                    <th>cIndOp</th>
                    <th>Alíquota</th>
                    <th>Descrição</th>
                  </tr>
                </thead>
                <tbody>
                  {nfseServices.map((item, i) => (
                    <tr key={`${item.code}-${i}`}>
                      <td><code>{item.code}</code></td>
                      <td>{item.group}</td>
                      <td><code>{item.nbs || '-'}</code></td>
                      <td><code>{item.cIndOp || '-'}</code></td>
                      <td>{item.aliquota || '-'}</td>
                      <td>{item.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
