"""Parsing seguro e diagnóstico estruturado de XMLs de retorno da SEFAZ."""

from __future__ import annotations

import json
import re
from typing import Any

from lxml import etree

from app.auth.db import get_conn
from app.seeds.seed_sefaz_cstat import init_sefaz_cstat_schema

MAX_RETURN_XML_BYTES = 10 * 1024 * 1024
RETURN_ROOTS = {
    "retEnviNFe",
    "retConsReciNFe",
    "retEvento",
    "retInutNFe",
    "retDistDFeInt",
}
INVOICE_ROOTS = {"NFe", "nfeProc"}
def local_name(element: etree._Element) -> str:
    return etree.QName(element).localname


def parse_xml_root(xml_content: bytes | str) -> tuple[str | None, etree._Element | None]:
    raw = xml_content.encode("utf-8") if isinstance(xml_content, str) else xml_content
    if not raw or len(raw) > MAX_RETURN_XML_BYTES:
        return None, None
    try:
        root = etree.fromstring(
            raw,
            parser=etree.XMLParser(
                resolve_entities=False,
                no_network=True,
                load_dtd=False,
                huge_tree=False,
                recover=False,
            ),
        )
    except (etree.XMLSyntaxError, ValueError):
        return None, None
    return local_name(root), root


def _descendant_text(element: etree._Element, name: str) -> str:
    for child in element.iter():
        if local_name(child) == name and child.text:
            return child.text.strip()
    return ""


def _scope_text(scope: etree._Element, root: etree._Element, name: str) -> str:
    if scope is root:
        for child in scope:
            if local_name(child) == name and child.text:
                return child.text.strip()
        return ""
    return _descendant_text(scope, name)


def _nearest_scope(element: etree._Element, root: etree._Element) -> etree._Element:
    current = element.getparent()
    while current is not None and current is not root:
        if local_name(current) in {"infProt", "infEvento", "infInut"}:
            return current
        current = current.getparent()
    return root if element.getparent() is root else (element.getparent() or root)


def parse_return_occurrences(root: etree._Element) -> list[dict[str, str]]:
    occurrences: list[dict[str, str]] = []
    for element in root.iter():
        if local_name(element) != "cStat" or not element.text:
            continue
        code = re.sub(r"\D", "", element.text)
        if not code:
            continue
        scope = _nearest_scope(element, root)
        occurrences.append(
            {
                "cstat": code,
                "mensagem_sefaz": _scope_text(scope, root, "xMotivo"),
                "chave_acesso": _scope_text(scope, root, "chNFe"),
                "protocolo": _scope_text(scope, root, "nProt"),
                "data_recebimento": _scope_text(scope, root, "dhRecbto"),
            }
        )
    return occurrences


