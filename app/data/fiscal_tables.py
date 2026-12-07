"""Dados e funções de consulta para CFOP e NCM."""

from __future__ import annotations

import json
import pathlib
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

CFOP_TABLE: list[dict[str, str]] = [
    {"code": "1101", "type": "Entrada Estadual", "description": "Compra para industrialização ou produção rural", "notes": "Entradas de mercadorias a serem utilizadas em processo de industrialização."},
    {"code": "1102", "type": "Entrada Estadual", "description": "Compra para comercialização", "notes": "Entradas de mercadorias para revenda no mesmo estado."},
    {"code": "1201", "type": "Entrada Estadual", "description": "Devolução de venda de produção do estabelecimento", "notes": "Anulação de venda de produção própria dentro do estado."},
    {"code": "1202", "type": "Entrada Estadual", "description": "Devolução de venda de mercadoria adquirida ou recebida de terceiros", "notes": "Anulação de venda de mercadoria de terceiros dentro do estado."},
    {"code": "1403", "type": "Entrada Estadual", "description": "Compra para comercialização em operação com mercadoria sujeita ao regime de substituição tributária", "notes": "Mercadoria adquirida para revenda com ICMS-ST."},
    {"code": "1556", "type": "Entrada Estadual", "description": "Compra de material para uso ou consumo", "notes": "Aquisição de bens para consumo próprio dentro do estado."},
    {"code": "2101", "type": "Entrada Interestadual", "description": "Compra para industrialização ou produção rural", "notes": "Entradas interestaduais para industrialização."},
    {"code": "2102", "type": "Entrada Interestadual", "description": "Compra para comercialização", "notes": "Entradas interestaduais para revenda."},
    {"code": "2202", "type": "Entrada Interestadual", "description": "Devolução de venda de mercadoria adquirida ou recebida de terceiros", "notes": "Devolução de cliente de outro estado."},
    {"code": "2556", "type": "Entrada Interestadual", "description": "Compra de material para uso ou consumo", "notes": "Aquisição interestadual de material de uso/consumo."},
    {"code": "3102", "type": "Entrada Exterior", "description": "Compra para comercialização", "notes": "Importação direta de mercadorias para revenda."},
    {"code": "5101", "type": "Saída Estadual", "description": "Venda de produção do estabelecimento", "notes": "Venda de mercadoria industrializada ou produzida pelo emitente no mesmo estado."},
    {"code": "5102", "type": "Saída Estadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros", "notes": "Revenda de mercadoria dentro do mesmo estado."},
    {"code": "5103", "type": "Saída Estadual", "description": "Venda de produção do estabelecimento, efetuada fora do estabelecimento", "notes": "Venda ambulante / pronta entrega de produção própria."},
    {"code": "5202", "type": "Saída Estadual", "description": "Devolução de compra para comercialização", "notes": "Devolução ao fornecedor dentro do estado."},
    {"code": "5401", "type": "Saída Estadual", "description": "Venda de produção do estabelecimento em operação com produto sujeito ao regime de substituição tributária", "notes": "Substituto tributário na venda interna."},
    {"code": "5403", "type": "Saída Estadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros em operação com mercadoria sujeita ao regime de substituição tributária, na condição de contribuinte substituto", "notes": "Revenda como substituto tributário."},
    {"code": "5405", "type": "Saída Estadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros em operação com mercadoria sujeita ao regime de substituição tributária, na condição de contribuinte substituído", "notes": "Revenda interna com ICMS-ST já retido anteriormente."},
    {"code": "5910", "type": "Saída Estadual", "description": "Remessa em bonificação, doação ou brinde", "notes": "Saída sem cobrança dentro do estado."},
    {"code": "5929", "type": "Saída Estadual", "description": "Lançamento efetuado em decorrência de emissão de documento fiscal relativo a operação ou prestação também registrada em equipamento Emissor de Cupom Fiscal (ECF) / NFC-e", "notes": "NF-e referenciando NFC-e/CF-e."},
    {"code": "6101", "type": "Saída Interestadual", "description": "Venda de produção do estabelecimento", "notes": "Venda de produção própria para outro estado."},
    {"code": "6102", "type": "Saída Interestadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros", "notes": "Revenda de mercadoria para outro estado."},
    {"code": "6108", "type": "Saída Interestadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros, destinada a não contribuinte", "notes": "Operação interestadual para consumidor final não contribuinte (DIFAL)."},
    {"code": "6403", "type": "Saída Interestadual", "description": "Venda de mercadoria adquirida ou recebida de terceiros em operação com mercadoria sujeita ao regime de substituição tributária, na condição de contribuinte substituto", "notes": "Venda interestadual com retenção de ICMS-ST."},
    {"code": "6910", "type": "Saída Interestadual", "description": "Remessa em bonificação, doação ou brinde", "notes": "Saída interestadual sem cobrança."},
    {"code": "7101", "type": "Saída Exterior", "description": "Venda de produção do estabelecimento", "notes": "Exportação de mercadoria produzida pelo emitente."},
    {"code": "7102", "type": "Saída Exterior", "description": "Venda de mercadoria adquirida ou recebida de terceiros", "notes": "Exportação de mercadoria de terceiros."},
]

