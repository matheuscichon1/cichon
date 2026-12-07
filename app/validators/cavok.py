"""Format validation for CAVOK fiscal fields documented by the local dictionary."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from app.data.cavok_dictionary import load_cavok_dictionary
from app.validators.common import (
    VALID_ICMS_CSOSN,
    VALID_ICMS_CST,
    VALID_IPI_CST,
    VALID_PIS_COFINS_CST,
    VALID_UFS,
    calculate_nfe_key_dv,
    digits_only,
    is_valid_cnpj,
    is_valid_cpf,
)

LC116_ITEM = re.compile(r"^\d{1,2}\.\d{2}$")


def _validate_profile(profile: str, value: Any) -> str | None:
    if profile in {"decimal_amount", "decimal_rate", "percentage_decimal"}:
        if isinstance(value, (bool, float)):
            return "Use texto decimal para preservar precisão; números float não são aceitos."
        try:
            parsed = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, AttributeError):
            return "Informe um valor decimal válido."
        if not parsed.is_finite():
            return "O valor decimal deve ser finito."
        if profile in {"decimal_rate", "percentage_decimal"} and parsed < 0:
            return "Alíquotas e percentuais não podem ser negativos."
        if profile == "percentage_decimal" and parsed > 100:
            return "Percentuais devem estar entre 0 e 100."
        return None

    text = str(value).strip()
    digits = digits_only(text)
    if profile == "ncm_8_digits" and len(digits) != 8:
        return "NCM deve conter exatamente 8 dígitos."
    if profile == "cest_7_digits" and len(digits) != 7:
        return "CEST deve conter exatamente 7 dígitos."
    if profile == "cfop_4_digits" and not re.fullmatch(r"\d{4}", text):
        return "CFOP deve conter exatamente 4 dígitos."
    if profile == "cnpj_14_digits" and not is_valid_cnpj(text):
        return "CNPJ inválido (formato ou dígitos verificadores)."
    if profile == "cpf_11_digits" and not is_valid_cpf(text):
        return "CPF inválido (formato ou dígitos verificadores)."
    if profile == "cpf_or_cnpj" and not (is_valid_cpf(text) or is_valid_cnpj(text)):
        return "Informe um CPF ou CNPJ válido."
    if profile == "uf_code" and text.upper() not in VALID_UFS:
        return "Informe uma UF brasileira válida."
    if profile == "ibge_municipality_7_digits" and len(digits) != 7:
        return "Código IBGE municipal deve conter exatamente 7 dígitos."
    if profile == "cnae_7_digits" and len(digits) != 7:
        return "CNAE deve conter exatamente 7 dígitos."
    if profile == "lc116_service_item" and not LC116_ITEM.fullmatch(text):
        return "Item da lista de serviços deve usar o formato da LC 116, por exemplo 01.01."
    if profile == "cclasstrib_6_digits" and not re.fullmatch(r"\d{6}", text):
        return "cClassTrib deve conter exatamente 6 dígitos."
    if profile == "ibs_cbs_cst_3_digits" and not re.fullmatch(r"\d{3}", text):
        return "CST de IBS/CBS deve conter exatamente 3 dígitos."
    if profile == "pis_cofins_cst" and text not in VALID_PIS_COFINS_CST:
        return "CST de PIS/COFINS não consta no conjunto fiscal carregado."
    if profile == "icms_cst_or_csosn" and text not in VALID_ICMS_CST | VALID_ICMS_CSOSN:
        return "CST/CSOSN de ICMS não consta no conjunto fiscal carregado."
    if profile == "ipi_cst" and text not in VALID_IPI_CST:
        return "CST de IPI não consta no conjunto fiscal carregado."
    if profile == "nfe_access_key_44":
        if not re.fullmatch(r"\d{44}", text):
            return "Chave de acesso deve conter exatamente 44 dígitos."
        if calculate_nfe_key_dv(text[:43]) != text[-1]:
            return "Dígito verificador da chave de acesso é inválido."
    return None


def validate_cavok_values(route: str, values: dict[str, Any]) -> dict[str, Any]:
    """Validate known fiscal formats while treating undocumented types as opaque."""
    catalog = load_cavok_dictionary()
    route_entry = next(
        (item for item in catalog["routes"] if item["path"] == route.rstrip("/") + "/"),
        None,
    )
    if route_entry is None:
        return {
            "valid": False,
            "errors": [{"field": None, "code": "UNKNOWN_ROUTE", "message": "Rota CAVOK não encontrada no dicionário."}],
            "fiscal_references": [],
        }

    profiles: dict[str, set[str]] = {}
    references: set[str] = set()
    known_fields: set[str] = set()
    for table in route_entry["tables"]:
        for field in table["fields"]:
            known_fields.add(field["name"])
            profile = field.get("validation_profile")
            if profile:
                profiles.setdefault(field["name"], set()).add(profile)
            references.update(field.get("fiscal_references", []))

    errors: list[dict[str, str]] = []
    for name, value in values.items():
        if name not in known_fields:
            errors.append(
                {"field": name, "code": "UNKNOWN_FIELD", "message": "Campo não encontrado nesta rota CAVOK."}
            )
            continue
        if value is None or value == "":
            continue
        field_profiles = profiles.get(name, set())
        if len(field_profiles) > 1:
            errors.append(
                {
                    "field": name,
                    "code": "AMBIGUOUS_FIELD_CONTEXT",
                    "message": "Este nome aparece em tabelas relacionadas com regras de validação diferentes.",
                }
            )
            continue
        for profile in field_profiles:
            message = _validate_profile(profile, value)
            if message:
                errors.append({"field": name, "code": profile.upper(), "message": message})
                break

    return {
        "valid": not errors,
        "route": route_entry["path"],
        "errors": errors,
        "fiscal_references": sorted(references),
    }
