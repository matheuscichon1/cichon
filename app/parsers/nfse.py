"""Parser normalizado para XML de NFS-e (padrões ABRASF v1/v2 e Nacional)."""

from decimal import Decimal

from lxml import etree

from app.models import NfseService, ParsedInvoice, PartyInfo, TaxTotals
from app.parsers.xml_utils import (
    collect_namespaces,
    find_decimal,
    find_descendant,
    find_text,
)

ZERO = Decimal("0.00")


def _parse_nfse_party(element: etree._Element | None) -> PartyInfo:
    if element is None:
        return PartyInfo()
    return PartyInfo(
        cnpj=find_text(element, "Cnpj", "CNPJ"),
        cpf=find_text(element, "Cpf", "CPF"),
        name=find_text(element, "RazaoSocial", "NomeFantasia", "xNome"),
        uf=find_text(element, "Uf", "UF"),
        im=find_text(element, "InscricaoMunicipal", "IM"),
    )


def _parse_sigiss_nfse(root: etree._Element, nf: etree._Element, filename: str) -> ParsedInvoice:
    """Extrai os campos de NFS-e no layout SIGISS-WEB (<NFES><notafiscal_lote><notafiscal>)."""
    doc_prest = find_text(nf, "cnpj_cpf_prestador")
    doc_dest = find_text(nf, "cnpj_cpf_destinatario")
    v_serv = find_decimal(nf, "valor_servico")
    v_ded = find_decimal(nf, "deducao", default=ZERO) or ZERO
    v_pis = find_decimal(nf, "valor_pis", default=ZERO) or ZERO
    v_cofins = find_decimal(nf, "valor_cofins", default=ZERO) or ZERO
    v_inss = find_decimal(nf, "valor_inss", default=ZERO) or ZERO
    v_ir = find_decimal(nf, "valor_irrf", default=ZERO) or ZERO
    v_csll = find_decimal(nf, "valor_csll", default=ZERO) or ZERO
    v_iss = find_decimal(nf, "valor_iss", default=ZERO) or ZERO
    aliq_iss = find_decimal(nf, "aliq_iss")
    v_nf = find_decimal(nf, "valor_nf") or v_serv or ZERO
    iss_ret_raw = (find_text(nf, "iss_retido") or "").upper()
    iss_retido = "1" if iss_ret_raw in {"S", "1", "SIM"} else "2"

    service = NfseService(
        item_lista_servico=find_text(nf, "id_codigo_servico"),
        discriminacao=find_text(nf, "descricao"),
        valor_servicos=v_serv,
        valor_deducoes=v_ded,
        valor_pis=v_pis,
        valor_cofins=v_cofins,
        valor_inss=v_inss,
        valor_ir=v_ir,
        valor_csll=v_csll,
        iss_retido=iss_retido,
        valor_iss=v_iss,
        valor_iss_retido=v_iss if iss_retido == "1" else ZERO,
        aliquota=aliq_iss,
        base_calculo=(v_serv - v_ded) if v_serv is not None else None,
        valor_liquido=v_nf,
    )

    return ParsedInvoice(
        document_type="nfse",
        filename=filename,
        access_key=find_text(nf, "codigo"),
        number=find_text(nf, "numero_nf"),
        series=find_text(nf, "serie"),
        issue_date=find_text(nf, "data_emissao"),
        emitter=PartyInfo(
            cnpj=doc_prest if doc_prest and len(doc_prest) == 14 else None,
            cpf=doc_prest if doc_prest and len(doc_prest) == 11 else None,
            name=find_text(nf, "razao_social_prestador"),
            uf=find_text(nf, "uf_prestador"),
            im=find_text(nf, "im_prestador"),
        ),
        recipient=PartyInfo(
            cnpj=doc_dest if doc_dest and len(doc_dest) == 14 else None,
            cpf=doc_dest if doc_dest and len(doc_dest) == 11 else None,
            name=find_text(nf, "razao_social_destinatario"),
            uf=find_text(nf, "uf_destinatario"),
            im=find_text(nf, "im_destinatario"),
        ),
        totals=TaxTotals(
            v_prod=v_serv or ZERO,
            v_pis=v_pis,
            v_cofins=v_cofins,
            v_nf=v_nf,
        ),
        nfse_service=service,
        has_protocol=bool(find_text(nf, "codigo")),
        namespaces=collect_namespaces(root),
    )


