from app.data.error_source_importer import parse_nfe_rejections, parse_nfse_rules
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
