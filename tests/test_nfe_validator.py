"""Testes das regras de validação estrutural, XSD, fiscal e matemática de NF-e/NFC-e."""

from app.samples import NFE_WITH_ERRORS_XML, VALID_NFE_XML
from app.validators import review_invoice_xml


def test_valid_nfe_is_approved():
    report = review_invoice_xml(VALID_NFE_XML.encode("utf-8"), filename="valida.xml")

    assert report.document_type == "nfe"
    assert report.status == "aprovada"
    assert report.counts == {"critico": 0, "alerta": 0, "info": 0}
    assert report.issues == []
    assert report.summary.number == "123"
    assert report.summary.total_value == "300.00"


def test_nfe_with_errors_detects_key_cfop_crt_ncm_and_totals():
    report = review_invoice_xml(NFE_WITH_ERRORS_XML.encode("utf-8"), filename="erros.xml")

    assert report.document_type == "nfe"
    assert report.status == "reprovada"
    codes = {issue.code for issue in report.issues}

    assert "NFE_SEM_PROTOCOLO" in codes
    assert "NFE_AMBIENTE_HOMOLOGACAO" in codes
    assert "NFE_CHAVE_DV_INVALIDO" in codes
    assert "CNPJ_DESTINATÁRIO_INVALIDO" in codes
    assert "ITEM_NCM_FORMATO_INVALIDO" in codes
    assert "ITEM_CFOP_INTERESTADUAL_DIVERGENTE" in codes
    assert "ITEM_CRT_NORMAL_COM_CSOSN" in codes
    assert "ITEM_CALC_VPROD_DIVERGENTE" in codes
    assert "TOTAL_VPROD_DIVERGENTE" in codes
    assert "TOTAL_VNF_DIVERGENTE" in codes


def test_malformed_xml_returns_syntax_error():
    report = review_invoice_xml(b"<NFe><infNFe></NFe>", filename="quebrada.xml")

    assert report.status == "reprovada"
    assert report.document_type == "desconhecido"
    assert [i.code for i in report.issues] == ["XML_SINTAXE_INVALIDA"]


def test_unrecognized_xml_returns_document_error():
    report = review_invoice_xml(b"<contrato><valor>100</valor></contrato>", filename="outro.xml")

    assert report.status == "reprovada"
    assert report.document_type == "desconhecido"
    assert [i.code for i in report.issues] == ["DOCUMENTO_NAO_RECONHECIDO"]


def test_nfce_without_dest_is_allowed():
    nfce_xml = (
        VALID_NFE_XML.replace("<mod>55</mod>", "<mod>65</mod>")
        .replace(
            "35261111222333000181550010000001231123456787",
            "35261111222333000181650010000001231123456780",
        )
        .replace(
            """      <dest>
        <CNPJ>45997418000153</CNPJ>
        <xNome>CLIENTE MODELO S/A</xNome>
        <enderDest>
          <UF>SP</UF>
        </enderDest>
      </dest>\n""",
            "",
        )
    )
    report = review_invoice_xml(nfce_xml.encode("utf-8"), filename="nfce.xml")

    assert report.document_type == "nfce"
    assert report.status == "aprovada"
    assert report.issues == []


def test_xsd_validation_reports_schema_violations():
    minimal_xsd = b"""<?xml version="1.0" encoding="UTF-8"?>
    <xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
               targetNamespace="http://www.portalfiscal.inf.br/nfe"
               elementFormDefault="qualified">
      <xs:element name="nfeProc">
        <xs:complexType>
          <xs:sequence>
            <xs:element name="CampoObrigatorioInexistente" type="xs:string"/>
          </xs:sequence>
        </xs:complexType>
      </xs:element>
    </xs:schema>"""

    report = review_invoice_xml(
        VALID_NFE_XML.encode("utf-8"),
        filename="valida.xml",
        xsd_bytes=minimal_xsd,
    )

    assert report.status == "reprovada"
    assert any(issue.code == "XSD_VIOLATION" for issue in report.issues)
