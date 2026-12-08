"""Leitor e analisador de payloads JSON fiscais (Focus NFe: NF-e, NFS-e Nacional/DPS e CT-e OS)."""

from __future__ import annotations

import json
import re
from typing import Any

FOCUS_DOC_URLS = {
    "NF-e": "https://campos.focusnfe.com.br/nfe/NotaFiscalXML.html",
    "NFS-e/DPS": "https://campos.focusnfe.com.br/nfse_nacional/EmissaoDPSXml.html",
    "CT-e OS": "https://campos.focusnfe.com.br/cte_cteos/ConhecimentoTransporteXML.html",
}

_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", re.DOTALL | re.IGNORECASE)


def extract_inline_json(text: str) -> dict[str, Any] | list[Any] | None:
    """Extrai o primeiro objeto ou array JSON válido embutido em uma mensagem do chat."""
    raw = (text or "").strip()
    if not raw:
        return None

    fenced = _FENCED_JSON_RE.search(raw)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
            if isinstance(parsed, (dict, list)):
                return parsed
        except json.JSONDecodeError:
            pass

    decoder = json.JSONDecoder()
    for idx, ch in enumerate(raw):
        if ch not in "{[":
            continue
        try:
            parsed, _end = decoder.raw_decode(raw[idx:])
            if isinstance(parsed, (dict, list)) and len(parsed) > 0:
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def detect_json_document_model(payload: dict[str, Any] | list[Any]) -> str:
    """Identifica o modelo documental Focus NFe a partir das chaves do JSON."""
    if isinstance(payload, list):
        first = next((item for item in payload if isinstance(item, dict)), {})
        return detect_json_document_model(first)

    keys = set(payload.keys())
    if keys & {
        "codigo_tributacao_nacional_iss",
        "codigo_tributacao_municipal_iss",
        "emitente_dps",
        "cnpj_prestador",
        "valor_servico",
        "codigo_nbs",
    }:
        return "NFS-e/DPS"
    if keys & {"modal", "tipo_servico", "cte", "tomador_servico", "codigo_municipio_envio"}:
        return "CT-e OS"
    if keys & {"natureza_operacao", "itens", "cnpj_emitente", "infNFe", "cfop"}:
        return "NF-e"
    return "NFS-e/DPS" if "ibs_cbs_classificacao_tributaria" in keys else "Documento Fiscal JSON"


def analyze_fiscal_json(
    payload: dict[str, Any] | list[Any],
    *,
    filename: str = "payload_chat.json",
) -> dict[str, Any]:
    """Analisa um JSON fiscal e retorna resumo para o usuário, blocos técnicos e texto para memória."""
    data = payload[0] if isinstance(payload, list) and payload and isinstance(payload[0], dict) else payload
    if not isinstance(data, dict):
        pretty = json.dumps(payload, ensure_ascii=False, indent=2)
        return {
            "model": "Documento Fiscal JSON",
            "summary": "JSON estruturado recebido e registrado na base de conhecimento.",
            "rich_blocks": [],
            "knowledge_text": pretty,
            "doc_url": None,
        }

    model = detect_json_document_model(data)
    doc_url = FOCUS_DOC_URLS.get(model)

    prestador = data.get("cnpj_prestador") or data.get("cnpj_emitente") or "-"
    tomador = data.get("razao_social_tomador") or data.get("nome_destinatario") or "-"
    tomador_doc = data.get("cnpj_tomador") or data.get("cpf_destinatario") or data.get("cnpj_destinatario") or "-"
    valor = data.get("valor_servico") or data.get("valor_total") or "-"
    nbs = data.get("codigo_nbs") or "-"
    iss_nac = data.get("codigo_tributacao_nacional_iss") or "-"
    ibs_cst = data.get("ibs_cbs_situacao_tributaria") or "-"
    ibs_class = data.get("ibs_cbs_classificacao_tributaria") or "-"
    pis_cst = data.get("situacao_tributaria_pis_cofins") or "-"

    summary_parts = [f"Li o JSON de **{model}**"]
    if tomador != "-":
        summary_parts.append(f"para o tomador **{tomador}** (`{tomador_doc}`)")
    if valor != "-":
        summary_parts.append(f"no valor de **R$ {valor}**")
    summary = " ".join(summary_parts) + ". Os dados foram salvos na sua base de conhecimento para futuras conversas."

    rows = [
        {"campo": k, "valor": json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)}
        for k, v in list(data.items())[:40]
    ]
    rich_blocks: list[dict[str, Any]] = [
        {
            "type": "badges",
            "title": f"Leitor JSON Fiscal — {model}",
            "data": {
                "items": [
                    {"label": f"Modelo: {model}", "tone": "info"},
                    {"label": f"Prestador/Emitente: {prestador}", "tone": "neutral"},
                    {"label": f"NBS: {nbs} | ISS Nac.: {iss_nac}", "tone": "neutral"},
                    {"label": f"IBS/CBS CST {ibs_cst} · cClassTrib {ibs_class}", "tone": "neutral"},
                    {"label": f"PIS/COFINS CST {pis_cst}", "tone": "neutral"},
                ]
            },
        },
        {
            "type": "table",
            "title": f"Campos do JSON ({filename})",
            "data": {
                "columns": [
                    {"key": "campo", "label": "Campo"},
                    {"key": "valor", "label": "Valor"},
                ],
                "rows": rows,
            },
        },
    ]
    if doc_url:
        rich_blocks.append(
            {
                "type": "alert",
                "title": f"Documentação Focus NFe ({model})",
                "data": {"level": "info", "message": f"Referência oficial de campos: {doc_url}"},
            }
        )

    knowledge_text = json.dumps(payload, ensure_ascii=False, indent=2)
    return {
        "model": model,
        "summary": summary,
        "rich_blocks": rich_blocks,
        "knowledge_text": knowledge_text,
        "doc_url": doc_url,
    }
