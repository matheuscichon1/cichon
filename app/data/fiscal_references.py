"""Loadable, auditable fiscal reference seeds with explicit local-law gaps."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import re
from typing import Any

from app.data.fiscal_tables import NFSE_SERVICE_CODES

DATA_DIR = Path(__file__).resolve().parent
UF_REGION = {
    **{uf: "N" for uf in ("AC", "AP", "AM", "PA", "RO", "RR", "TO")},
    **{uf: "NE" for uf in ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE")},
    **{uf: "CO" for uf in ("DF", "GO", "MT", "MS")},
    **{uf: "SE" for uf in ("ES", "MG", "RJ", "SP")},
    **{uf: "S" for uf in ("PR", "RS", "SC")},
}
UF_CODES = set(UF_REGION)


def _read_seed(filename: str) -> dict[str, Any]:
    path = DATA_DIR / filename
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def get_icms_reference(uf: str | None = None) -> dict[str, Any]:
    reference = _read_seed("icms_reference.json")
    if uf:
        normalized_uf = uf.strip().upper()
        reference["uf_rates"] = [row for row in reference["uf_rates"] if row["uf"] == normalized_uf]
    return reference


def resolve_interstate_icms(
    origin_uf: str,
    destination_uf: str,
    *,
    imported_qualifying_goods: bool = False,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Resolve the general federal interstate rate, never assuming local rates."""
    origin = (origin_uf or "").strip().upper()
    destination = (destination_uf or "").strip().upper()
    if origin not in UF_CODES or destination not in UF_CODES:
        return {
            "status": "dados_invalidos",
            "rate_pct": None,
            "source": None,
            "effective_from": None,
            "effective_to": None,
            "warning": "Informe UFs brasileiras válidas para consultar a regra interestadual.",
        }
    if origin == destination:
        local_rate = _active_uf_rate(origin, as_of or date.today())
        if local_rate and local_rate.get("internal_rate_pct"):
            return {
                "status": local_rate["status"],
                "rate_pct": local_rate["internal_rate_pct"],
                "rule_id": f"icms-internal-{origin}",
                "source": local_rate["source"],
                "effective_from": local_rate["effective_from"],
                "effective_to": local_rate["effective_to"],
                "warning": None,
            }
        return {
            "status": "pendente_legislacao_local",
            "rate_pct": None,
            "source": "Legislação estadual vigente (RICMS e normas complementares)",
            "effective_from": None,
            "effective_to": None,
            "warning": f"Operação interna em {origin}; a alíquota estadual específica não foi carregada.",
        }

    reference = get_icms_reference()
    rules = {rule["id"]: rule for rule in reference["federal_interstate_rules"]}
    if imported_qualifying_goods:
        rule = rules["senate-13-2012-4-percent-imported-goods"]
    elif origin in {"RS", "SC", "PR", "SP", "RJ", "MG"} and (
        UF_REGION[destination] in {"N", "NE", "CO"} or destination == "ES"
    ):
        rule = rules["senate-22-1989-7-percent-regions"]
    else:
        rule = rules["senate-22-1989-12-percent-general"]
    reference_date = as_of or date.today()
    if reference_date < date.fromisoformat(rule["effective_from"]):
        return {
            "status": "regra_fora_da_vigencia",
            "rate_pct": None,
            "rule_id": rule["id"],
            "source": rule["source"],
            "effective_from": rule["effective_from"],
            "effective_to": None,
            "warning": f"A regra selecionada ainda não estava vigente em {reference_date.isoformat()}.",
        }
    return {
        "status": rule["status"],
        "rate_pct": rule["rate_pct"],
        "rule_id": rule["id"],
        "source": rule["source"],
        "effective_from": rule["effective_from"],
        "effective_to": None,
        "condition": rule.get("condition"),
        "warning": (
            "Confirme o enquadramento do bem e as exceções da Resolução nº 13/2012; "
            "a ferramenta não verifica conteúdo de importação nem exceções do produto."
            if imported_qualifying_goods
            else None
        ),
    }


