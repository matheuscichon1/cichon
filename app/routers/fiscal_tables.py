"""Rotas de consulta às tabelas fiscais (CFOP, NCM, Reforma Tributária e NFS-e)."""

from decimal import Decimal, ROUND_HALF_UP
from datetime import date

from fastapi import APIRouter, Depends, File, UploadFile

from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma, search_uf_portals
from app.data.fiscal_references import (
    get_icms_reference,
    get_iss_reference,
    get_mva_reference,
    resolve_difal,
    resolve_interstate_icms,
)
from app.dependencies import require_current_user
from app.validators import review_batch

router = APIRouter(prefix="/api", tags=["Tabelas Fiscais"])


@router.get("/cfop")
def consult_cfop(
    q: str = "",
    op_type: str = "ALL",
    _: int = Depends(require_current_user),
):
    """Consulta tabela de CFOPs."""
    return {"items": search_cfop(query=q, op_type=op_type)}


@router.get("/ncm")
def consult_ncm(
    q: str = "",
    live: bool = True,
    _: int = Depends(require_current_user),
):
    """Consulta tabela de NCMs."""
    return search_ncm(query=q, use_live_api=live)


@router.get("/reforma")
def consult_reforma(
    q: str = "",
    cst: str = "ALL",
    _: int = Depends(require_current_user),
):
    """Consulta tabela da Reforma Tributária (cIndOp x cClassTrib x CST)."""
    return {"items": search_reforma(query=q, cst=cst)}


@router.get("/nfse-services")
def consult_nfse_services(
    q: str = "",
    group: str = "ALL",
    _: int = Depends(require_current_user),
):
    """Consulta códigos de serviço da NFS-e (LC 116/2003 + NBS + cIndOp)."""
    return {"items": search_nfse_services(query=q, group=group)}


@router.get("/uf-portals")
def consult_uf_portals(
    q: str = "",
    _: int = Depends(require_current_user),
):
    """Lista portais de consulta de contribuintes (SEFAZ / CCC) para todas as 27 UFs."""
    return {"items": search_uf_portals(query=q)}


@router.get("/fiscal-reference/icms")
def consult_icms_reference(
    uf: str | None = None,
    origin_uf: str | None = None,
    destination_uf: str | None = None,
    imported_qualifying_goods: bool = False,
    difal_requested: bool = False,
    final_consumer: bool | None = None,
    recipient_is_icms_taxpayer: bool | None = None,
    as_of: date | None = None,
    _: int = Depends(require_current_user),
):
    """Consulta regras interestaduais federais e alíquotas estaduais com status de vigência."""
    reference = get_icms_reference(uf=uf)
    if origin_uf and destination_uf:
        reference["interstate_rule"] = resolve_interstate_icms(
            origin_uf,
            destination_uf,
            imported_qualifying_goods=imported_qualifying_goods,
            as_of=as_of,
        )
        if difal_requested:
            reference["difal"] = resolve_difal(
                origin_uf,
                destination_uf,
                final_consumer=final_consumer,
                recipient_is_icms_taxpayer=recipient_is_icms_taxpayer,
                imported_qualifying_goods=imported_qualifying_goods,
                as_of=as_of,
            )
    return reference


@router.get("/fiscal-reference/mva")
def consult_mva_reference(
    ncm: str | None = None,
    cest: str | None = None,
    origin_uf: str | None = None,
    destination_uf: str | None = None,
    as_of: date | None = None,
    _: int = Depends(require_current_user),
):
    """Consulta MVA por produto, origem/destino e vigência, sem fallback numérico presumido."""
    return get_mva_reference(
        ncm=ncm,
        cest=cest,
        origin_uf=origin_uf,
        destination_uf=destination_uf,
        as_of=as_of,
    )


@router.get("/fiscal-reference/iss")
def consult_iss_reference(
    municipality_code: str | None = None,
    service_code: str | None = None,
    as_of: date | None = None,
    _: int = Depends(require_current_user),
):
    """Consulta a faixa federal e os dados municipais de ISS disponíveis."""
    return get_iss_reference(
        municipality_code=municipality_code,
        service_code=service_code,
        as_of=as_of,
    )


@router.post("/reforma/simulate-xml")
async def simulate_reforma_from_xml(
    file: UploadFile = File(...),
    _: int = Depends(require_current_user),
):
    """Extrai o valor total de um XML (NF-e/NFC-e/NFS-e) e simula a transição IBS/CBS (2026–2033)."""
    content = await file.read()
    report = review_batch([(file.filename or "nota.xml", content)])
    doc = report.reports[0]
    base_value = Decimal(str(doc.summary.total_value or "0").replace(",", "."))
    hundred = Decimal("100")
    cents = Decimal("0.01")
    def decimal_projection(base: Decimal, rate: Decimal) -> Decimal:
        return (base * rate / hundred).quantize(cents, rounding=ROUND_HALF_UP)
    schedule = [
        {"year": 2026, "cbs_rate": 0.9, "ibs_rate": 0.1, "desc": "Alíquota-teste compensável com PIS/COFINS"},
        {"year": 2027, "cbs_rate": 8.8, "ibs_rate": 0.1, "desc": "CBS plena + extinção PIS/COFINS"},
        {"year": 2028, "cbs_rate": 8.8, "ibs_rate": 0.1, "desc": "Aperfeiçoamento da CBS plena e fase pré-IBS"},
        {"year": 2029, "cbs_rate": 8.8, "ibs_rate": 1.77, "desc": "10% de transição do IBS"},
        {"year": 2030, "cbs_rate": 8.8, "ibs_rate": 3.54, "desc": "20% de transição do IBS"},
        {"year": 2031, "cbs_rate": 8.8, "ibs_rate": 5.31, "desc": "30% de transição do IBS"},
        {"year": 2032, "cbs_rate": 8.8, "ibs_rate": 7.08, "desc": "40% de transição do IBS"},
        {"year": 2033, "cbs_rate": 8.8, "ibs_rate": 17.7, "desc": "Transição concluída (extinção ICMS/ISS)"},
    ]
    projections = [
        {
            **row,
            "cbs_value": float(decimal_projection(base_value, Decimal(str(row["cbs_rate"])))),
            "ibs_value": float(decimal_projection(base_value, Decimal(str(row["ibs_rate"])))),
            "total_value": float(decimal_projection(base_value, Decimal(str(row["cbs_rate"] + row["ibs_rate"])))),
            "split_payment_retido": float(decimal_projection(base_value, Decimal(str(row["cbs_rate"] + row["ibs_rate"])))),
            "valor_liquido_recebido": float(
                (base_value - decimal_projection(base_value, Decimal(str(row["cbs_rate"] + row["ibs_rate"])))).quantize(cents)
            ),
        }
        for row in schedule
    ]
    return {
        "filename": doc.filename,
        "document_type": doc.document_type,
        "base_value": base_value,
        "projections": projections,
    }
