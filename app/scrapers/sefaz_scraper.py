"""Varredor de Notas Técnicas da SEFAZ e comunicados do Comitê Gestor IBS/CBS."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx
from lxml import html

from app.auth.db import get_conn

logger = logging.getLogger("cichon.scraper.sefaz")

SEFAZ_NFE_NT_URL = "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=04BIflQt1aY="
REFORMA_GOV_URL = "https://www.gov.br/fazenda/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria"

SEED_TECHNICAL_NOTES: list[dict[str, str]] = [
    {
        "source": "SEFAZ / ENCAT",
        "code": "NT 2025.001",
        "title": "Nota Técnica 2025.001 - Adequação da NF-e/NFC-e à Reforma Tributária (IBS e CBS)",
        "summary": "Define novos grupos e campos no leiaute da NF-e/NFC-e para destaque do IBS (Imposto sobre Bens e Serviços) e da CBS (Contribuição sobre Bens e Serviços), além do Imposto Seletivo (IS), com cronograma de homologação em 2025 e produção em 2026.",
        "category": "REFORMA",
        "published_at": "2025-02-15",
        "url": SEFAZ_NFE_NT_URL,
    },
    {
        "source": "Comitê Gestor IBS/CBS",
        "code": "CG-IBS/CBS 01/2025",
        "title": "Comunicado CG-IBS/CBS - Diretrizes para Fase de Testes da Alíquota-Teste (0,9% CBS e 0,1% IBS)",
        "summary": "Orienta contribuintes e desenvolvedores de ERP sobre a obrigatoriedade de preenchimento dos campos de IBS e CBS em 2026 com alíquota-teste compensável com PIS/COFINS.",
        "category": "IBS_CBS",
        "published_at": "2025-03-10",
        "url": REFORMA_GOV_URL,
    },
    {
        "source": "SEFAZ / ENCAT",
        "code": "NT 2024.002",
        "title": "Nota Técnica 2024.002 - Atualização de Regras de Validação de NF-e/NFC-e e Código de Benefício Fiscal",
        "summary": "Atualiza regras de validação para cBenef, CST/CSOSN e consistência de valores de ICMS desonerado e FCP.",
        "category": "SEFAZ",
        "published_at": "2024-11-20",
        "url": SEFAZ_NFE_NT_URL,
    },
    {
        "source": "SEFAZ / ENCAT",
        "code": "NT 2024.001",
        "title": "Nota Técnica 2024.001 - Alterações de Leiaute e Novas Rejeições para Operações Interestaduais",
        "summary": "Introduz novas validações de CFOP x UF de destino, além de ajustes no grupo de cobrança e formas de pagamento (tPag).",
        "category": "SEFAZ",
        "published_at": "2024-08-05",
        "url": SEFAZ_NFE_NT_URL,
    },
    {
        "source": "Comitê Gestor IBS/CBS",
        "code": "LC 214/2025",
        "title": "Regulamentação da Reforma Tributária - Lei Complementar 214/2025 (IBS, CBS e IS)",
        "summary": "Institui oficialmente o IBS, a CBS e o Imposto Seletivo, define regimes específicos, cesta básica nacional com alíquota zero e regras de split payment.",
        "category": "IBS_CBS",
        "published_at": "2025-01-16",
        "url": REFORMA_GOV_URL,
    },
    {
        "source": "SEFAZ / ENCAT",
        "code": "NT 2023.004",
        "title": "Nota Técnica 2023.004 - Regras de Validação de Meios de Pagamento e Intermediador",
        "summary": "Detalha a obrigatoriedade do preenchimento do CNPJ do intermediador da transação (indIntermed) e validações de troco e bandeira de cartão.",
        "category": "SEFAZ",
        "published_at": "2023-12-12",
        "url": SEFAZ_NFE_NT_URL,
    },
]


def _fetch_live_sefaz_notes() -> list[dict[str, str]]:
    """Tenta buscar notas técnicas diretamente do portal da NF-e."""
    found: list[dict[str, str]] = []
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }
    try:
        with httpx.Client(follow_redirects=True, timeout=10, headers=headers, verify=False) as client:
            resp = client.get(SEFAZ_NFE_NT_URL)
            resp.raise_for_status()
            raw = resp.text
        tree = html.fromstring(raw)
        links = tree.xpath("//a[contains(@href, 'exibirArquivo.aspx')]")
        for link in links[:40]:
            text = " ".join(link.text_content().split())
            if not text:
                continue
            href = (link.get("href") or SEFAZ_NFE_NT_URL).replace(" ", "%20")
            if not href.startswith("http"):
                href = f"https://www.nfe.fazenda.gov.br/portal/{href.lstrip('/')}"
            match = re.search(r"(NT\s*\d{4}\.\d{3}|Nota Técnica\s*\d{4}\.\d{3})", text, re.IGNORECASE)
            code = match.group(1) if match else text[:40]
            category = "REFORMA" if any(k in text.lower() for k in ("ibs", "cbs", "reforma")) else "SEFAZ"
            found.append(
                {
                    "source": "SEFAZ / Portal NF-e (PDF)",
                    "code": code,
                    "title": text[:200],
                    "summary": f"PDF oficial da {text[:200]}",
                    "category": category,
                    "published_at": time.strftime("%Y-%m-%d"),
                    "url": href,
                }
            )
    except Exception as exc:
        logger.info("Varredura live SEFAZ indisponível no momento (%s); usando base local atualizada.", exc)
    return found


def run_sefaz_scraper(include_live: bool = True) -> dict[str, Any]:
    """Executa o varredor de notas técnicas SEFAZ e Comitê IBS/CBS e salva no banco."""
    items = list(SEED_TECHNICAL_NOTES)
    live_count = 0
    if include_live:
        live_items = _fetch_live_sefaz_notes()
        live_count = len(live_items)
        items.extend(live_items)

    now = time.time()
    inserted = 0
    with get_conn() as conn:
        for item in items:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO technical_notes
                    (source, code, title, summary, category, published_at, url, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["source"],
                    item["code"],
                    item["title"],
                    item["summary"],
                    item["category"],
                    item["published_at"],
                    item["url"],
                    now,
                ),
            )
            inserted += cur.rowcount

    return {
        "status": "ok",
        "total_processed": len(items),
        "live_fetched": live_count,
        "new_inserted": inserted,
    }


def list_technical_notes(category: str | None = None, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Lista as notas técnicas armazenadas, opcionalmente filtradas por categoria e termo."""
    q = query.strip()
    sql = """
        SELECT id, source, code, title, summary, category, published_at, url, fetched_at
        FROM technical_notes
        WHERE 1=1
    """
    params: list[Any] = []
    if category and category != "ALL":
        sql += " AND category = ?"
        params.append(category)
    if q:
        sql += " AND (code LIKE ? OR title LIKE ? OR summary LIKE ? OR source LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like, like])
    sql += " ORDER BY published_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [dict(r) for r in rows]