def _catalog_lookup(db: Any, code: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT * FROM sefaz_catalogo_cstat WHERE cstat = ?",
        (code,),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    try:
        result["tags_envolvidas"] = json.loads(result.get("tags_envolvidas") or "[]")
    except (TypeError, json.JSONDecodeError):
        result["tags_envolvidas"] = []
    return result


def diagnose_return_xml(
    xml_content: bytes | str,
    *,
    db: Any | None = None,
) -> dict[str, Any]:
    """Retorna o contexto e os blocos de UI para um XML de retorno SEFAZ."""
    root_name, root = parse_xml_root(xml_content)
    if root is None or root_name not in RETURN_ROOTS:
        raise ValueError("O XML não é um retorno SEFAZ suportado ou é inválido.")
    occurrences = parse_return_occurrences(root)
    if db is None:
        with get_conn() as conn:
            init_sefaz_cstat_schema(conn)
            return _build_diagnosis(root_name, occurrences, conn)
    init_sefaz_cstat_schema(db)
    return _build_diagnosis(root_name, occurrences, db)


def _build_diagnosis(
    root_name: str,
    occurrences: list[dict[str, str]],
    db: Any,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    analyzed: list[dict[str, Any]] = []
    distinct_rejections: dict[str, dict[str, Any]] = {}
    rejected = False

    for occurrence in occurrences:
        code = occurrence["cstat"]
        catalog = _catalog_lookup(db, code)
        kind = str((catalog or {}).get("tipo_retorno") or _classify_type(code))
        message = occurrence["mensagem_sefaz"] or str((catalog or {}).get("mensagem") or "")
        cause = str((catalog or {}).get("causa_raiz") or "")
        correction = str((catalog or {}).get("como_corrigir") or "")
        tags = (catalog or {}).get("tags_envolvidas") or []
        if isinstance(tags, str):
            tags = [tags]
        origin = str((catalog or {}).get("origem_normativa") or "Catálogo oficial não localizado")
        auto_fixable = bool((catalog or {}).get("auto_fixavel"))
        is_rejection = kind in {"REJEICAO", "DENEGACAO"}
        rejected = rejected or is_rejection
        badge_variant = "danger" if kind in {"REJEICAO", "DENEGACAO"} else (
            "success" if kind == "AUTORIZACAO" else "info"
        )
        rows.append(
            {
                "chave_acesso": occurrence["chave_acesso"] or "-",
                "cstat": {"label": f"{code} · {kind}", "variant": badge_variant},
                "mensagem_sefaz": message or "Mensagem não informada no retorno.",
                "tags_xml": ", ".join(str(tag) for tag in tags) or "-",
                "como_corrigir": correction or "Consulte o xMotivo e a norma vigente para este cStat.",
            }
        )
        analyzed.append(
            {
                **occurrence,
                "tipo_retorno": kind,
                "causa_raiz": cause or "A causa não está cadastrada; use o xMotivo retornado pela SEFAZ.",
                "como_corrigir": correction or "Consulte o xMotivo e a norma vigente para este cStat.",
                "grupo_xml": str((catalog or {}).get("grupo_xml") or ""),
                "tags_envolvidas": tags,
                "origem_normativa": origin,
                "auto_fixavel": auto_fixable,
            }
        )
        if is_rejection and code not in distinct_rejections:
            distinct_rejections[code] = analyzed[-1]

    if rejected:
        summary = f"Retorno {root_name}: {len(occurrences)} resultado(s), com rejeição ou denegação."
        severity = "danger"
    elif any(item["tipo_retorno"] == "AUTORIZACAO" for item in analyzed):
        summary = f"Retorno {root_name}: autorização identificada em {len(occurrences)} resultado(s)."
        severity = "info"
    else:
        summary = f"Retorno {root_name}: {len(occurrences)} resultado(s) analisado(s)."
        severity = "info"

    ui_blocks: list[dict[str, Any]] = [
        {
            "type": "alert_banner",
            "severity": severity,
            "title": "Diagnóstico do retorno SEFAZ",
            "description": summary if occurrences else "Nenhuma ocorrência de cStat foi encontrada no XML.",
        },
        {
            "type": "table",
            "title": "Resultados por NF-e/evento",
            "data": {
                "columns": [
                    {"key": "chave_acesso", "label": "Chave de acesso", "format": "monospace"},
                    {"key": "cstat", "label": "Código de Status", "format": "badge"},
                    {"key": "mensagem_sefaz", "label": "Mensagem SEFAZ", "format": "text"},
                    {"key": "tags_xml", "label": "Tags XML", "format": "monospace"},
                    {"key": "como_corrigir", "label": "Como corrigir", "format": "text"},
                ],
                "rows": rows,
            },
        },
    ]
    for code, item in distinct_rejections.items():
        detail: dict[str, Any] = {
            "type": "detail_card",
            "title": f"Rejeição/denegação {code}",
            "data": {
                "causa_raiz": item["causa_raiz"],
                "norma_origem": item["origem_normativa"],
                "mensagem_sefaz": item["mensagem_sefaz"],
                "tags_xml": item["tags_envolvidas"],
                "como_corrigir": item["como_corrigir"],
            },
        }
        if item["auto_fixavel"]:
            detail["data"]["action_query"] = "Envie o XML original da NF-e para eu aplicar a correção automática"
        ui_blocks.append(detail)

    return {
        "llm_context": {
            "resumo": summary,
            "raiz_xml": root_name,
            "chaves_analisadas": sorted(
                {item["chave_acesso"] for item in analyzed if item["chave_acesso"]}
            ),
            "cstats_retornados": analyzed,
            "instrucoes_correcao": [
                {
                    "cstat": item["cstat"],
                    "como_corrigir": item["como_corrigir"],
                }
                for item in analyzed
            ],
        },
        "ui_blocks": ui_blocks,
    }


def _classify_type(code: str) -> str:
    numeric = int(code) if code.isdigit() else -1
    if numeric in {100, 150}:
        return "AUTORIZACAO"
    if numeric in {110, 301, 302, 303}:
        return "DENEGACAO"
    if numeric in {101, 102, 135, 151}:
        return "EVENTO"
    if 103 <= numeric <= 109 or numeric in {137, 138}:
        return "SERVICO"
    return "REJEICAO"
