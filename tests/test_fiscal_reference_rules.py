from datetime import date
from decimal import Decimal

from app.agent.tools import ToolContext, execute_tool
from app.data.fiscal_references import (
    get_iss_reference,
    get_mva_reference,
    resolve_difal,
    resolve_interstate_icms,
)
from app.validators.common import quantize_money


def test_federal_interstate_icms_matrix_and_internal_rate_gap():
    assert resolve_interstate_icms("SP", "BA")["rate_pct"] == "7.00"
    assert resolve_interstate_icms("MG", "ES")["rate_pct"] == "7.00"
    assert resolve_interstate_icms("SP", "PR")["rate_pct"] == "12.00"
    imported = resolve_interstate_icms("SP", "RJ", imported_qualifying_goods=True)
    assert imported["rate_pct"] == "4.00"
    assert imported["source"] == "Resolução do Senado Federal nº 13/2012, art. 1º"
    assert imported["warning"]

    internal = resolve_interstate_icms("SP", "SP")
    assert internal["status"] == "pendente_legislacao_local"
    assert internal["rate_pct"] is None


def test_difal_applicability_and_missing_destination_rate():
    applicable = resolve_difal(
        "SP",
        "BA",
        final_consumer=True,
        recipient_is_icms_taxpayer=False,
        as_of=date(2026, 12, 4),
    )
    assert applicable["difal_applicable"] is True
    assert applicable["status"] == "pendente_legislacao_local"
    assert applicable["interstate_rate_pct"] == "7.00"
    assert applicable["destination_internal_rate_pct"] is None
    assert "Lei Complementar nº 190/2022" in applicable["source"]

    contributor = resolve_difal(
        "SP",
        "BA",
        final_consumer=True,
        recipient_is_icms_taxpayer=True,
    )
    assert contributor["status"] == "nao_aplicavel"

    incomplete = resolve_difal(
        "SP",
        "BA",
        final_consumer=None,
        recipient_is_icms_taxpayer=None,
    )
    assert incomplete["status"] == "dados_insuficientes"
    assert incomplete["difal_applicable"] is None


def test_mva_and_iss_without_local_records_are_never_assumed_zero():
    mva = get_mva_reference(ncm="22030000", origin_uf="SP", destination_uf="RJ")
    assert mva["status"] == "pendente_legislacao_local"
    assert mva["records"] == []

    iss = get_iss_reference(municipality_code="3550308", service_code="01.01")
    assert iss["status"] == "pendente_legislacao_local"
    assert iss["federal_fallback"]["minimum_rate_pct"] == "2.00"
    assert iss["federal_fallback"]["maximum_rate_pct"] == "5.00"
    assert iss["services"][0]["municipal_rate_pct"] is None
    assert iss["services"][0]["withholding_status"] == "pendente_legislacao_local"


def test_tax_rounding_uses_decimal_half_up():
    assert quantize_money(Decimal("1.005")) == Decimal("1.01")
    assert quantize_money(Decimal("0.004")) == Decimal("0.00")


def test_ai_reference_tool_exposes_rule_validity_and_pending_warning():
    outcome = execute_tool(
        "lookup_fiscal_reference",
        {"dataset": "icms", "origin_uf": "SP", "destination_uf": "BA"},
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert outcome.ok is True
    assert "7.00%" in outcome.summary
    assert "1989-05-01" in outcome.summary
    assert "Resolução do Senado Federal nº 22/1989" in outcome.summary

    pending = execute_tool(
        "lookup_fiscal_reference",
        {
            "dataset": "iss",
            "municipality_code": "3550308",
            "service_code": "01.01",
        },
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert pending.ok is True
    assert "pendente_legislacao_local" in pending.summary
    assert "2% a 5%" in pending.summary
    assert "não foi assumida alíquota nem retenção" in pending.summary.lower()


def test_ai_reference_tool_rejects_missing_or_invalid_query_fields():
    missing_uf = execute_tool(
        "lookup_fiscal_reference",
        {"dataset": "icms", "origin_uf": "SP"},
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert missing_uf.ok is False
    assert missing_uf.data["error"] == "MISSING_UF"

    invalid_mva = execute_tool(
        "lookup_fiscal_reference",
        {"dataset": "mva", "ncm": "1234", "origin_uf": "SP", "destination_uf": "RJ"},
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert invalid_mva.ok is False
    assert invalid_mva.data["error"] == "INVALID_PRODUCT_CODE"

    invalid_iss = execute_tool(
        "lookup_fiscal_reference",
        {"dataset": "iss", "municipality_code": "123", "service_code": "1.1"},
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert invalid_iss.ok is False
    assert invalid_iss.data["error"] == "INVALID_ISS_QUERY"