NCM_LOCAL_TABLE: list[dict[str, str]] = [
    {"code": "22021000", "description": "Águas, incluindo as águas minerais e as águas gaseificadas, adicionadas de açúcar ou de outros edulcorantes ou aromatizadas", "unit": "L"},
    {"code": "22030000", "description": "Cervejas de malte", "unit": "L"},
    {"code": "30049099", "description": "Outros medicamentos constituídos por produtos misturados ou não misturados, preparados para fins terapêuticos ou profiláticos", "unit": "UN"},
    {"code": "39233000", "description": "Garrafões, garrafas, frascos e artigos semelhantes de plásticos", "unit": "UN"},
    {"code": "49019900", "description": "Outros livros, brochuras e impressos semelhantes", "unit": "UN"},
    {"code": "61091000", "description": "Camisetas (T-shirts) e camisolas interiores, de malha, de algodão", "unit": "UN"},
    {"code": "64039990", "description": "Outros calçados com sola exterior de borracha, plástico, couro natural ou reconstituído e parte superior de couro natural", "unit": "PAR"},
    {"code": "73181500", "description": "Outros parafusos e pinos ou pernos, mesmo com as porcas e arruelas, de ferro fundido, ferro ou aço", "unit": "KG"},
    {"code": "84713019", "description": "Outras máquinas automáticas para processamento de dados, portáteis (notebooks/laptops)", "unit": "UN"},
    {"code": "85171300", "description": "Telefones inteligentes (smartphones)", "unit": "UN"},
    {"code": "85287200", "description": "Outros aparelhos receptores de televisão, a cores", "unit": "UN"},
    {"code": "87032310", "description": "Automóveis de passageiros com motor de pistão alternativo, de cilindrada superior a 1.500 cm³, mas não superior a 3.000 cm³", "unit": "UN"},
    {"code": "90189099", "description": "Outros instrumentos e aparelhos para medicina, cirurgia, odontologia e veterinária", "unit": "UN"},
    {"code": "09012100", "description": "Café torrado, não descafeinado", "unit": "KG"},
    {"code": "10063021", "description": "Arroz semibranqueado ou branqueado, mesmo polido ou brunido, parboilizado", "unit": "KG"},
]


def _load_official_ncm_table() -> list[dict[str, str]]:
    """Carrega a tabela oficial de NCMs a partir de ncm_oficial.json, preservando unidades locais."""
    json_path = pathlib.Path(__file__).with_name("ncm_oficial.json")
    if not json_path.exists():
        return list(NCM_LOCAL_TABLE)

    unit_overrides = {item["code"]: item["unit"] for item in NCM_LOCAL_TABLE}
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        loaded: list[dict[str, str]] = []
        for row in raw:
            code = str(row.get("code", "")).strip()
            desc = str(row.get("description", "")).strip()
            if not code or not desc:
                continue
            if not (len(code) == 8 and code.isdigit()):
                continue
            loaded.append(
                {
                    "code": code,
                    "description": desc,
                    "unit": unit_overrides.get(code, str(row.get("unit", "UN"))),
                }
            )
        if loaded:
            return loaded
    except Exception:
        pass
    return list(NCM_LOCAL_TABLE)


NCM_LOCAL_TABLE = _load_official_ncm_table()