def resolve_difal(
    origin_uf: str,
    destination_uf: str,
    *,
    final_consumer: bool | None,
    recipient_is_icms_taxpayer: bool | None,
    imported_qualifying_goods: bool = False,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Determine DIFAL applicability and disclose when destination rates are unavailable."""
    origin = (origin_uf or "").strip().upper()
    destination = (destination_uf or "").strip().upper()
    if origin not in UF_CODES or destination not in UF_CODES:
        return {
            "status": "dados_invalidos",
            "difal_applicable": None,
            "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
            "warning": "Informe UFs brasileiras válidas; não foi possível avaliar o DIFAL.",
        }
    if origin == destination:
        applicable = False
    elif final_consumer is None or recipient_is_icms_taxpayer is None:
        return {
            "status": "dados_insuficientes",
            "difal_applicable": None,
            "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
            "warning": "Informe se o destinatário é consumidor final e contribuinte do ICMS.",
        }
    else:
        applicable = final_consumer and not recipient_is_icms_taxpayer

    if not applicable:
        return {
            "status": "nao_aplicavel",
            "difal_applicable": False,
            "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
            "effective_from": "2022-04-05",
            "warning": None,
        }

    reference_date = as_of or date.today()
    difal_effective_from = date(2022, 4, 5)
    if reference_date < difal_effective_from:
        return {
            "status": "fora_da_vigencia_declarada",
            "difal_applicable": True,
            "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
            "effective_from": difal_effective_from.isoformat(),
            "warning": (
                "A regra de DIFAL para não contribuinte não está vigente na data consultada; "
                "eventual regime anterior exige análise própria."
            ),
        }

    local_rate = _active_uf_rate(destination, reference_date)
    interstate = resolve_interstate_icms(
        origin,
        destination,
        imported_qualifying_goods=imported_qualifying_goods,
        as_of=as_of,
    )
    if not local_rate or not local_rate.get("internal_rate_pct"):
        return {
            "status": "pendente_legislacao_local",
            "difal_applicable": True,
            "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
            "effective_from": "2022-04-05",
            "destination_internal_rate_pct": None,
            "interstate_rate_pct": interstate.get("rate_pct"),
            "warning": (
                f"O DIFAL é aplicável em tese, mas a alíquota interna de {destination} está pendente. "
                "Não foi calculado valor nem percentual de diferença."
            ),
        }
    return {
        "status": "dados_para_calculo_disponiveis",
        "difal_applicable": True,
        "source": "EC nº 87/2015 e Lei Complementar nº 190/2022",
        "effective_from": "2022-04-05",
        "destination_internal_rate_pct": local_rate["internal_rate_pct"],
        "destination_rate_effective_from": local_rate["effective_from"],
        "destination_rate_effective_to": local_rate["effective_to"],
        "interstate_rate_pct": interstate.get("rate_pct"),
        "warning": "O valor do DIFAL depende da base e das regras de cálculo da operação/documento; não calculado por esta consulta.",
    }


def _active_uf_rate(uf: str, as_of: date) -> dict[str, Any] | None:
    for row in get_icms_reference(uf)["uf_rates"]:
        starts = date.fromisoformat(row["effective_from"]) if row.get("effective_from") else None
        ends = date.fromisoformat(row["effective_to"]) if row.get("effective_to") else None
        if (starts is None or starts <= as_of) and (ends is None or ends >= as_of):
            return row
    return None


def get_mva_reference(
    *,
    ncm: str | None = None,
    cest: str | None = None,
    origin_uf: str | None = None,
    destination_uf: str | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    reference = _read_seed("mva_reference.json")
    as_of = as_of or date.today()
    filters = {
        "ncm": re_digits(ncm) if ncm else None,
        "cest": re_digits(cest) if cest else None,
        "origin_uf": origin_uf.strip().upper() if origin_uf else None,
        "destination_uf": destination_uf.strip().upper() if destination_uf else None,
    }
    reference["records"] = [
        row for row in reference["records"]
        if all(value is None or row.get(key) == value for key, value in filters.items())
        and (
            date.fromisoformat(row["effective_from"]) <= as_of
            and (not row.get("effective_to") or date.fromisoformat(row["effective_to"]) >= as_of)
        )
    ]
    reference["status"] = (
        "importado_pendente_conferencia" if reference["records"] else "pendente_legislacao_local"
    )
    return reference


def get_iss_reference(
    *,
    municipality_code: str | None = None,
    service_code: str | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    reference = _read_seed("iss_municipal_reference.json")
    as_of = as_of or date.today()
    municipality = re_digits(municipality_code) if municipality_code else None
    service = service_code.strip() if service_code else None
    reference["records"] = [
        row for row in reference["records"]
        if (municipality is None or row["municipality_code"] == municipality)
        and (service is None or row["service_code"] == service)
        and (
            date.fromisoformat(row["effective_from"]) <= as_of
            and (not row.get("effective_to") or date.fromisoformat(row["effective_to"]) >= as_of)
        )
    ]
    reference["status"] = (
        "importado_pendente_conferencia" if reference["records"] else "pendente_legislacao_local"
    )
    reference["service_catalog_coverage"] = "parcial: códigos já existentes no catálogo do projeto; não substitui a lista integral da LC 116/2003"
    reference["services"] = [
        {
            **item,
            "federal_rate_floor_pct": "2.00",
            "federal_rate_ceiling_pct": "5.00",
            "municipal_rate_pct": None,
            "withholding_status": "pendente_legislacao_local",
            "status": "pendente_legislacao_local",
            "source": f"Lei Complementar nº 116/2003, item {item['code']} (validar legislação municipal vigente)",
        }
        for item in NFSE_SERVICE_CODES
        if service is None or item["code"] == service
    ]
    return reference


def re_digits(value: str) -> str:
    return re.sub(r"\D", "", value)
