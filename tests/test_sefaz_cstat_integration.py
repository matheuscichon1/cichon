import json
import sqlite3
from io import BytesIO

from openpyxl import Workbook

from app.agent.sefaz_returns import diagnose_return_xml
from app.agent.orchestrator import _plan_xml_root_tools
from app.seeds.seed_sefaz_cstat import seed_sefaz_cstat
from app.workers.collectors import sefaz_cstat_importer as importer


def _db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    seed_sefaz_cstat(connection)
    return connection


def test_xlsx_import_classifies_codes_and_preserves_curated_seed_fields():
    db = _db()
    db.execute(
        """
        UPDATE sefaz_catalogo_cstat
        SET causa_raiz='Causa revisada manualmente',
            como_corrigir='Correção revisada manualmente',
            auto_fixavel=1
        WHERE cstat='539'
        """
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["cStat", "Descrição", "Grupo XML", "Tags XML"])
    sheet.append([100, "Autorizado o uso da NF-e", "infProt", "cStat; xMotivo"])
    sheet.append([539, "Duplicidade com chave diferente", "ide", "cNF; nNF"])
    sheet.append([930, "Rejeição de validação", "IBSCBS", "CST; cClassTrib"])
    stream = BytesIO()
    workbook.save(stream)

    parsed = importer.parse_official_spreadsheet(stream.getvalue(), "mensagens.xlsx")
    importer.upsert_catalog_rows(
        parsed,
        source_hash="a" * 64,
        db=db,
    )

    row = db.execute(
        "SELECT * FROM sefaz_catalogo_cstat WHERE cstat='539'"
    ).fetchone()
    assert row["tipo_retorno"] == "REJEICAO"
    assert row["causa_raiz"] == "Causa revisada manualmente"
    assert row["como_corrigir"] == "Correção revisada manualmente"
    assert row["auto_fixavel"] == 1
    assert json.loads(row["tags_envolvidas"]) == ["cNF", "nNF"]
    assert db.execute(
        "SELECT tipo_retorno FROM sefaz_catalogo_cstat WHERE cstat='100'"
    ).fetchone()["tipo_retorno"] == "AUTORIZACAO"
    assert importer.classify_tipo_retorno("930") == "REJEICAO"
    db.close()


def test_enrichment_uses_batches_of_twenty_and_fills_missing_fields(monkeypatch):
    db = _db()
    for code in range(1200, 1221):
        db.execute(
            """
            INSERT INTO sefaz_catalogo_cstat (
                cstat, mensagem, tipo_retorno, source_hash, atualizado_em
            ) VALUES (?, ?, 'REJEICAO', 'source-hash', 0)
            """,
            (str(code), f"Mensagem {code}"),
        )
    batch_sizes = []

    def fake_llm(batch):
        batch_sizes.append(len(batch))
        return [
            {
                "cstat": item["cstat"],
                "grupo_xml": "IBSCBS",
                "tags_envolvidas": ["CST"],
                "causa_raiz": f"Causa {item['cstat']}",
                "como_corrigir": f"Correção {item['cstat']}",
                "auto_fixavel": False,
            }
            for item in batch
        ]

    monkeypatch.setattr(importer, "_call_llm_batch", fake_llm)
    assert importer.enrich_missing_cstats(db=db) == 21
    assert batch_sizes == [20, 1]
    row = db.execute(
        "SELECT causa_raiz, como_corrigir, grupo_xml FROM sefaz_catalogo_cstat WHERE cstat='1200'"
    ).fetchone()
    assert tuple(row) == ("Causa 1200", "Correção 1200", "IBSCBS")
    db.close()


def test_return_xml_diagnoses_authorized_and_rejected_protocols():
    db = _db()
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <retConsReciNFe xmlns="http://www.portalfiscal.inf.br/nfe">
      <protNFe><infProt>
        <chNFe>11111111111111111111111111111111111111111111</chNFe>
        <dhRecbto>2026-03-01T10:00:00-03:00</dhRecbto>
        <nProt>135260000000001</nProt><cStat>100</cStat>
        <xMotivo>Autorizado o uso da NF-e</xMotivo>
      </infProt></protNFe>
      <protNFe><infProt>
        <chNFe>22222222222222222222222222222222222222222222</chNFe>
        <nProt>135260000000002</nProt><cStat>539</cStat>
        <xMotivo>Duplicidade de NF-e com diferença na chave de acesso</xMotivo>
      </infProt></protNFe>
      <protNFe><infProt>
        <chNFe>33333333333333333333333333333333333333333333</chNFe>
        <nProt>135260000000003</nProt><cStat>930</cStat>
        <xMotivo>Rejeição: grupo de tributação informado indevidamente</xMotivo>
      </infProt></protNFe>
    </retConsReciNFe>""".encode("utf-8")

    result = diagnose_return_xml(xml, db=db)
    context = result["llm_context"]
    blocks = result["ui_blocks"]
    rows = blocks[1]["data"]["rows"]

    assert [item["cstat"] for item in context["cstats_retornados"]] == ["100", "539", "930"]
    assert len(context["chaves_analisadas"]) == 3
    assert len(rows) == 3
    assert blocks[0]["severity"] == "danger"
    assert {block["title"] for block in blocks if block["type"] == "detail_card"} == {
        "Rejeição/denegação 539",
        "Rejeição/denegação 930",
    }
    db.close()


def test_chat_preflight_routes_return_and_invoice_roots_before_llm():
    return_xml = (
        "<retConsReciNFe><protNFe><infProt><cStat>100</cStat>"
        "<xMotivo>Autorizado</xMotivo></infProt></protNFe></retConsReciNFe>"
    )
    invoice_xml = "<NFe><infNFe /></NFe>"

    return_plan = _plan_xml_root_tools(f"Analise este retorno: {return_xml}", [])
    invoice_plan = _plan_xml_root_tools(invoice_xml, [])

    assert return_plan == [("diagnosticar_retorno_sefaz", {"xml_content": return_xml})]
    assert invoice_plan == [("auditar_xml_fiscal", {"xml_content": invoice_xml})]