def parse_nfse_xml(root: etree._Element, filename: str) -> ParsedInvoice:
    """Extrai os campos normalizados de um XML de NFS-e."""
    sigiss_nf = find_descendant(root, "notafiscal")
    if sigiss_nf is not None:
        return _parse_sigiss_nfse(root, sigiss_nf, filename)

    inf_nfse = find_descendant(root, "InfNfse", "infNFSe")
    prestador = find_descendant(root, "PrestadorServico", "Prestador", "emit")
    tomador = find_descendant(root, "TomadorServico", "Tomador", "toma")
    servico = find_descendant(root, "Servico", "serv")
    valores = find_descendant(servico, "Valores")
    if valores is None:
        valores = find_descendant(root, "Valores", "valores", "vServPrest")
    valores_nfse = find_descendant(root, "ValoresNfse")

    v_servicos = find_decimal(valores, "ValorServicos", "vServ")
    if v_servicos is None:
        v_servicos = find_decimal(root, "ValorServicos", "vServ")
    v_deducoes = find_decimal(valores, "ValorDeducoes", default=ZERO) or ZERO
    desc_incond = find_decimal(valores, "DescontoIncondicionado", "vDescIncond", default=ZERO) or ZERO
    desc_cond = find_decimal(valores, "DescontoCondicionado", "vDescCond", default=ZERO) or ZERO
    v_pis = find_decimal(valores, "ValorPis", "vPIS", default=ZERO) or ZERO
    v_cofins = find_decimal(valores, "ValorCofins", "vCOFINS", default=ZERO) or ZERO
    v_inss = find_decimal(valores, "ValorInss", "vINSS", default=ZERO) or ZERO
    v_ir = find_decimal(valores, "ValorIr", "vIRRF", default=ZERO) or ZERO
    v_csll = find_decimal(valores, "ValorCsll", "vCSLL", default=ZERO) or ZERO
    outras_ret = find_decimal(valores, "OutrasRetencoes", default=ZERO) or ZERO
    v_iss = (
        find_decimal(valores_nfse, "ValorIss")
        or find_decimal(valores, "ValorIss", "vISS", default=ZERO)
        or ZERO
    )
    v_iss_retido = find_decimal(valores, "ValorIssRetido", "vISSRetido", default=ZERO) or ZERO
    aliquota = find_decimal(valores_nfse, "Aliquota") or find_decimal(valores, "Aliquota", "pAliq")
    base_calculo = find_decimal(valores_nfse, "BaseCalculo") or find_decimal(valores, "BaseCalculo", "vBC")
    v_liquido = (
        find_decimal(valores_nfse, "ValorLiquidoNfse")
        or find_decimal(valores, "ValorLiquidoNfse", "vLiq")
        or find_decimal(root, "ValorLiquidoNfse", "vLiq")
    )

    service = NfseService(
        item_lista_servico=find_text(servico, "ItemListaServico", "cTribNac"),
        codigo_cnae=find_text(servico, "CodigoCnae"),
        codigo_tributacao_municipio=find_text(servico, "CodigoTributacaoMunicipio", "cTribMun"),
        discriminacao=find_text(servico, "Discriminacao", "xDescServ"),
        valor_servicos=v_servicos,
        valor_deducoes=v_deducoes,
        desconto_incondicionado=desc_incond,
        desconto_condicionado=desc_cond,
        valor_pis=v_pis,
        valor_cofins=v_cofins,
        valor_inss=v_inss,
        valor_ir=v_ir,
        valor_csll=v_csll,
        outras_retencoes=outras_ret,
        iss_retido=find_text(servico, "IssRetido", "tpRetISSQN") or find_text(valores, "IssRetido"),
        valor_iss=v_iss,
        valor_iss_retido=v_iss_retido,
        aliquota=aliquota,
        base_calculo=base_calculo,
        valor_liquido=v_liquido,
    )

    number = find_text(inf_nfse, "Numero", "nNFSe") or find_text(root, "Numero", "nNFSe")
    rps = find_descendant(root, "IdentificacaoRps")
    series = find_text(rps, "Serie") or find_text(root, "serie")
    access_key = find_text(inf_nfse, "CodigoVerificacao") or (
        inf_nfse.attrib.get("Id") if inf_nfse is not None else None
    )

    total_display = v_liquido if v_liquido is not None else (v_servicos or ZERO)
    return ParsedInvoice(
        document_type="nfse",
        filename=filename,
        access_key=access_key,
        number=number,
        series=series,
        issue_date=find_text(inf_nfse, "DataEmissao", "dhProc") or find_text(root, "DataEmissao", "dhEmi"),
        emitter=_parse_nfse_party(prestador),
        recipient=_parse_nfse_party(tomador),
        totals=TaxTotals(
            v_prod=v_servicos or ZERO,
            v_desc=desc_incond + desc_cond,
            v_pis=v_pis,
            v_cofins=v_cofins,
            v_nf=total_display,
        ),
        nfse_service=service,
        has_protocol=bool(find_text(inf_nfse, "CodigoVerificacao")),
        namespaces=collect_namespaces(root),
    )
