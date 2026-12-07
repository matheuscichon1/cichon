from app.agent.fiscal_audit import audit_invoice_xml
from app.storage import get_conn, init_app_db


def _xml(
    *,
    v_cbs: str = "0.91",
    v_ibs_uf: str = "0.05",
    total_cbs: str = "0.91",
) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<NFe xmlns="http://www.portalfiscal.inf.br/nfe">
  <infNFe>
    <ide><dhEmi>2026-03-01T10:00:00-03:00</dhEmi></ide>
    <det nItem="1">
      <prod>
        <vProd>100.00</vProd>
        <vFrete>1.00</vFrete>
        <vSeg>0.00</vSeg>
        <vOutro>0.00</vOutro>
        <vDesc>0.00</vDesc>
      </prod>
      <imposto>
        <IBSCBS>
          <CST>000</CST>
          <cClassTrib>000001</cClassTrib>
          <gIBSCBS>
            <vBC>101.00</vBC>
            <gIBSUF>
              <pIBSUF>0.05</pIBSUF>
              <vIBSUF>{v_ibs_uf}</vIBSUF>
            </gIBSUF>
            <gIBSMun>
              <pIBSMun>0.05</pIBSMun>
              <vIBSMun>0.05</vIBSMun>
            </gIBSMun>
            <vIBS>0.10</vIBS>
            <gCBS>
              <pCBS>0.90</pCBS>
              <vCBS>{v_cbs}</vCBS>
            </gCBS>
          </gIBSCBS>
        </IBSCBS>
      </imposto>
    </det>
    <total>
      <IBSCBSTot>
        <vBCIBSCBS>101.00</vBCIBSCBS>
        <gIBS><vIBS>0.10</vIBS></gIBS>
        <gCBS><vCBS>{total_cbs}</vCBS></gCBS>
      </IBSCBSTot>
    </total>
  </infNFe>
</NFe>"""


def test_audit_accepts_compliant_2026_test_rates():
    response = audit_invoice_xml(_xml())
    assert set(response) == {"llm_context", "ui_blocks"}
    assert response["llm_context"]["apontamentos"] == []
    assert response["ui_blocks"] == [
        {
            "type": "alert_banner",
            "severity": "info",
            "title": "XML conforme",
            "description": "XML em conformidade com as regras de IBS/CBS/IS da NT 2026.008.",
        }
    ]


def test_audit_detects_item_cbs_and_ibs_calculation_errors():
    response = audit_invoice_xml(_xml(v_cbs="0.70", v_ibs_uf="0.20"))
    findings = response["llm_context"]["apontamentos"]
    tags = {finding["tag"] for finding in findings}
    assert "IBSCBS/gIBSCBS/gCBS/vCBS" in tags
    assert "IBSCBS/gIBSCBS/gIBSUF/vIBSUF" in tags
    assert all(
        finding["item"] in {"1", "TOTAL"}
        for finding in findings
    )


def test_audit_detects_ibscbs_totalizer_divergence():
    response = audit_invoice_xml(_xml(total_cbs="1.00"))
    finding = next(
        row
        for row in response["llm_context"]["apontamentos"]
        if row["tag"] == "total/IBSCBSTot/gCBS/vCBS"
    )
    assert finding["item"] == "TOTAL"
    assert finding["encontrado"] == "1.00"
    assert finding["esperado"] == "0.91"


def test_rtc_classification_table_is_migrated_and_seeded():
    init_app_db()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT cst, c_class_trib FROM rtc_classificacao_tributaria"
        ).fetchall()
    seeded = {(row["cst"], row["c_class_trib"]) for row in rows}
    assert {("000", "000001"), ("200", "200034"), ("510", "510001"), ("400", "400001"), ("410", "410001"), ("620", "620001")} <= seeded


def test_audit_accepts_xml_file_path(tmp_path):
    xml_path = tmp_path / "nota.xml"
    xml_path.write_text(_xml(), encoding="utf-8")
    response = audit_invoice_xml(str(xml_path))
    assert response["llm_context"]["apontamentos"] == []


def test_audit_blocks_external_entities():
    xml = """<!DOCTYPE x [<!ENTITY file SYSTEM "file:///etc/passwd">]>
    <NFe><infNFe><det nItem="1"><prod><vProd>&file;</vProd></prod></det></infNFe></NFe>"""
    response = audit_invoice_xml(xml)
    assert "root:" not in str(response)
    assert set(response) == {"llm_context", "ui_blocks"}
