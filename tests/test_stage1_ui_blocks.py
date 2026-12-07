from app.accounting import generate_accounting_package
from app.agent.schemas import RichBlock
from app.agent.store import init_chat_db
from app.agent.tools import (
    TOOL_DECLARATIONS,
    _tool_preparar_manifestacao_destinatario,
    _tool_auditar_xml_fiscal,
    _tool_diagnosticar_rejeicao_sefaz,
    ToolContext,
)


def test_rich_blocks_accept_action_confirm_and_file_download():
    confirm = RichBlock(
        type="action_confirm",
        title="Manifestação",
        data={
            "title": "Ciência da Operação",
            "description": "Confirma o envio à SEFAZ.",
            "severity": "danger",
            "confirm_label": "Confirmar",
            "confirm_query": "confirmar manifestação 210210 da chave 123",
            "cancel_label": "Cancelar",
        },
    )
    download = RichBlock(
        type="file_download",
        title="Pacote Contábil",
        data={"file_size": "12 KB", "download_url": "/api/accounting/download/test.zip"},
    )
    assert confirm.type == "action_confirm"
    assert download.type == "file_download"


def test_manifestacao_requires_explicit_confirmation_block():
    outcome = _tool_preparar_manifestacao_destinatario(
        {
            "chave_acesso": "35200114200166000187550010000000011234567890",
            "codigo_evento": "210210",
        },
        ToolContext(user_id=999, attachment_ids=[]),
    )
    block = outcome.rich_blocks[0]
    assert block["type"] == "action_confirm"
    assert block["data"]["severity"] == "danger"
    assert "confirmar manifestação" in block["data"]["confirm_query"]


def test_accounting_and_manifest_tools_are_declared():
    names = {item["name"] for item in TOOL_DECLARATIONS}
    assert {"gerar_pacote_contabil", "preparar_manifestacao_destinatario", "manifestar_nfe"} <= names


def test_accounting_package_with_no_documents_is_a_valid_zip(tmp_path, monkeypatch):
    init_chat_db()
    from app import accounting

    monkeypatch.setattr(accounting, "EXPORT_DIR", tmp_path)
    package = generate_accounting_package(
        user_id=-999,
        data_inicio="2026-12-01",
        data_fim="2026-12-31",
        tipo="todos",
    )
    assert package["documents"] == 0
    assert package["download_url"].endswith(".zip")


def test_audit_xml_sample_returns_alert_and_table():
    outcome = _tool_auditar_xml_fiscal(
        {"sample_id": "nfe_valida"},
        ToolContext(user_id=-999, attachment_ids=[]),
    )
    assert outcome.rich_blocks[0]["type"] == "alert_banner"
    assert any(block["type"] == "table" for block in outcome.rich_blocks)


def test_rejection_diagnostic_maps_known_cstat():
    outcome = _tool_diagnosticar_rejeicao_sefaz(
        {"codigo_cstat": "539", "mensagem_erro": "Duplicidade de NF-e"},
        ToolContext(user_id=-999, attachment_ids=[]),
    )
    assert "539" in outcome.summary
    assert outcome.rich_blocks[0]["type"] == "table"


def test_rich_blocks_accept_alert_banner():
    banner = RichBlock(
        type="alert_banner",
        title="Certificado A1",
        data={
            "severity": "critical",
            "title": "Certificado vencido",
            "description": "Atualize o certificado.",
            "action_query": "Abrir configurações",
        },
    )
    assert banner.type == "alert_banner"


def test_rich_blocks_accept_chart():
    chart = RichBlock(
        type="chart",
        title="Tributos",
        data={
            "chart_type": "bar",
            "labels": ["ICMS", "PIS"],
            "datasets": [{"label": "Valor", "values": [100, 20], "variant": "primary"}],
        },
    )
    assert chart.type == "chart"
