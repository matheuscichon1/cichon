from fastapi.testclient import TestClient

from app.agent.orchestrator import _build_deterministic_reply
from app.agent.tools import ToolContext, _tool_diagnosticar_rejeicao_sefaz, _tool_lookup_error_or_faq
from app.data.cavok_dictionary import load_cavok_dictionary
from app.data.error_cavok_crossref import _TOPIC_RULES, _cavok_index, crossref_error_to_cavok
from app.data.error_source_importer import load_official_error_entries
from app.error_catalog import lookup_error_code
from app.main import app


def test_all_crossref_topic_targets_exist_in_cavok_txt_dictionary() -> None:
    field_index, _ = _cavok_index()
    catalog = load_cavok_dictionary()
    assert catalog["route_count"] == 13
    for rule in _TOPIC_RULES:
        for spec in rule.targets:
            for field_name in spec.fields:
                assert (spec.route, spec.table, field_name) in field_index, (
                    f"Missing dictionary target in rule {rule.id}: {(spec.route, spec.table, field_name)}"
                )


def test_official_error_entries_are_enriched_with_verified_cavok_mappings() -> None:
    field_index, _ = _cavok_index()
    entries = load_official_error_entries()
    assert len(entries) >= 2000
    for (model, code), entry in entries.items():
        xref = entry.get("cavok_crossref")
        assert xref is not None, f"Missing cavok_crossref for {(model, code)}"
        assert xref["coverage"] in {
            "mapeado_exato",
            "mapeado_parcial_ou_tecnico",
            "sem_rota_no_txt",
        }
        for mapping in xref["mappings"]:
            for field in mapping["fields"]:
                assert (mapping["route"], mapping["table"], field["field"]) in field_index


def test_crossref_maps_nfe_cteos_nfse_and_flags_nfce_gap() -> None:
    nfe_entry = lookup_error_code("1037", "NF-e")
    assert nfe_entry is not None
    assert nfe_entry.cavok_crossref is not None
    assert "/cvk/contabil/tabela2/" in nfe_entry.cavok_crossref["routes"]
    assert "/cvk/contabil/nfe/" in nfe_entry.cavok_crossref["routes"]

    cteos_entry = lookup_error_code("280", "CT-e OS")
    assert cteos_entry is not None
    assert cteos_entry.cavok_crossref is not None
    assert "/cvk/config/sede/" in cteos_entry.cavok_crossref["routes"]
    assert "/cvk/contabil/cteos/" in cteos_entry.cavok_crossref["routes"]

    nfse_entry = lookup_error_code("E1301", "NFS-e/DPS")
    assert nfse_entry is not None
    assert nfse_entry.cavok_crossref is not None
    assert "/cvk/contabil/nfsenacional/" in nfse_entry.cavok_crossref["routes"]
    assert nfse_entry.rules and nfse_entry.rules[0].get("xml_field") == "cLocIncid"

    nfce_entry = lookup_error_code("126", "NFC-e")
    assert nfce_entry is not None
    assert nfce_entry.cavok_crossref is not None
    assert nfce_entry.cavok_crossref["coverage"] == "sem_rota_no_txt"
    assert any("NFC-e" in note for note in nfce_entry.cavok_crossref["gap_notes"])


def test_crossref_surfaces_in_api_tools_and_reply() -> None:
    client = TestClient(app)
    resp = client.get("/api/errors/1037", params={"document_model": "NF-e"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "/cvk/contabil/tabela2/" in payload["cavok_crossref"]["routes"]

    diag = _tool_diagnosticar_rejeicao_sefaz(
        {"codigo_cstat": "1037", "mensagem_erro": "Rejeição 1037 NF-e Alíquota CBS inválida"},
        ToolContext(user_id=1, attachment_ids=[]),
    )
    assert "/cvk/contabil/tabela2/" in (diag.data.get("cavok_rotas") or "")
    assert "cbs_aliquota" in (diag.data.get("cavok_campos") or "")

    lookup = _tool_lookup_error_or_faq(
        {"query": "E1301 NFS-e"},
        ToolContext(user_id=1, attachment_ids=[]),
    )
    assert "/cvk/contabil/nfsenacional/" in (lookup.data["catalog_summary"].get("cavok_rotas") or "")

    reply, _ = _build_deterministic_reply("Rejeição 1037", [("diagnosticar_rejeicao_sefaz", diag)])
    assert "**Rotas / Campos CAVOK (TXT):**" in reply


def test_crossref_direct_helper_handles_import_and_fuel() -> None:
    fuel = crossref_error_to_cavok(
        document_model="NF-e",
        title="CFOP combustível sem grupo combustível",
        category="Combustiveis e ICMS monofasico",
        fields_to_check="NCM, ANP, grupo comb, ICMS monofásico",
    )
    assert "/cvk/contabil/tabela2/" in fuel["routes"]
    assert any("combustivel_codigo_anp" in item for item in fuel["formatted_fields"])