def search_cfop(query: str = "", op_type: str = "") -> list[dict[str, str]]:
    """Filtra a tabela de CFOPs por código, descrição ou tipo de operação."""
    q = query.strip().lower()
    t = op_type.strip().lower()
    results = []
    for item in CFOP_TABLE:
        if t and t != "all" and t not in item["type"].lower():
            continue
        if q:
            hay = f"{item['code']} {item['description']} {item['notes']} {item['type']}".lower()
            if q not in hay:
                continue
        results.append(item)
    return results


CCC_PORTAL_URL = "https://dfe-portal.svrs.rs.gov.br/NFE/CCC"

UF_TAXPAYER_PORTALS: list[dict[str, str]] = [
    {"uf": "AC", "name": "Acre", "sefaz_url": "https://sefaz.ac.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AL", "name": "Alagoas", "sefaz_url": "https://www.sefaz.al.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AP", "name": "Amapá", "sefaz_url": "https://www.sefaz.ap.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AM", "name": "Amazonas", "sefaz_url": "https://www.sefaz.am.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "BA", "name": "Bahia", "sefaz_url": "https://www.sefaz.ba.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "CE", "name": "Ceará", "sefaz_url": "https://www.sefaz.ce.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "DF", "name": "Distrito Federal", "sefaz_url": "https://www.receita.fazenda.df.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "ES", "name": "Espírito Santo", "sefaz_url": "https://sefaz.es.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "GO", "name": "Goiás", "sefaz_url": "https://www.economia.go.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MA", "name": "Maranhão", "sefaz_url": "https://sistemas1.sefaz.ma.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MT", "name": "Mato Grosso", "sefaz_url": "https://www5.sefaz.mt.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MS", "name": "Mato Grosso do Sul", "sefaz_url": "https://www.sefaz.ms.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MG", "name": "Minas Gerais", "sefaz_url": "https://www.fazenda.mg.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PA", "name": "Pará", "sefaz_url": "https://www.sefa.pa.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PB", "name": "Paraíba", "sefaz_url": "https://www.sefaz.pb.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PR", "name": "Paraná", "sefaz_url": "https://www.fazenda.pr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PE", "name": "Pernambuco", "sefaz_url": "https://www.sefaz.pe.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PI", "name": "Piauí", "sefaz_url": "https://portal.sefaz.pi.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RJ", "name": "Rio de Janeiro", "sefaz_url": "https://www.fazenda.rj.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RN", "name": "Rio Grande do Norte", "sefaz_url": "https://www.set.rn.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RS", "name": "Rio Grande do Sul", "sefaz_url": "https://www.sefaz.rs.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RO", "name": "Rondônia", "sefaz_url": "https://www.sefin.ro.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RR", "name": "Roraima", "sefaz_url": "https://www.sefaz.rr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SC", "name": "Santa Catarina", "sefaz_url": "https://www.sef.sc.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SP", "name": "São Paulo", "sefaz_url": "https://www.fazenda.sp.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SE", "name": "Sergipe", "sefaz_url": "https://www.sefaz.se.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "TO", "name": "Tocantins", "sefaz_url": "https://www.to.gov.br/sefaz/", "ccc_url": CCC_PORTAL_URL},
]


def search_uf_portals(query: str = "") -> list[dict[str, str]]:
    """Filtra os portais de consulta de contribuinte (SEFAZ / CCC) por UF ou nome do estado."""
    q = query.strip().lower()
    if not q or q == "all":
        return list(UF_TAXPAYER_PORTALS)
    return [
        item for item in UF_TAXPAYER_PORTALS
        if q in item["uf"].lower() or q in item["name"].lower()
    ]


def search_ncm(query: str = "", use_live_api: bool = True) -> dict[str, Any]:
    """Consulta NCMs na base local e, se informado termo, tenta complementar via BrasilAPI."""
    q = query.strip()
    q_lower = q.lower()

    local_matches = [
        item
        for item in NCM_LOCAL_TABLE
        if not q_lower or q_lower in item["code"].lower() or q_lower in item["description"].lower()
    ]

    if not q or not use_live_api:
        return {"source": "local", "items": local_matches[:100], "total": len(local_matches)}

    try:
        encoded = urllib.parse.quote(q)
        url = f"https://brasilapi.com.br/api/ncm/v1?search={encoded}"
        req = urllib.request.Request(url, headers={"User-Agent": "CichonNFeRevisor/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, list) and data:
            items = [
                {
                    "code": str(row.get("codigo", "")).replace(".", ""),
                    "description": str(row.get("descricao", "")),
                    "unit": "-",
                }
                for row in data[:25]
            ]
            return {"source": "brasilapi", "items": items}
    except Exception:
        pass

    return {"source": "local", "items": local_matches[:100], "total": len(local_matches)}


REFORMA_TABLE: list[dict[str, str]] = [
    {
        "cIndOp": "100101",
        "operacao": "Fornecimento presencial de bem móvel material",
        "local_operacao": "Local da entrega ou disponibilização do bem (Art. 11, I, LC 214/2025)",
        "cst": "000",
        "cst_desc": "Tributação integral",
        "cClassTrib": "000001",
        "cClassTrib_desc": "Situações tributadas integralmente pelo IBS e CBS",
        "base_legal": "LC 214/2025, Art. 11, I / NT 2025.002",
    },
    {
        "cIndOp": "100102",
        "operacao": "Fornecimento de bem móvel com entrega em domicílio (e-commerce / remessa)",
        "local_operacao": "Domicílio do destinatário / local da entrega (Art. 11, I)",
        "cst": "000",
        "cst_desc": "Tributação integral",
        "cClassTrib": "000001",
        "cClassTrib_desc": "Situações tributadas integralmente pelo IBS e CBS",
        "base_legal": "LC 214/2025, Art. 11, I / NT 2025.002",
    },
    {
        "cIndOp": "100102",
        "operacao": "Venda de alimentos destinados ao consumo humano (Anexo VII)",
        "local_operacao": "Local da entrega ou disponibilização do bem (Art. 11, I)",
        "cst": "200",
        "cst_desc": "Alíquota reduzida",
        "cClassTrib": "200034",
        "cClassTrib_desc": "Alimentos destinados ao consumo humano (redução de 60%)",
        "base_legal": "LC 214/2025, Art. 135, Anexo VII",
    },
    {
        "cIndOp": "100101",
        "operacao": "Venda de produtos da Cesta Básica Nacional de Alimentos",
        "local_operacao": "Local da entrega ou disponibilização do bem (Art. 11, I)",
        "cst": "200",
        "cst_desc": "Alíquota reduzida (alíquota zero)",
        "cClassTrib": "200003",
        "cClassTrib_desc": "Cesta Básica Nacional de Alimentos (redução de 100%)",
        "base_legal": "LC 214/2025, Art. 125, Anexo I",
    },
    {
        "cIndOp": "100101",
        "operacao": "Venda de medicamentos e dispositivos médicos (Anexo XIV)",
        "local_operacao": "Local da entrega ou disponibilização do bem (Art. 11, I)",
        "cst": "200",
        "cst_desc": "Alíquota reduzida",
        "cClassTrib": "200009",
        "cClassTrib_desc": "Medicamentos e dispositivos médicos (redução de 60%)",
        "base_legal": "LC 214/2025, Art. 133, Anexo XIV",
    },
    {
        "cIndOp": "200101",
        "operacao": "Operação com bem imóvel (locação, cessão onerosa, alienação)",
        "local_operacao": "Local onde o imóvel estiver situado (Art. 11, II)",
        "cst": "011",
        "cst_desc": "Tributação com alíquotas uniformes reduzidas",
        "cClassTrib": "011001",
        "cClassTrib_desc": "Operações com bens imóveis com redução específica de alíquota",
        "base_legal": "LC 214/2025, Art. 11, II e Art. 251+",
    },
    {
        "cIndOp": "300101",
        "operacao": "Prestação de serviço presencial sobre pessoa física",
        "local_operacao": "Local da prestação física do serviço (Art. 11, III)",
        "cst": "000",
        "cst_desc": "Tributação integral",
        "cClassTrib": "000001",
        "cClassTrib_desc": "Serviços tributados integralmente pelo IBS e CBS",
        "base_legal": "LC 214/2025, Art. 11, III",
    },
    {
        "cIndOp": "300201",
        "operacao": "Prestação de serviço à distância / digital / consultoria remota",
        "local_operacao": "Domicílio principal do adquirente (Art. 11, X)",
        "cst": "000",
        "cst_desc": "Tributação integral",
        "cClassTrib": "000001",
        "cClassTrib_desc": "Serviços prestados à distância tributados integralmente",
        "base_legal": "LC 214/2025, Art. 11, X",
    },
    {
        "cIndOp": "300301",
        "operacao": "Serviços de eventos, feiras, espetáculos e lazer",
        "local_operacao": "Local do evento ou espetáculo (Art. 11, IV)",
        "cst": "200",
        "cst_desc": "Alíquota reduzida",
        "cClassTrib": "200028",
        "cClassTrib_desc": "Produções artísticas, culturais, eventos e desportivas (redução de 60%)",
        "base_legal": "LC 214/2025, Art. 11, IV e Art. 139",
    },
    {
        "cIndOp": "400101",
        "operacao": "Exportação de bens ou serviços para o exterior",
        "local_operacao": "Exterior (imunidade / não incidência)",
        "cst": "410",
        "cst_desc": "Imunidade e não incidência",
        "cClassTrib": "410001",
        "cClassTrib_desc": "Exportação de bens materiais e imateriais/serviços",
        "base_legal": "LC 214/2025, Art. 8º / CF Art. 156-A",
    },
    {
        "cIndOp": "500101",
        "operacao": "Operação com isenção prevista em lei",
        "local_operacao": "Conforme regra do Art. 11 aplicável",
        "cst": "400",
        "cst_desc": "Isenção",
        "cClassTrib": "400001",
        "cClassTrib_desc": "Operações isentas de IBS e CBS",
        "base_legal": "LC 214/2025 / NT 2025.002",
    },
    {
        "cIndOp": "600101",
        "operacao": "Remessa para industrialização / regime de suspensão",
        "local_operacao": "Local da operação conforme Art. 11",
        "cst": "550",
        "cst_desc": "Suspensão",
        "cClassTrib": "550001",
        "cClassTrib_desc": "Operações com suspensão do pagamento de IBS e CBS",
        "base_legal": "LC 214/2025 / NT 2025.002",
    },
    {
        "cIndOp": "600201",
        "operacao": "Operação com diferimento de IBS/CBS",
        "local_operacao": "Local da operação conforme Art. 11",
        "cst": "510",
        "cst_desc": "Diferimento",
        "cClassTrib": "510001",
        "cClassTrib_desc": "Operações sujeitas ao diferimento do IBS e CBS",
        "base_legal": "LC 214/2025 / NT 2025.002",
    },
    {
        "cIndOp": "700101",
        "operacao": "Operação com combustíveis (tributação monofásica)",
        "local_operacao": "Local da operação conforme regime monofásico",
        "cst": "620",
        "cst_desc": "Tributação monofásica",
        "cClassTrib": "620001",
        "cClassTrib_desc": "Combustíveis sujeitos à tributação monofásica",
        "base_legal": "LC 214/2025, Art. 172+",
    },
]


def _load_cclasstrib_csv() -> list[dict[str, str]]:
    csv_path = Path(__file__).resolve().parent / "cclasstrib_oficial.csv"
    if not csv_path.exists():
        return []
    import csv

    rows: list[dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cclass = (row.get("cClassTrib") or "").strip()
            if not cclass:
                continue
            rows.append(
                {
                    "cIndOp": "-",
                    "operacao": (row.get("Nome cClassTrib") or "").strip(),
                    "local_operacao": (row.get("Tipo de Alíquota") or "").strip(),
                    "cst": (row.get("CST-IBS/CBS") or "").strip(),
                    "cst_desc": (row.get("Descrição CST-IBS/CBS") or "").strip(),
                    "cClassTrib": cclass,
                    "cClassTrib_desc": (row.get("Descrição cClassTrib") or "").strip(),
                    "base_legal": (row.get("LC 214/25") or "").strip(),
                    "link": (row.get("Link") or "").strip(),
                    "tipo_aliquota": (row.get("Tipo de Alíquota") or "").strip(),
                    "pRedIBS": (row.get("pRedIBS") or "").strip(),
                    "pRedCBS": (row.get("pRedCBS") or "").strip(),
                    "dIniVig": (row.get("dIniVig") or "").strip(),
                    "dFimVig": (row.get("dFimVig") or "").strip(),
                    "data_atualizacao": (row.get("DataAtualização") or "").strip(),
                    "anexo": (row.get("ANEXO") or "").strip(),
                }
            )
    return rows


_EXTRA_REFORMA = _load_cclasstrib_csv()


def search_reforma(query: str = "", cst: str = "") -> list[dict[str, str]]:
    """Filtra a tabela da Reforma Tributária (cIndOp x cClassTrib x CST) por termo ou CST."""
    q = query.strip().lower()
    c = cst.strip().lower()
    seen: set[tuple[str, str]] = set()
    results = []
    # The official CSV is the enriched, current source of truth. It supersedes
    # the compact cIndOp entries for each (CST, cClassTrib) pair.
    for item in [*_EXTRA_REFORMA, *REFORMA_TABLE]:
        key = (item.get("cst", ""), item.get("cClassTrib", ""))
        if key in seen:
            continue
        seen.add(key)
        if c and c != "all" and item["cst"].lower() != c:
            continue
        if q:
            hay = " ".join(item.values()).lower()
            if q not in hay:
                continue
        results.append(item)
    return results


CCC_PORTAL_URL = "https://dfe-portal.svrs.rs.gov.br/NFE/CCC"

UF_TAXPAYER_PORTALS: list[dict[str, str]] = [
    {"uf": "AC", "name": "Acre", "sefaz_url": "https://sefaz.ac.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AL", "name": "Alagoas", "sefaz_url": "https://www.sefaz.al.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AP", "name": "Amapá", "sefaz_url": "https://www.sefaz.ap.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AM", "name": "Amazonas", "sefaz_url": "https://www.sefaz.am.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "BA", "name": "Bahia", "sefaz_url": "https://www.sefaz.ba.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "CE", "name": "Ceará", "sefaz_url": "https://www.sefaz.ce.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "DF", "name": "Distrito Federal", "sefaz_url": "https://www.receita.fazenda.df.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "ES", "name": "Espírito Santo", "sefaz_url": "https://sefaz.es.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "GO", "name": "Goiás", "sefaz_url": "https://www.economia.go.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MA", "name": "Maranhão", "sefaz_url": "https://sistemas1.sefaz.ma.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MT", "name": "Mato Grosso", "sefaz_url": "https://www5.sefaz.mt.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MS", "name": "Mato Grosso do Sul", "sefaz_url": "https://www.sefaz.ms.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MG", "name": "Minas Gerais", "sefaz_url": "https://www.fazenda.mg.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PA", "name": "Pará", "sefaz_url": "https://www.sefa.pa.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PB", "name": "Paraíba", "sefaz_url": "https://www.sefaz.pb.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PR", "name": "Paraná", "sefaz_url": "https://www.fazenda.pr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PE", "name": "Pernambuco", "sefaz_url": "https://www.sefaz.pe.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PI", "name": "Piauí", "sefaz_url": "https://portal.sefaz.pi.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RJ", "name": "Rio de Janeiro", "sefaz_url": "https://www.fazenda.rj.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RN", "name": "Rio Grande do Norte", "sefaz_url": "https://www.set.rn.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RS", "name": "Rio Grande do Sul", "sefaz_url": "https://www.sefaz.rs.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RO", "name": "Rondônia", "sefaz_url": "https://www.sefin.ro.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RR", "name": "Roraima", "sefaz_url": "https://www.sefaz.rr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SC", "name": "Santa Catarina", "sefaz_url": "https://www.sef.sc.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SP", "name": "São Paulo", "sefaz_url": "https://www.fazenda.sp.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SE", "name": "Sergipe", "sefaz_url": "https://www.sefaz.se.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "TO", "name": "Tocantins", "sefaz_url": "https://www.to.gov.br/sefaz/", "ccc_url": CCC_PORTAL_URL},
]


def search_uf_portals(query: str = "") -> list[dict[str, str]]:
    """Filtra os portais de consulta de contribuinte (SEFAZ / CCC) por UF ou nome do estado."""
    q = query.strip().lower()
    if not q or q == "all":
        return list(UF_TAXPAYER_PORTALS)
    return [
        item for item in UF_TAXPAYER_PORTALS
        if q in item["uf"].lower() or q in item["name"].lower()
    ]


NFSE_SERVICE_CODES: list[dict[str, str]] = [
    {"code": "01.01", "group": "01 - Informática", "nbs": "1.1502.10.00", "description": "Análise e desenvolvimento de sistemas", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "01.02", "group": "01 - Informática", "nbs": "1.1502.20.00", "description": "Programação", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "01.03", "group": "01 - Informática", "nbs": "1.1503.10.00", "description": "Processamento, armazenamento ou hospedagem de dados, textos, imagens, vídeos, páginas eletrônicas, aplicativos e sistemas de informação", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "01.04", "group": "01 - Informática", "nbs": "1.1502.30.00", "description": "Elaboração de programas de computadores, inclusive de jogos eletrônicos", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "01.05", "group": "01 - Informática", "nbs": "1.1103.21.00", "description": "Licenciamento ou cessão de direito de uso de programas de computação", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "01.07", "group": "01 - Informática", "nbs": "1.1504.10.00", "description": "Suporte técnico em informática, inclusive instalação, configuração e manutenção de programas de computação e bancos de dados", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "04.01", "group": "04 - Saúde", "nbs": "1.2301.10.00", "description": "Medicina e biomedicina", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "04.03", "group": "04 - Saúde", "nbs": "1.2301.20.00", "description": "Hospitais, clínicas, laboratórios, sanatórios, manicômios, casas de saúde, prontos-socorros, ambulatórios e congêneres", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "04.12", "group": "04 - Saúde", "nbs": "1.2302.10.00", "description": "Odontologia", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "05.01", "group": "05 - Veterinária", "nbs": "1.2305.00.00", "description": "Medicina veterinária e zootecnia", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "07.01", "group": "07 - Engenharia e Construção", "nbs": "1.1401.10.00", "description": "Engenharia, agronomia, agrimensura, arquitetura, geologia, urbanismo, paisagismo e congêneres", "cIndOp": "200101", "aliquota": "2% a 5%"},
    {"code": "07.02", "group": "07 - Engenharia e Construção", "nbs": "1.0101.10.00", "description": "Execução, por administração, empreitada ou subempreitada, de obras de construção civil, hidráulica ou elétrica", "cIndOp": "200101", "aliquota": "2% a 5%"},
    {"code": "07.05", "group": "07 - Engenharia e Construção", "nbs": "1.0102.10.00", "description": "Reparação, conservação e reforma de edifícios, estradas, pontes, portos e congêneres", "cIndOp": "200101", "aliquota": "2% a 5%"},
    {"code": "08.01", "group": "08 - Educação", "nbs": "1.2201.10.00", "description": "Ensino regular pré-escolar, fundamental, médio e superior", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "08.02", "group": "08 - Educação", "nbs": "1.2205.10.00", "description": "Instrução, treinamento, orientação pedagógica e educacional, avaliação de conhecimentos de qualquer natureza", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "09.01", "group": "09 - Hospedagem e Turismo", "nbs": "1.0301.10.00", "description": "Hospedagem de qualquer natureza em hotéis, apart-service condominiais, flat, apart-hotéis, hotéis residência, pousadas", "cIndOp": "200101", "aliquota": "2% a 5%"},
    {"code": "10.01", "group": "10 - Intermediação", "nbs": "1.1801.10.00", "description": "Agenciamento, corretagem ou intermediação de câmbio, de seguros, de cartões de crédito, de planos de saúde", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "10.05", "group": "10 - Intermediação", "nbs": "1.1802.10.00", "description": "Agenciamento, corretagem ou intermediação de bens móveis ou imóveis, não abrangidos em outros itens", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "11.01", "group": "11 - Guarda e Vigilância", "nbs": "1.0504.10.00", "description": "Guarda e estacionamento de veículos terrestres automotores, de aeronaves e de embarcações", "cIndOp": "200101", "aliquota": "2% a 5%"},
    {"code": "12.01", "group": "12 - Eventos e Lazer", "nbs": "1.2501.10.00", "description": "Espetáculos teatrais, exibições cinematográficas, shows, feiras, exposições, congressos e congêneres", "cIndOp": "300301", "aliquota": "2% a 5%"},
    {"code": "14.01", "group": "14 - Manutenção", "nbs": "1.2001.10.00", "description": "Lubrificação, limpeza, lustração, revisão, carga e recarga, conserto, restauração, blindagem, manutenção e conservação de máquinas, veículos e equipamentos", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "16.01", "group": "16 - Transporte", "nbs": "1.0401.10.00", "description": "Serviços de transporte coletivo municipal rodoviário, metroviário, ferroviário e aquaviário de passageiros", "cIndOp": "300101", "aliquota": "2% a 5%"},
    {"code": "17.01", "group": "17 - Apoio Técnico e Administrativo", "nbs": "1.1403.10.00", "description": "Assessoria ou consultoria de qualquer natureza, não contida em outros itens desta lista", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "17.06", "group": "17 - Apoio Técnico e Administrativo", "nbs": "1.1404.10.00", "description": "Propaganda e publicidade, inclusive promoção de vendas, planejamento de campanhas ou sistemas de publicidade", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "17.14", "group": "17 - Apoio Técnico e Administrativo", "nbs": "1.1402.10.00", "description": "Advocacia", "cIndOp": "300201", "aliquota": "2% a 5%"},
    {"code": "17.19", "group": "17 - Apoio Técnico e Administrativo", "nbs": "1.1402.20.00", "description": "Contabilidade, inclusive serviços técnicos e auxiliares", "cIndOp": "300201", "aliquota": "2% a 5%"},
]


def search_nfse_services(query: str = "", group: str = "") -> list[dict[str, str]]:
    """Filtra a tabela de códigos de serviço da NFS-e (LC 116/2003 + NBS + cIndOp)."""
    q = query.strip().lower()
    g = group.strip().lower()
    results = []
    for item in NFSE_SERVICE_CODES:
        if g and g != "all" and not item["group"].lower().startswith(g):
            continue
        if q:
            hay = " ".join(item.values()).lower()
            if q not in hay:
                continue
        results.append(item)
    return results


CCC_PORTAL_URL = "https://dfe-portal.svrs.rs.gov.br/NFE/CCC"

UF_TAXPAYER_PORTALS: list[dict[str, str]] = [
    {"uf": "AC", "name": "Acre", "sefaz_url": "https://sefaz.ac.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AL", "name": "Alagoas", "sefaz_url": "https://www.sefaz.al.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AP", "name": "Amapá", "sefaz_url": "https://www.sefaz.ap.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "AM", "name": "Amazonas", "sefaz_url": "https://www.sefaz.am.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "BA", "name": "Bahia", "sefaz_url": "https://www.sefaz.ba.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "CE", "name": "Ceará", "sefaz_url": "https://www.sefaz.ce.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "DF", "name": "Distrito Federal", "sefaz_url": "https://www.receita.fazenda.df.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "ES", "name": "Espírito Santo", "sefaz_url": "https://sefaz.es.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "GO", "name": "Goiás", "sefaz_url": "https://www.economia.go.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MA", "name": "Maranhão", "sefaz_url": "https://sistemas1.sefaz.ma.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MT", "name": "Mato Grosso", "sefaz_url": "https://www5.sefaz.mt.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MS", "name": "Mato Grosso do Sul", "sefaz_url": "https://www.sefaz.ms.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "MG", "name": "Minas Gerais", "sefaz_url": "https://www.fazenda.mg.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PA", "name": "Pará", "sefaz_url": "https://www.sefa.pa.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PB", "name": "Paraíba", "sefaz_url": "https://www.sefaz.pb.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PR", "name": "Paraná", "sefaz_url": "https://www.fazenda.pr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PE", "name": "Pernambuco", "sefaz_url": "https://www.sefaz.pe.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "PI", "name": "Piauí", "sefaz_url": "https://portal.sefaz.pi.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RJ", "name": "Rio de Janeiro", "sefaz_url": "https://www.fazenda.rj.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RN", "name": "Rio Grande do Norte", "sefaz_url": "https://www.set.rn.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RS", "name": "Rio Grande do Sul", "sefaz_url": "https://www.sefaz.rs.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RO", "name": "Rondônia", "sefaz_url": "https://www.sefin.ro.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "RR", "name": "Roraima", "sefaz_url": "https://www.sefaz.rr.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SC", "name": "Santa Catarina", "sefaz_url": "https://www.sef.sc.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SP", "name": "São Paulo", "sefaz_url": "https://www.fazenda.sp.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "SE", "name": "Sergipe", "sefaz_url": "https://www.sefaz.se.gov.br/", "ccc_url": CCC_PORTAL_URL},
    {"uf": "TO", "name": "Tocantins", "sefaz_url": "https://www.to.gov.br/sefaz/", "ccc_url": CCC_PORTAL_URL},
]


def search_uf_portals(query: str = "") -> list[dict[str, str]]:
    """Filtra os portais de consulta de contribuinte (SEFAZ / CCC) por UF ou nome do estado."""
    q = query.strip().lower()
    if not q or q == "all":
        return list(UF_TAXPAYER_PORTALS)
    return [
        item for item in UF_TAXPAYER_PORTALS
        if q in item["uf"].lower() or q in item["name"].lower()
    ]
