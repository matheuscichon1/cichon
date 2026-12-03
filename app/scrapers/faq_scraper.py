"""Varredor e base de conhecimento de erros e perguntas frequentes (FAQ) de documentos fiscais."""

from __future__ import annotations

import os
import time
import urllib.parse
from typing import Any

import httpx
from lxml import html

import httpx

from app.auth.db import get_conn
from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma
from app.scrapers.sefaz_scraper import list_technical_notes
from app.data.fiscal_tables import search_reforma
from app.scrapers.sefaz_scraper import list_technical_notes

SEED_FAQS: list[dict[str, str]] = [
    {
        "code": "Rejeição 204",
        "title": "Duplicidade de NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Autorização",
        "description": "Ocorre quando já existe uma NF-e autorizada na SEFAZ com a mesma chave de acesso (mesmo CNPJ emitente, modelo, série e número).",
        "solution": "Verifique se a nota já foi autorizada anteriormente consultando a chave de acesso. Caso contrário, utilize o próximo número sequencial disponível ou recupere o protocolo de autorização.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 215",
        "title": "Falha no schema XML",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "Estrutura XML",
        "description": "O XML enviado não está em conformidade com o esquema XSD vigente da SEFAZ (tags faltantes, ordem incorreta, tamanho de campo inválido ou caracteres especiais não escapados).",
        "solution": "Valide o XML contra o XSD oficial da versão 4.00, remova acentos/caracteres inválidos se necessário e verifique campos obrigatórios como NCM (8 dígitos) e CFOP (4 dígitos).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 539",
        "title": "Duplicidade de NF-e com diferença na Chave de Acesso",
        "doc_type": "NF-e",
        "category": "Autorização",
        "description": "Já existe uma NF-e autorizada com o mesmo CNPJ, modelo, série e número, mas com código numérico (cNF) ou data de emissão diferente.",
        "solution": "Não reutilize o mesmo número de nota com outro cNF. Consulte a nota original na SEFAZ ou avance para o próximo número.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 610",
        "title": "Total da NF-e difere do somatório dos Valores que compõem o valor total da NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Cálculo / Totais",
        "description": "O campo vNF (Valor Total da NF-e) não bate com a soma: vProd - vDesc - vICMSDeson + vST + vFCPST + vFrete + vSeg + vOutro + vII + vIPI + vIPIDevol.",
        "solution": "Recalcule os totais dos itens e confira arredondamentos de centavos, descontos (vDesc) e frete/outras despesas acessórias.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 938",
        "title": "Não informada vBCSTRet, pST, vICMSSubstituto e vICMSSTRet",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / ICMS-ST",
        "description": "Para operações com CST 60 ou CSOSN 500 destinadas a não contribuinte ou em operações específicas, a SEFAZ exige os valores retidos anteriormente por substituição tributária.",
        "solution": "Preencha os campos de ICMS-ST retido anteriormente (vBCSTRet, pST, vICMSSubstituto, vICMSSTRet) com base na nota de compra ou informe zeros conforme regra da UF.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 778",
        "title": "Informado NCM inexistente",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / NCM",
        "description": "O código NCM informado no item não existe na tabela oficial vigente da Receita Federal / MDIC.",
        "solution": "Consulte a aba 'Consulta NCM' para verificar o código atualizado de 8 dígitos vigente na tabela TIPI/NCM.",
        "source_url": "https://www.gov.br/receitafederal",
    },
    {
        "code": "Rejeição 528",
        "title": "Valor do ICMS difere do produto BC e Alíquota",
        "doc_type": "NF-e",
        "category": "Cálculo / ICMS",
        "description": "O valor informado em vICMS não corresponde a (vBC * pICMS / 100), respeitando a tolerância de R$ 0,01.",
        "solution": "Verifique se a base de cálculo (vBC) inclui frete/despesas quando aplicável e recalcule vICMS com 2 casas decimais.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "FAQ Reforma 01",
        "title": "Como funcionará o destaque de IBS e CBS na NF-e em 2026?",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "Reforma Tributária",
        "description": "Em 2026 inicia-se o período de testes da Reforma Tributária (EC 132/2023 e LC 214/2025) com alíquota-teste de 0,9% para CBS e 0,1% para IBS.",
        "solution": "Conforme a NT 2025.001, os novos grupos de IBS/CBS devem ser preenchidos no XML. O valor destacado em 2026 é compensável com PIS/COFINS ou dispensado de recolhimento se cumpridas as obrigações acessórias.",
        "source_url": "https://www.gov.br/fazenda/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria",
    },
    {
        "code": "FAQ NFS-e 01",
        "title": "Qual a diferença entre RPS e NFS-e?",
        "doc_type": "NFS-e",
        "category": "Conceitos Gerais",
        "description": "O RPS (Recibo Provisório de Serviços) é um documento emitido pelo prestador em caso de indisponibilidade ou lote, que deve ser convertido em NFS-e junto à prefeitura.",
        "solution": "Envie o lote de RPS para o webservice da prefeitura (padrão ABRASF ou Padrão Nacional) dentro do prazo legal do município para gerar a NFS-e definitiva.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição 203",
        "title": "Emissor não habilitado para emissão de NF-e",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Credenciamento",
        "description": "A empresa emitente não está credenciada na SEFAZ da sua UF para emitir NF-e ou NFC-e no ambiente (produção ou homologação).",
        "solution": "Verifique a regularidade da Inscrição Estadual (IE) e solicite o credenciamento de emissor junto à SEFAZ estadual.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 213",
        "title": "CNPJ-Base do Emitente difere do CNPJ-Base do Certificado Digital",
        "doc_type": "NF-e / NFC-e",
        "category": "Certificado Digital",
        "description": "O certificado digital (e-CNPJ) utilizado para assinar o XML pertence a um CNPJ-base diferente do CNPJ do emitente informado na tag <emit>.",
        "solution": "Selecione o certificado digital correto correspondente à empresa emissora (mesmos 8 primeiros dígitos do CNPJ).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 207",
        "title": "CNPJ do emitente inválido",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Emitente",
        "description": "O número do CNPJ do emitente informado no XML possui dígitos verificadores inválidos ou formatação incorreta.",
        "solution": "Corrija o CNPJ do emitente no cadastro da empresa utilizando apenas os 14 dígitos numéricos válidos.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 209",
        "title": "IE do emitente inválida",
        "doc_type": "NF-e / NFC-e",
        "category": "Cadastro / Emitente",
        "description": "A Inscrição Estadual (IE) do emitente está incorreta, suspensa ou não confere com o Cadastro Centralizado de Contribuintes (CCC).",
        "solution": "Consulte o Sintegra ou o CCC da UF do emitente e atualize a Inscrição Estadual sem pontuação.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 212",
        "title": "Data de emissão NF-e posterior à data de recebimento",
        "doc_type": "NF-e / NFC-e",
        "category": "Datas / Prazos",
        "description": "A data/hora de emissão (dhEmi) informada no XML está adiantada em relação ao relógio oficial dos servidores da SEFAZ.",
        "solution": "Sincronize o relógio e o fuso horário (Horário de Brasília / NTP) do servidor ou computador emissor.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 508",
        "title": "CST incompatível na operação com Não Contribuinte",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / CST",
        "description": "Foi informado um CST/CSOSN incompatível com operação destinada a consumidor final não contribuinte (indIEDest=9).",
        "solution": "Revise o CST/CSOSN e o CFOP do item (ex: utilizar CST 00, 20, 40, 41, 60 ou CSOSN 102, 103, 300, 400, 500 conforme o regime).",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição 382",
        "title": "CFOP não permitido para o CST informado",
        "doc_type": "NF-e / NFC-e",
        "category": "Tributação / CFOP",
        "description": "O CFOP informado no item não é compatível com o Código de Situação Tributária (CST/CSOSN) utilizado.",
        "solution": "Verifique a tabela de compatibilidade CFOP x CST/CSOSN no Manual de Orientação do Contribuinte (MOC) e ajuste o item.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/principal.aspx",
    },
    {
        "code": "Rejeição E160",
        "title": "Arquivo em desacordo com o XML Schema (ABRASF)",
        "doc_type": "NFS-e",
        "category": "Estrutura XML",
        "description": "O XML do RPS/NFS-e não atende ao schema XSD exigido pela prefeitura ou pelo Padrão Nacional (tags ausentes, ordem incorreta ou formato inválido).",
        "solution": "Valide os campos obrigatórios (tomador, código de serviço LC 116, CNAE, alíquota) e remova caracteres especiais não escapados.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição E43",
        "title": "Inscrição Municipal do prestador não encontrada",
        "doc_type": "NFS-e",
        "category": "Cadastro / Prestador",
        "description": "A Inscrição Municipal (IM) informada no XML não foi localizada ou não está ativa para emissão de NFS-e na prefeitura.",
        "solution": "Confira a Inscrição Municipal no cadastro da empresa (apenas números) e verifique se o CNPJ está habilitado no webservice municipal.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "Rejeição E178",
        "title": "Inconsistência de regra de negócio ou tributação do RPS",
        "doc_type": "NFS-e",
        "category": "Tributação / ISS",
        "description": "Erro na validação de regras de negócio do RPS no padrão ABRASF, geralmente ligado à Natureza da Operação, alíquota de ISS ou retenções incompatíveis.",
        "solution": "Revise a Natureza da Operação, a alíquota do ISS para o CNAE/serviço e as retenções (PIS/COFINS/CSLL/IRRF) conforme o manual da prefeitura.",
        "source_url": "https://www.gov.br/nfse/pt-br",
    },
    {
        "code": "MOC - Fluxo de Emissão",
        "title": "Lógica de Emissão e Autorização de NF-e / NFC-e (MOC 7.0)",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Pelo Manual de Orientação do Contribuinte (MOC), a emissão segue 6 etapas: (1) Montagem do XML no leiaute 4.00; (2) Geração da Chave de Acesso de 44 dígitos; (3) Assinatura Digital XMLDSig com e-CNPJ; (4) Validação contra o Schema XSD; (5) Transmissão síncrona/assíncrona ao WebService NFeAutorizacao4; (6) Retorno cStat=100 (Autorizado) com protocolo nProt.",
        "solution": "Garanta que o XML passe na validação XSD antes da transmissão, que o certificado esteja válido e que o relógio esteja sincronizado com o Horário de Brasília.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Chave de Acesso",
        "title": "Formação da Chave de Acesso (44 dígitos) e Módulo 11",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "A Chave de Acesso (44 dígitos) é composta por: cUF (2) + AAMM (4) + CNPJ (14) + mod (2: 55 NF-e / 65 NFC-e) + serie (3) + nNF (9) + tpEmis (1) + cNF (8) + cDV (1). O cDV é calculado pelo algoritmo Módulo 11 com pesos de 2 a 9 da direita para a esquerda.",
        "solution": "Em caso de Rejeição de Chave de Acesso ou cDV inválido, verifique se o CNPJ, modelo, série e número têm zeros à esquerda corretos e recalcule o dígito verificador em Módulo 11.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Contingência",
        "title": "Modos de Contingência na Emissão (tpEmis)",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Quando a SEFAZ autorizadora está indisponível, o MOC define os modos de contingência via tag tpEmis: 1=Normal; 4=EPEC (Evento Prévio); 6=SVC-AN; 7=SVC-RS (NF-e); 9=Contingência Offline (exclusiva para NFC-e, com prazo de transmissão de até 24h).",
        "solution": "Para NF-e utilize SVC-AN ou SVC-RS conforme a UF; para NFC-e utilize tpEmis=9 (Offline) e transmita o XML assim que a conexão retornar.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - Eventos Pós-Emissão",
        "title": "Cancelamento, Carta de Correção (CC-e) e Inutilização",
        "doc_type": "NF-e / NFC-e",
        "category": "MOC / Emissão",
        "description": "Após autorizada (cStat=100), a NF-e pode ser cancelada (tpEvento=110111, prazo padrão de 24h) se não houver circulação. Pequenos erros sem impacto fiscal usam CC-e (tpEvento=110110). Numerações puladas devem ser inutilizadas via NFeInutilizacao4 até o 10º dia do mês seguinte.",
        "solution": "Nunca reutilize número de nota rejeitada por duplicidade ou pulada; utilize o serviço de Inutilização para manter a sequência fiscal regular.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
    {
        "code": "MOC - IBS/CBS (NT 2025.002)",
        "title": "Lógica de Preenchimento IBS/CBS na Emissão (cIndOp, CST e cClassTrib)",
        "doc_type": "NF-e / NFC-e / NFS-e",
        "category": "MOC / Emissão",
        "description": "Na Reforma Tributária (LC 214/2025 e NT 2025.002), cada item exige o grupo IBSCBS com CST (3 dígitos), cClassTrib (6 dígitos, onde os 3 primeiros coincidem com o CST) e, nas operações aplicáveis, cIndOp (6 dígitos) para definir o local da operação pelo princípio do destino (Art. 11).",
        "solution": "Consulte a aba 'cIndOp × cClassTrib' para cruzar o tipo de operação, o local do consumo e o enquadramento legal antes de transmitir o XML.",
        "source_url": "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY=",
    },
]


def run_faq_scraper() -> dict[str, Any]:
    """Popula e atualiza a base de conhecimento de erros e FAQs fiscais."""
    now = time.time()
    inserted = 0
    with get_conn() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(fiscal_faqs)").fetchall()}
        if "legal_basis" not in cols:
            conn.execute("ALTER TABLE fiscal_faqs ADD COLUMN legal_basis TEXT NOT NULL DEFAULT ''")

        for item in SEED_FAQS:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO fiscal_faqs
                    (code, title, doc_type, category, description, solution, source_url, legal_basis, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["code"],
                    item["title"],
                    item["doc_type"],
                    item["category"],
                    item["description"],
                    item["solution"],
                    item["source_url"],
                    item.get("legal_basis", "Ajuste SINIEF 07/05 / Manual de Orientação do Contribuinte (MOC)"),
                    now,
                ),
            )
            inserted += cur.rowcount

    return {
        "status": "ok",
        "total_processed": len(SEED_FAQS),
        "new_inserted": inserted,
    }


