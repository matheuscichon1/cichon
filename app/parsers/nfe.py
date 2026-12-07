"""Parser normalizado para XML de NF-e (modelo 55) e NFC-e (modelo 65)."""

from decimal import Decimal

from lxml import etree

from app.models import DocumentType, InvoiceItem, ParsedInvoice, PartyInfo, TaxTotals
from app.parsers.xml_utils import (
    collect_namespaces,
    find_all_descendants,
    find_decimal,
    find_descendant,
    find_direct_child,
    find_text,
)

ZERO = Decimal("0.00")


def _parse_party(element: etree._Element | None) -> PartyInfo:
    if element is None:
        return PartyInfo()
    ender = find_descendant(element, "enderEmit", "enderDest")
    return PartyInfo(
        cnpj=find_text(element, "CNPJ"),
        cpf=find_text(element, "CPF"),
        name=find_text(element, "xNome"),
        uf=find_text(ender, "UF") if ender is not None else find_text(element, "UF"),
        ie=find_text(element, "IE"),
        im=find_text(element, "IM"),
        crt=find_text(element, "CRT"),
    )


def _extract_tax_block(imposto: etree._Element | None, *container_names: str) -> etree._Element | None:
    if imposto is None:
        return None
    for name in container_names:
        block = find_direct_child(imposto, name)
        if block is not None:
            return block
    return None


def _parse_item(det: etree._Element, fallback_index: int) -> InvoiceItem:
    n_item_raw = det.attrib.get("nItem")
    try:
        item_num = int(n_item_raw) if n_item_raw is not None else fallback_index
    except ValueError:
        item_num = fallback_index

    prod = find_direct_child(det, "prod")
    imposto = find_direct_child(det, "imposto")

    icms_container = _extract_tax_block(imposto, "ICMS")
    icms_detail = next(iter(icms_container), None) if icms_container is not None else None
    ibscbs_container = _extract_tax_block(imposto, "IBSCBS")
    ipi_container = _extract_tax_block(imposto, "IPI")
    ii_container = _extract_tax_block(imposto, "II")
    pis_container = _extract_tax_block(imposto, "PIS")
    cofins_container = _extract_tax_block(imposto, "COFINS")

    return InvoiceItem(
        number=item_num,
        code=find_text(prod, "cProd"),
        description=find_text(prod, "xProd"),
        ncm=find_text(prod, "NCM"),
        cfop=find_text(prod, "CFOP"),
        cest=find_text(prod, "CEST"),
        unit=find_text(prod, "uCom"),
        quantity=find_decimal(prod, "qCom"),
        unit_value=find_decimal(prod, "vUnCom"),
        total_value=find_decimal(prod, "vProd"),
        discount=find_decimal(prod, "vDesc", default=ZERO) or ZERO,
        freight=find_decimal(prod, "vFrete", default=ZERO) or ZERO,
        insurance=find_decimal(prod, "vSeg", default=ZERO) or ZERO,
        other_expenses=find_decimal(prod, "vOutro", default=ZERO) or ZERO,
        icms_orig=find_text(icms_detail, "orig"),
        icms_cst=find_text(icms_detail, "CST"),
        icms_csosn=find_text(icms_detail, "CSOSN"),
        cst_ibscbs=find_text(ibscbs_container, "CST"),
        c_class_trib=find_text(ibscbs_container, "cClassTrib"),
        icms_bc=find_decimal(icms_detail, "vBC", default=ZERO) or ZERO,
        icms_rate=find_decimal(icms_detail, "pICMS"),
        icms_value=find_decimal(icms_detail, "vICMS", default=ZERO) or ZERO,
        icms_st_value=find_decimal(icms_detail, "vICMSST", default=ZERO) or ZERO,
        icms_st_bc=find_decimal(icms_detail, "vBCST", default=ZERO) or ZERO,
        icms_st_rate=find_decimal(icms_detail, "pICMSST"),
        icms_deson_value=find_decimal(icms_detail, "vICMSDeson", default=ZERO) or ZERO,
        ipi_cst=find_text(ipi_container, "CST"),
        ipi_value=find_decimal(ipi_container, "vIPI", default=ZERO) or ZERO,
        ii_value=find_decimal(ii_container, "vII", default=ZERO) or ZERO,
        pis_cst=find_text(pis_container, "CST"),
        pis_value=find_decimal(pis_container, "vPIS", default=ZERO) or ZERO,
        cofins_cst=find_text(cofins_container, "CST"),
        cofins_value=find_decimal(cofins_container, "vCOFINS", default=ZERO) or ZERO,
    )


