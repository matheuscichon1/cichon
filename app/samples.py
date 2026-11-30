"""XMLs de exemplo embutidos para demonstração e testes rápidos pela interface Web."""

VALID_NFE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe Id="NFe35261111222333000181550010000001231123456787" versao="4.00">
      <ide>
        <cUF>35</cUF>
        <natOp>VENDA DE MERCADORIA</natOp>
        <mod>55</mod>
        <serie>1</serie>
        <nNF>123</nNF>
        <dhEmi>2026-11-30T10:00:00-03:00</dhEmi>
        <tpNF>1</tpNF>
        <idDest>1</idDest>
        <tpAmb>1</tpAmb>
        <indFinal>1</indFinal>
      </ide>
      <emit>
        <CNPJ>11222333000181</CNPJ>
        <xNome>EMPRESA EXEMPLO LTDA</xNome>
        <enderEmit>
          <UF>SP</UF>
        </enderEmit>
        <IE>110042490114</IE>
        <CRT>3</CRT>
      </emit>
      <dest>
        <CNPJ>45997418000153</CNPJ>
        <xNome>CLIENTE MODELO S/A</xNome>
        <enderDest>
          <UF>SP</UF>
        </enderDest>
      </dest>
      <det nItem="1">
        <prod>
          <cProd>PROD-001</cProd>
          <xProd>TECLADO MECANICO USB</xProd>
          <NCM>84716052</NCM>
          <CFOP>5102</CFOP>
          <uCom>UN</uCom>
          <qCom>2.0000</qCom>
          <vUnCom>150.0000</vUnCom>
          <vProd>300.00</vProd>
        </prod>
        <imposto>
          <ICMS>
            <ICMS00>
              <orig>0</orig>
              <CST>00</CST>
              <vBC>300.00</vBC>
              <pICMS>18.00</pICMS>
              <vICMS>54.00</vICMS>
            </ICMS00>
          </ICMS>
          <PIS>
            <PISAliq>
              <CST>01</CST>
              <vPIS>4.95</vPIS>
            </PISAliq>
          </PIS>
          <COFINS>
            <COFINSAliq>
              <CST>01</CST>
              <vCOFINS>22.80</vCOFINS>
            </COFINSAliq>
          </COFINS>
        </imposto>
      </det>
      <total>
        <ICMSTot>
          <vBC>300.00</vBC>
          <vICMS>54.00</vICMS>
          <vICMSDeson>0.00</vICMSDeson>
          <vST>0.00</vST>
          <vProd>300.00</vProd>
          <vFrete>0.00</vFrete>
          <vSeg>0.00</vSeg>
          <vDesc>0.00</vDesc>
          <vII>0.00</vII>
          <vIPI>0.00</vIPI>
          <vPIS>4.95</vPIS>
          <vCOFINS>22.80</vCOFINS>
          <vOutro>0.00</vOutro>
          <vNF>300.00</vNF>
        </ICMSTot>
      </total>
    </infNFe>
  </NFe>
  <protNFe versao="4.00">
    <infProt>
      <chNFe>35261111222333000181550010000001231123456787</chNFe>
      <cStat>100</cStat>
    </infProt>
  </protNFe>
