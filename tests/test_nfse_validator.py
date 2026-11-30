"""Testes das regras de validação de NFS-e."""

from app.samples import NFSE_WITH_ERRORS_XML
from app.validators import review_invoice_xml

VALID_NFSE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<CompNfse xmlns="http://www.abrasf.org.br/nfse.xsd">
  <Nfse>
    <InfNfse>
      <Numero>500</Numero>
      <CodigoVerificacao>XYZ987</CodigoVerificacao>
      <DataEmissao>2026-11-30T11:00:00</DataEmissao>
      <ValoresNfse>
        <BaseCalculo>1000.00</BaseCalculo>
        <Aliquota>5.00</Aliquota>
        <ValorIss>50.00</ValorIss>
        <ValorLiquidoNfse>950.00</ValorLiquidoNfse>
      </ValoresNfse>
      <PrestadorServico>
        <IdentificacaoPrestador>
          <Cnpj>11222333000181</Cnpj>
        </IdentificacaoPrestador>
        <RazaoSocial>CONSULTORIA LTDA</RazaoSocial>
      </PrestadorServico>
      <TomadorServico>
        <IdentificacaoTomador>
          <CpfCnpj><Cnpj>45997418000153</Cnpj></CpfCnpj>
        </IdentificacaoTomador>
        <RazaoSocial>TOMADOR S/A</RazaoSocial>
      </TomadorServico>
      <Servico>
        <Valores>
          <ValorServicos>1000.00</ValorServicos>
          <ValorIss>50.00</ValorIss>
          <IssRetido>1</IssRetido>
          <ValorIssRetido>50.00</ValorIssRetido>
          <ValorLiquidoNfse>950.00</ValorLiquidoNfse>
        </Valores>
        <ItemListaServico>01.07</ItemListaServico>
        <Discriminacao>Desenvolvimento de software</Discriminacao>
      </Servico>
    </InfNfse>
  </Nfse>
</CompNfse>
"""


def test_valid_nfse_is_approved():
    report = review_invoice_xml(VALID_NFSE_XML.encode("utf-8"), filename="nfse_ok.xml")

    assert report.document_type == "nfse"
    assert report.status == "aprovada"
    assert report.issues == []
    assert report.summary.total_value == "950.00"


def test_nfse_with_math_errors_detects_iss_and_net_value():
    report = review_invoice_xml(NFSE_WITH_ERRORS_XML.encode("utf-8"), filename="nfse_err.xml")

    assert report.document_type == "nfse"
    assert report.status == "reprovada"
    codes = {issue.code for issue in report.issues}
    assert "NFSE_CALC_ISS_DIVERGENTE" in codes
    assert "NFSE_VALOR_LIQUIDO_DIVERGENTE" in codes
