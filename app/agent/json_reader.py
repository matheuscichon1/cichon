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


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _validate_nfse_dps_rules(data: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []

    prestador = _digits(data.get("cnpj_prestador"))
    if len(prestador) != 14:
        findings.append({
            "regra": "Identificação do Prestador (CNPJ)",
            "status": "Rejeição provável",
            "campo": "cnpj_prestador",
            "detalhe": "Deve conter 14 dígitos numéricos.",
        })
    else:
        findings.append({
            "regra": "Identificação do Prestador (CNPJ)",
            "status": "OK",
            "campo": "cnpj_prestador",
            "detalhe": f"CNPJ {prestador} informado.",
        })

    tomador_cnpj = _digits(data.get("cnpj_tomador"))
    tomador_cpf = _digits(data.get("cpf_tomador"))
    if tomador_cnpj and len(tomador_cnpj) != 14:
        findings.append({
            "regra": "Identificação do Tomador",
            "status": "Rejeição provável",
            "campo": "cnpj_tomador",
            "detalhe": "CNPJ do tomador deve ter 14 dígitos.",
        })
    elif not tomador_cnpj and not tomador_cpf:
        findings.append({
            "regra": "Identificação do Tomador",
            "status": "Atenção",
            "campo": "cnpj_tomador / cpf_tomador",
            "detalhe": "Tomador não identificado; confira se a operação permite emissão sem tomador.",
        })
    else:
        findings.append({
            "regra": "Identificação do Tomador",
            "status": "OK",
            "campo": "cnpj_tomador",
            "detalhe": f"Tomador {data.get('razao_social_tomador') or tomador_cnpj or tomador_cpf} válido.",
        })

    for mun_field in ("codigo_municipio_emissora", "codigo_municipio_prestacao", "codigo_municipio_tomador"):
        val = _digits(data.get(mun_field))
        if val and len(val) != 7:
            findings.append({
                "regra": "Código IBGE de Município",
                "status": "Rejeição provável",
                "campo": mun_field,
                "detalhe": f"Código '{data.get(mun_field)}' deve possuir 7 dígitos (padrão IBGE).",
            })

    iss_nac = str(data.get("codigo_tributacao_nacional_iss") or "").strip()
    nbs = str(data.get("codigo_nbs") or "").strip()
    if not iss_nac:
        findings.append({
            "regra": "Tributação Nacional ISS (LC 116 / NBS)",
            "status": "Rejeição provável",
            "campo": "codigo_tributacao_nacional_iss",
            "detalhe": "Obrigatório informar o código de tributação nacional do ISS na DPS.",
        })
    else:
        findings.append({
            "regra": "Tributação Nacional ISS (LC 116 / NBS)",
            "status": "OK",
            "campo": "codigo_tributacao_nacional_iss / codigo_nbs",
            "detalhe": f"Código nacional {iss_nac}" + (f" e NBS {nbs}." if nbs else " (NBS não informado)."),
        })

    try:
        valor_serv = float(str(data.get("valor_servico") or "0").replace(",", "."))
    except ValueError:
        valor_serv = 0.0
    if valor_serv <= 0:
        findings.append({
            "regra": "Valor do Serviço",
            "status": "Rejeição provável",
            "campo": "valor_servico",
            "detalhe": "Valor do serviço deve ser maior que zero.",
        })
    else:
        findings.append({
            "regra": "Valor do Serviço",
            "status": "OK",
            "campo": "valor_servico",
            "detalhe": f"R$ {valor_serv:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
        })

    ibs_cst = str(data.get("ibs_cbs_situacao_tributaria") or "").strip()
    ibs_class = str(data.get("ibs_cbs_classificacao_tributaria") or "").strip()
    if ibs_cst or ibs_class:
        status_ibs = "OK" if (ibs_cst and ibs_class) else "Atenção"
        findings.append({
            "regra": "Reforma Tributária (IBS / CBS)",
            "status": status_ibs,
            "campo": "ibs_cbs_situacao_tributaria / ibs_cbs_classificacao_tributaria",
            "detalhe": (
                f"CST {ibs_cst or '-'} e cClassTrib {ibs_class or '-'} informados; "
                "verifique compatibilidade com o serviço e vigência."
            ),
        })

    pis_cst = str(data.get("situacao_tributaria_pis_cofins") or "").strip()
    if pis_cst:
        findings.append({
            "regra": "PIS / COFINS",
            "status": "OK",
            "campo": "situacao_tributaria_pis_cofins / base_calculo_pis_cofins",
            "detalhe": f"CST {pis_cst} com base R$ {data.get('base_calculo_pis_cofins', '-')}.",
        })

    return findings


def _validate_nfe_rules(data: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if not str(data.get("natureza_operacao") or "").strip():
        findings.append({
            "regra": "Natureza da Operação",
            "status": "Rejeição provável",
            "campo": "natureza_operacao",
            "detalhe": "Campo obrigatório para emissão de NF-e.",
        })
    itens = data.get("itens")
    if not isinstance(itens, list) or not itens:
        findings.append({
            "regra": "Itens da NF-e",
            "status": "Rejeição provável",
            "campo": "itens",
            "detalhe": "A NF-e deve conter ao menos 1 item com NCM, CFOP e CST/CSOSN.",
        })
    else:
        findings.append({
            "regra": "Itens da NF-e",
            "status": "OK",
            "campo": "itens",
            "detalhe": f"{len(itens)} item(ns) informado(s).",
        })
    return findings


def _validate_cte_os_rules(data: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if not data.get("modal"):
        findings.append({
            "regra": "Modal de Transporte (CT-e OS)",
            "status": "Atenção",
            "campo": "modal",
            "detalhe": "Informe o modal (ex.: 01 Rodoviário, 02 Aéreo) conforme padrão CT-e OS.",
        })
    if not data.get("tomador_servico") and not data.get("cnpj_tomador"):
        findings.append({
            "regra": "Tomador do Serviço (CT-e OS)",
            "status": "Rejeição provável",
            "campo": "tomador_servico",
            "detalhe": "Tomador do serviço é obrigatório no CT-e OS (modelo 67).",
        })
    return findings


def _apply_emission_rules(model: str, data: dict[str, Any]) -> list[dict[str, str]]:
    if model == "NFS-e/DPS":
        return _validate_nfse_dps_rules(data)
    if model == "NF-e":
        return _validate_nfe_rules(data)
    if model == "CT-e OS":
        return _validate_cte_os_rules(data)
    return []


def analyze_fiscal_json(
    payload: dict[str, Any] | list[Any],
    *,
    filename: str = "payload_chat.json",
) -> dict[str, Any]:
    """Analisa um JSON fiscal com as regras aplicáveis ao modelo de emissão."""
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
    findings = _apply_emission_rules(model, data)
    alerts = [f for f in findings if f["status"] != "OK"]

    prestador = data.get("cnpj_prestador") or data.get("cnpj_emitente") or "-"
    tomador = data.get("razao_social_tomador") or data.get("nome_destinatario") or "-"
    tomador_doc = data.get("cnpj_tomador") or data.get("cpf_destinatario") or data.get("cnpj_destinatario") or "-"
    valor = data.get("valor_servico") or data.get("valor_total") or "-"
    nbs = data.get("codigo_nbs") or "-"
    iss_nac = data.get("codigo_tributacao_nacional_iss") or "-"
    ibs_cst = data.get("ibs_cbs_situacao_tributaria") or "-"
    ibs_class = data.get("ibs_cbs_classificacao_tributaria") or "-"
    pis_cst = data.get("situacao_tributaria_pis_cofins") or "-"

    if alerts:
        alert_text = "; ".join(f"**{a['campo']}** ({a['detalhe']})" for a in alerts[:3])
        identification = (
            (f" para **{tomador}** (`{tomador_doc}`)" if tomador != "-" else "")
            + (f" no valor de **R$ {valor}**" if valor != "-" else "")
        )
        summary = (
            f"Analisei o JSON de **{model}**{identification} com as regras aplicáveis e encontrei "
            f"**{len(alerts)} ponto(s) de atenção**: {alert_text}."
        )
    else:
        summary = (
            f"Analisei o JSON de **{model}**"
            + (f" para **{tomador}** (`{tomador_doc}`)" if tomador != "-" else "")
            + (f" no valor de **R$ {valor}**" if valor != "-" else "")
            + f": todas as **{len(findings)} regra(s) verificadas** estão consistentes para emissão."
        )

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
                    {"label": f"Regras OK: {len(findings) - len(alerts)}/{len(findings)}", "tone": "success" if not alerts else "warning"},
                    {"label": f"Prestador/Emitente: {prestador}", "tone": "neutral"},
                    {"label": f"NBS: {nbs} | ISS Nac.: {iss_nac}", "tone": "neutral"},
                    {"label": f"IBS/CBS CST {ibs_cst} · cClassTrib {ibs_class}", "tone": "neutral"},
                    {"label": f"PIS/COFINS CST {pis_cst}", "tone": "neutral"},
                ]
            },
        },
    ]
    if findings:
        rich_blocks.append(
            {
                "type": "table",
                "title": f"Regras Aplicáveis — {model}",
                "data": {
                    "columns": [
                        {"key": "regra", "label": "Regra"},
                        {"key": "status", "label": "Status"},
                        {"key": "campo", "label": "Campo"},
                        {"key": "detalhe", "label": "Diagnóstico"},
                    ],
                    "rows": findings,
                },
            }
        )
    rich_blocks.append(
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
        }
    )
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
        "findings": findings,
    }
