"""Cruzamento 4D: Dicionário de Dados (ERP) x Regras de Negócio x Regras SEFAZ x MOC/Web."""

from __future__ import annotations

from typing import Any

from app.agent.web_search import search_web_sources
from app.data.cavok_dictionary import search_cavok_fields
from app.error_catalog import lookup_error_candidates
from app.legal_knowledge import consultar_legislacao_ativa


def build_crossref_matrix(
    query: str,
    *,
    include_web: bool = True,
    limit: int = 5,
) -> dict[str, Any]:
    """Cruza Dicionário de Dados, Regras de Negócio, Regras SEFAZ e MOC/Web para um tema ou tag."""
    clean_q = " ".join((query or "").split()).strip()
    if not clean_q:
        return {
            "query": "",
            "dicionario_dados": [],
            "regras_negocio": [],
            "regras_sefaz": [],
            "moc_e_web": [],
            "resumo": "Consulta vazia.",
        }

    # 1. Dicionário de Dados (ERP)
    cavok_hits = search_cavok_fields(query=clean_q, limit=limit)
    dicionario_dados = [
        {
            "tabela": getattr(c, "tabela", "") or c.get("tabela", "") if isinstance(c, dict) else getattr(c, "tabela", ""),
            "campo": c.get("campo", "") if isinstance(c, dict) else getattr(c, "campo", ""),
            "tag_xml": c.get("tag_xml", "") if isinstance(c, dict) else getattr(c, "tag_xml", ""),
            "descricao": (c.get("descricao", "") if isinstance(c, dict) else getattr(c, "descricao", ""))[:220],
        }
        for c in cavok_hits
    ]

    # 2. Regras de Negócio & MOC (Base Legal / Conhecimento Ativo)
    legal_res = consultar_legislacao_ativa(clean_q)
    regras_negocio = (legal_res.get("resultados", []) if isinstance(legal_res, dict) else [])[:limit]

    # 3. Regras da SEFAZ (Catálogo de Erros / cStat / Validações)
    sefaz_hits = lookup_error_candidates(clean_q, limit=limit)
    regras_sefaz = [
        {
            "codigo": e.get("codigo", "") if isinstance(e, dict) else getattr(e, "codigo", ""),
            "titulo": e.get("titulo", "") if isinstance(e, dict) else getattr(e, "titulo", ""),
            "causa": (e.get("causa", "") if isinstance(e, dict) else getattr(e, "causa", ""))[:220],
            "acao_erp": (e.get("acao_erp", "") if isinstance(e, dict) else getattr(e, "acao_erp", ""))[:220],
        }
        for e in sefaz_hits
    ]

    # 4. MOC & Busca Web Ampla
    moc_e_web = (
        search_web_sources(clean_q, fiscal_context=True, limit=limit, broad=True, enrich_content=True)
        if include_web
        else []
    )

    return {
        "query": clean_q,
        "dicionario_dados": dicionario_dados,
        "regras_negocio": regras_negocio,
        "regras_sefaz": regras_sefaz,
        "moc_e_web": moc_e_web,
        "totais": {
            "dicionario_dados": len(dicionario_dados),
            "regras_negocio": len(regras_negocio),
            "regras_sefaz": len(regras_sefaz),
            "moc_e_web": len(moc_e_web),
        },
    }
