from app.data.error_source_importer import (
    CTE_OS_RULES_CSV,
    NFE_RULES_CSV,
    NFE_RULES_XLSX,
    load_official_error_entries,
    parse_detailed_rule_csv,
    parse_nfe_rejections,
    parse_nfe_workbook_rules,
    parse_nfse_rules,
)
from app.agent.tools import ToolContext, _tool_lookup_error_or_faq
from app.error_catalog import lookup_error_code


def test_nfe_csv_keeps_nfce_and_nfe_rules_distinct() -> None:
    entries = {entry["code"]: entry for entry in parse_nfe_rejections()}

    assert entries["126"]["document_model"] == "NFC-e"
    assert entries["127"]["document_model"] == "NF-e"
    assert entries["126"]["source"] == "rejeicoes-nfe.csv"


def test_nfse_workbook_imports_error_rules_without_layout_rows() -> None:
    entries = {entry["code"]: entry for entry in parse_nfse_rules()}

    assert entries["E1200"]["document_model"] == "NFS-e/DPS"
    assert entries["E1260"]["title"] == "O prazo de aceitação da versão do leiaute da NFS-e expirou."
    assert "RN DPS_NFS-e" in entries["E1260"]["source"]
    assert entries["E1570"]["source"].count("RN DPS_NFS-e") == 1


def test_error_lookup_scopes_codes_to_document_model() -> None:
    assert lookup_error_code("539", "NF-e").title.startswith("Duplicidade de NF-e")
    assert lookup_error_code("126", "NFC-e").document_model == "NFC-e"
    assert lookup_error_code("126", "NF-e") is None
    assert lookup_error_code("E1200", "NFS-e/DPS").document_model == "NFS-e/DPS"
    assert lookup_error_code("E1200", "NF-e") is None


def test_chat_lookup_recognizes_nfse_error_codes() -> None:
    outcome = _tool_lookup_error_or_faq(
        {"query": "Como corrigir E1200 da NFS-e?"},
        ToolContext(user_id=1, attachment_ids=[]),
    )

    assert outcome.data["catalog_entry"]["code"] == "E1200"
    assert outcome.data["catalog_entry"]["document_model"] == "NFS-e/DPS"


def test_cte_os_rules_are_model_scoped_and_keep_multiple_rules() -> None:
    entries = parse_detailed_rule_csv(CTE_OS_RULES_CSV)
    certificate_error = next(entry for entry in entries if entry["code"] == "280")
    assert certificate_error["document_model"] == "CT-e OS"

    merged = load_official_error_entries()[("CT-e OS", "678")]
    assert len(merged["rules"]) == 4
    assert lookup_error_code("280", "CT-e OS").document_model == "CT-e OS"
    assert lookup_error_code("280", "NF-e").document_model == "NF-e"
    assert lookup_error_code("280") is None


def test_nfe_csv_and_workbook_preserve_distinct_rules_without_duplicate_imports() -> None:
    csv_entries = parse_detailed_rule_csv(NFE_RULES_CSV)
    workbook_entries = parse_nfe_workbook_rules(NFE_RULES_XLSX)
    assert len(csv_entries) == 743
    assert len(workbook_entries) == 743

    merged = load_official_error_entries()[("NF-e", "1037")]
    assert len(merged["rules"]) == 2
    assert "nfe_erros_x_regras_negocio.csv" in merged["source"]
    assert "nfe_erros_x_regras_negocio.xlsx" in merged["source"]


def test_ambiguous_code_surfaces_all_models_and_diagnostic_uses_catalog() -> None:
    from app.agent.orchestrator import _build_deterministic_reply, _plan_deterministic_tools
    from app.agent.tools import _tool_diagnosticar_rejeicao_sefaz

    ambiguous = _tool_lookup_error_or_faq(
        {"query": "O que significa erro 280?"},
        ToolContext(user_id=1, attachment_ids=[]),
    )
    assert ambiguous.data["catalog_entry"] is None
    models = {entry["document_model"] for entry in ambiguous.data["candidate_entries"]}
    assert {"NF-e", "CT-e OS"}.issubset(models)
    assert ambiguous.llm_context is not None
    assert ambiguous.llm_context["ambiguidade_modelos"] is True
    assert "qual tipo de documento" in ambiguous.summary.lower()

    diag = _tool_diagnosticar_rejeicao_sefaz(
        {"codigo_cstat": "1037", "mensagem_erro": "Rejeição 1037 NF-e Alíquota CBS inválida"},
        ToolContext(user_id=1, attachment_ids=[]),
    )
    assert diag.ok is True
    assert diag.data["modelo_documental"] == "NF-e"
    assert "gCBS/pCBS" in (diag.data["campos_xml_conferir"] or "")
    assert "UB56-10" in diag.data["regra_ids"]
    assert diag.llm_context is not None
    assert diag.llm_context["trust"] == "server_authoritative"

    planned, _ = _plan_deterministic_tools("erro 1037", [], [])
    assert planned == [("lookup_error_or_faq", {"query": "erro 1037"})]

    reply, _ = _build_deterministic_reply("Rejeição 1037", [("diagnosticar_rejeicao_sefaz", diag)])
    assert "**Campos / Tags XML:**" in reply
    assert "**Como corrigir no Cavok" in reply