</nfeProc>
"""

NFE_WITH_ERRORS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<NFe xmlns="http://www.portalfiscal.inf.br/nfe">
  <infNFe Id="NFe35261111222333000181550010000001231123456780" versao="4.00">
    <ide>
      <cUF>35</cUF>
      <mod>55</mod>
      <serie>1</serie>
      <nNF>123</nNF>
      <dhEmi>2026-11-30T10:00:00-03:00</dhEmi>
      <tpNF>1</tpNF>
      <idDest>1</idDest>
      <tpAmb>2</tpAmb>
    </ide>
    <emit>
      <CNPJ>11222333000181</CNPJ>
      <xNome>EMPRESA EXEMPLO LTDA</xNome>
      <enderEmit><UF>SP</UF></enderEmit>
      <CRT>3</CRT>
    </emit>
    <dest>
      <CNPJ>12345678000199</CNPJ>
      <xNome>DESTINATARIO RJ</xNome>
      <enderDest><UF>RJ</UF></enderDest>
    </dest>
    <det nItem="1">
      <prod>
        <cProd>PROD-002</cProd>
        <xProd>MONITOR LED 24</xProd>
        <NCM>8528</NCM>
        <CFOP>5102</CFOP>
        <uCom>UN</uCom>
        <qCom>3.0000</qCom>
        <vUnCom>500.0000</vUnCom>
        <vProd>1400.00</vProd>
      </prod>
      <imposto>
        <ICMS>
          <ICMSSN102>
            <orig>0</orig>
            <CSOSN>102</CSOSN>
          </ICMSSN102>
        </ICMS>
      </imposto>
    </det>
    <total>
      <ICMSTot>
        <vBC>0.00</vBC>
        <vICMS>0.00</vICMS>
        <vICMSDeson>0.00</vICMSDeson>
        <vST>0.00</vST>
        <vProd>1500.00</vProd>
        <vFrete>0.00</vFrete>
        <vSeg>0.00</vSeg>
        <vDesc>50.00</vDesc>
        <vII>0.00</vII>
        <vIPI>0.00</vIPI>
        <vPIS>0.00</vPIS>
        <vCOFINS>0.00</vCOFINS>
        <vOutro>0.00</vOutro>
        <vNF>1500.00</vNF>
      </ICMSTot>
    </total>
  </infNFe>
</NFe>
"""

NFSE_WITH_ERRORS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<CompNfse xmlns="http://www.abrasf.org.br/nfse.xsd">
  <Nfse>
    <InfNfse>
      <Numero>450</Numero>
      <CodigoVerificacao>ABCD1234</CodigoVerificacao>
      <DataEmissao>2026-11-30T11:00:00</DataEmissao>
      <ValoresNfse>
        <BaseCalculo>2000.00</BaseCalculo>
        <Aliquota>5.00</Aliquota>
        <ValorIss>80.00</ValorIss>
        <ValorLiquidoNfse>1950.00</ValorLiquidoNfse>
      </ValoresNfse>
      <PrestadorServico>
        <IdentificacaoPrestador>
          <Cnpj>11222333000181</Cnpj>
        </IdentificacaoPrestador>
        <RazaoSocial>CONSULTORIA TECNICA LTDA</RazaoSocial>
      </PrestadorServico>
      <TomadorServico>
        <IdentificacaoTomador>
          <CpfCnpj><Cnpj>45997418000153</Cnpj></CpfCnpj>
        </IdentificacaoTomador>
        <RazaoSocial>CLIENTE TOMADOR LTDA</RazaoSocial>
      </TomadorServico>
      <Servico>
        <Valores>
          <ValorServicos>2000.00</ValorServicos>
          <ValorIss>80.00</ValorIss>
          <ValorIr>30.00</ValorIr>
          <IssRetido>1</IssRetido>
          <ValorIssRetido>80.00</ValorIssRetido>
          <ValorLiquidoNfse>1950.00</ValorLiquidoNfse>
        </Valores>
        <ItemListaServico>01.07</ItemListaServico>
        <Discriminacao>Suporte técnico e manutenção de sistemas</Discriminacao>
      </Servico>
    </InfNfse>
  </Nfse>
</CompNfse>
"""

SAMPLES: dict[str, tuple[str, str]] = {
    "nfe_valida": ("nfe_valida_exemplo.xml", VALID_NFE_XML),
    "nfe_erros": ("nfe_com_erros_exemplo.xml", NFE_WITH_ERRORS_XML),
    "nfse_erros": ("nfse_com_erros_exemplo.xml", NFSE_WITH_ERRORS_XML),
}