def _parse_totals(icms_tot: etree._Element | None) -> TaxTotals:
    if icms_tot is None:
        return TaxTotals()
    return TaxTotals(
        v_bc=find_decimal(icms_tot, "vBC", default=ZERO) or ZERO,
        v_icms=find_decimal(icms_tot, "vICMS", default=ZERO) or ZERO,
        v_icms_deson=find_decimal(icms_tot, "vICMSDeson", default=ZERO) or ZERO,
        v_st=find_decimal(icms_tot, "vST", default=ZERO) or ZERO,
        v_prod=find_decimal(icms_tot, "vProd", default=ZERO) or ZERO,
        v_frete=find_decimal(icms_tot, "vFrete", default=ZERO) or ZERO,
        v_seg=find_decimal(icms_tot, "vSeg", default=ZERO) or ZERO,
        v_desc=find_decimal(icms_tot, "vDesc", default=ZERO) or ZERO,
        v_ii=find_decimal(icms_tot, "vII", default=ZERO) or ZERO,
        v_ipi=find_decimal(icms_tot, "vIPI", default=ZERO) or ZERO,
        v_pis=find_decimal(icms_tot, "vPIS", default=ZERO) or ZERO,
        v_cofins=find_decimal(icms_tot, "vCOFINS", default=ZERO) or ZERO,
        v_outro=find_decimal(icms_tot, "vOutro", default=ZERO) or ZERO,
        v_nf=find_decimal(icms_tot, "vNF", default=ZERO) or ZERO,
        v_tot_trib=find_decimal(icms_tot, "vTotTrib", default=ZERO) or ZERO,
        v_fcpst=find_decimal(icms_tot, "vFCPST", default=ZERO) or ZERO,
        v_ipi_devol=find_decimal(icms_tot, "vIPIDev", "vIPIDevol", default=ZERO) or ZERO,
    )


def parse_nfe_xml(
    root: etree._Element,
    filename: str,
    doc_type: DocumentType,
) -> ParsedInvoice:
    """Extrai os campos normalizados de um XML de NF-e ou NFC-e."""
    inf_nfe = find_descendant(root, "infNFe")
    ide = find_direct_child(inf_nfe, "ide")
    emit = find_direct_child(inf_nfe, "emit")
    dest = find_direct_child(inf_nfe, "dest")
    total = find_direct_child(inf_nfe, "total")
    icms_tot = find_direct_child(total, "ICMSTot")
    prot_nfe = find_descendant(root, "protNFe")
    inf_prot = find_direct_child(prot_nfe, "infProt")

    raw_id = inf_nfe.attrib.get("Id") if inf_nfe is not None else None
    access_key = None
    if raw_id:
        access_key = raw_id[3:] if raw_id.startswith("NFe") else raw_id
    elif inf_prot is not None:
        access_key = find_text(inf_prot, "chNFe")

    items = [
        _parse_item(det, idx)
        for idx, det in enumerate(find_all_descendants(inf_nfe, "det"), start=1)
    ]

    return ParsedInvoice(
        document_type=doc_type,
        filename=filename,
        access_key=access_key,
        number=find_text(ide, "nNF"),
        series=find_text(ide, "serie"),
        model=find_text(ide, "mod"),
        issue_date=find_text(ide, "dhEmi", "dEmi"),
        operation_type=find_text(ide, "tpNF"),
        destination_id=find_text(ide, "idDest"),
        final_consumer=find_text(ide, "indFinal"),
        environment=find_text(ide, "tpAmb"),
        emitter=_parse_party(emit),
        recipient=_parse_party(dest),
        items=items,
        totals=_parse_totals(icms_tot),
        has_protocol=inf_prot is not None,
        protocol_status=find_text(inf_prot, "cStat"),
        namespaces=collect_namespaces(root),
    )