def list_faqs(query: str = "", category: str = "") -> list[dict[str, Any]]:
    """Lista e filtra FAQs e erros fiscais."""
    with get_conn() as conn:
        sql = "SELECT id, code, title, doc_type, category, description, solution, source_url, legal_basis FROM fiscal_faqs WHERE 1=1"
        params: list[Any] = []
        if category and category != "ALL":
            sql += " AND category = ?"
            params.append(category)
        if query:
            like = f"%{query.strip()}%"
            sql += " AND (code LIKE ? OR title LIKE ? OR description LIKE ? OR solution LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY id ASC"
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _ask_gemini(question: str, context_blocks: list[str]) -> str | None:
    """Consulta a API do Gemini usando o contexto local (FAQs, NTs e cClassTrib)."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None

    context_text = "\n\n".join(context_blocks[:6]) if context_blocks else "Sem contexto local específico."
    prompt = (
        "Você é um especialista fiscal brasileiro (NF-e, NFC-e, NFS-e, SEFAZ e Reforma Tributária IBS/CBS - LC 214/2025).\n"
        "Responda à dúvida do usuário de forma clara e objetiva, sempre citando a **Base legal** e a **Fonte** quando disponíveis.\n\n"
        f"Contexto da base local (FAQs, Notas Técnicas e cClassTrib):\n{context_text}\n\n"
        f"Pergunta do usuário: {question}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        with httpx.Client(timeout=15) as client:
            resp = client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None


def _search_web_legislation(question: str, limit: int = 3) -> list[dict[str, str]]:
    """Busca referências na web priorizando portais oficiais e legislação vigente."""
    query = f"{question.strip()} legislação fiscal Brasil gov.br planalto sefaz"
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    }
    results: list[dict[str, str]] = []
    try:
        with httpx.Client(follow_redirects=True, timeout=6, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
        tree = html.fromstring(resp.text)
        for node in tree.xpath("//div[contains(@class, 'result')]")[:10]:
            title_el = node.xpath(".//a[contains(@class, 'result__a')]")
            snippet_el = node.xpath(".//*[contains(@class, 'result__snippet')]")
            if not title_el:
                continue
            title = " ".join(title_el[0].text_content().split())
            href = title_el[0].get("href") or ""
            snippet = " ".join(snippet_el[0].text_content().split()) if snippet_el else ""
            if not title or not href:
                continue
            is_official = any(dom in href.lower() for dom in ("gov.br", "planalto.gov.br", "fazenda", "confaz", "receita"))
            results.append({
                "title": title,
                "url": href,
                "snippet": snippet,
                "official": "1" if is_official else "0",
            })
        results.sort(key=lambda r: r["official"], reverse=True)
        return results[:limit]
    except Exception:
        return []


def answer_fiscal_question(question: str) -> dict[str, Any]:
    """Responde perguntas fiscais usando FAQs, Notas Técnicas, cClassTrib e Gemini (se configurado)."""
    q = question.strip().lower()
    if not q:
        return {
            "answer": "Digite uma dúvida, código de rejeição (ex: 204, 539, 610) ou tema da Reforma Tributária.",
            "matches": [],
        }

    all_faqs = list_faqs()
    scored: list[tuple[int, dict[str, Any]]] = []
    tokens = [t for t in q.replace("?", "").replace(",", "").split() if len(t) >= 2]

    for faq in all_faqs:
        haystack = f"{faq['code']} {faq['title']} {faq['category']} {faq['description']} {faq['solution']}".lower()
        score = sum(3 if t in faq["code"].lower() else 1 for t in tokens if t in haystack)
        if score > 0:
            scored.append((score, faq))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_matches = [item[1] for item in scored[:3]]

    nt_matches = list_technical_notes(query=q, limit=3)
    reforma_matches = search_reforma(query=q)[:3]
    cfop_matches = search_cfop(query=q)[:2]
    nfse_matches = search_nfse_services(query=q)[:2]
    ncm_matches = (
        search_ncm(query=q, use_live_api=False).get("items", [])[:2]
        if (any(t.isdigit() and len(t) >= 4 for t in tokens) or "ncm" in q)
        else []
    )
    web_matches = _search_web_legislation(question, limit=3)

    context_blocks: list[str] = []
    for m in top_matches:
        context_blocks.append(
            f"[FAQ {m['code']}] {m['title']}: {m['description']} | Solução: {m['solution']} | Base legal: {m.get('legal_basis', '')}"
        )
    for nt in nt_matches:
        context_blocks.append(
            f"[Nota Técnica {nt.get('code', '')}] {nt.get('title', '')}: {nt.get('summary', '')} | PDF: {nt.get('url', '')}"
        )
    for r in reforma_matches:
        context_blocks.append(
            f"[cClassTrib {r.get('cClassTrib', '')} | CST {r.get('cst', '')}] {r.get('operacao', '')} | Base legal: {r.get('base_legal', '')}"
        )
    for c in cfop_matches:
        context_blocks.append(f"[CFOP {c['code']}] ({c['type']}) {c['description']}")
    for s in nfse_matches:
        context_blocks.append(f"[NFS-e {s['code']}] (NBS {s['nbs']} | cIndOp {s['cIndOp']}) {s['description']}")
    for n in ncm_matches:
        context_blocks.append(f"[NCM {n['code']}] {n['description']}")
    for w in web_matches:
        tag = "Legislação/Oficial" if w["official"] == "1" else "Web"
        context_blocks.append(f"[{tag}] {w['title']}: {w['snippet']} | Fonte: {w['url']}")

    gemini_answer = _ask_gemini(question, context_blocks)
    if gemini_answer:
        return {
            "answer": gemini_answer,
            "matches": top_matches,
        }

    if not top_matches and not nt_matches and not reforma_matches and not cfop_matches and not nfse_matches and not ncm_matches and not web_matches:
        return {
            "answer": (
                "Não encontrei uma correspondência exata na base local. "
                "Tente buscar pelo código numérico da rejeição (ex: 204, 215, 610, 938) "
                "ou termos como 'IBS', 'CBS', 'cClassTrib', 'NCM', 'ICMS' ou 'RPS'."
            ),
            "matches": [],
        }

    parts: list[str] = []
    for c in cfop_matches:
        parts.append(f"**CFOP {c['code']}** ({c['type']}): {c['description']}")
    for s in nfse_matches:
        parts.append(f"**Serviço NFS-e {s['code']}** (NBS `{s['nbs']}` | cIndOp `{s['cIndOp']}`): {s['description']}")
    for n in ncm_matches:
        parts.append(f"**NCM {n['code']}**: {n['description']}")
    if web_matches:
        web_lines = [
            f"- **{'[Oficial] ' if w['official'] == '1' else ''}{w['title']}**: {w['snippet']} ({w['url']})"
            for w in web_matches
        ]
        parts.append("**Fontes na Web & Legislação Vigente:**\n" + "\n".join(web_lines))
    if top_matches:
        best = top_matches[0]
        legal = best.get("legal_basis") or "Ajuste SINIEF 07/05 / Manual de Orientação do Contribuinte (MOC)"
        source = best.get("source_url") or "https://www.nfe.fazenda.gov.br/portal/principal.aspx"
        parts.append(
            f"**{best['code']} — {best['title']}**\n\n"
            f"{best['description']}\n\n"
            f"**Solução recomendada:** {best['solution']}\n\n"
            f"**Base legal:** {legal}\n"
            f"**Fonte oficial:** {source}"
        )
    if nt_matches:
        nt = nt_matches[0]
        parts.append(f"**Nota Técnica relacionada:** {nt.get('title', '')} ({nt.get('url', '')})")
    if reforma_matches:
        r = reforma_matches[0]
        parts.append(
            f"**cClassTrib relacionado:** `{r.get('cClassTrib', '')}` (CST `{r.get('cst', '')}`) — "
            f"{r.get('operacao', '')} | Base legal: {r.get('base_legal', '')}"
        )

    return {
        "answer": "\n\n".join(parts),
        "matches": top_matches,
    }
