"""Rotas de consulta às tabelas fiscais (CFOP, NCM, Reforma Tributária e NFS-e)."""

from fastapi import APIRouter, Depends, File, UploadFile

from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma, search_uf_portals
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


@router.post("/reforma/simulate-xml")
async def simulate_reforma_from_xml(
    file: UploadFile = File(...),
    _: int = Depends(require_current_user),
):
    """Extrai o valor total de um XML (NF-e/NFC-e/NFS-e) e simula a transição IBS/CBS (2026–2033)."""
    content = await file.read()
    report = review_batch([(file.filename or "nota.xml", content)])
    doc = report.reports[0]
    base_value = float(doc.summary.total_value or 0.0)
    schedule = [
        {"year": 2026, "cbs_rate": 0.9, "ibs_rate": 0.1, "desc": "Alíquota-teste compensável com PIS/COFINS"},
        {"year": 2027, "cbs_rate": 8.8, "ibs_rate": 0.1, "desc": "CBS plena + extinção PIS/COFINS"},
        {"year": 2029, "cbs_rate": 8.8, "ibs_rate": 1.77, "desc": "10% de transição do IBS"},
        {"year": 2030, "cbs_rate": 8.8, "ibs_rate": 3.54, "desc": "20% de transição do IBS"},
        {"year": 2031, "cbs_rate": 8.8, "ibs_rate": 5.31, "desc": "30% de transição do IBS"},
        {"year": 2032, "cbs_rate": 8.8, "ibs_rate": 7.08, "desc": "40% de transição do IBS"},
        {"year": 2033, "cbs_rate": 8.8, "ibs_rate": 17.7, "desc": "Transição concluída (extinção ICMS/ISS)"},
    ]
    projections = [
        {
            **row,
            "cbs_value": round(base_value * row["cbs_rate"] / 100, 2),
            "ibs_value": round(base_value * row["ibs_rate"] / 100, 2),
            "total_value": round(base_value * (row["cbs_rate"] + row["ibs_rate"]) / 100, 2),
            "split_payment_retido": round(base_value * (row["cbs_rate"] + row["ibs_rate"]) / 100, 2),
            "valor_liquido_recebido": round(base_value - (base_value * (row["cbs_rate"] + row["ibs_rate"]) / 100), 2),
        }
        for row in schedule
    ]
    return {
        "filename": doc.filename,
        "document_type": doc.document_type,
        "base_value": base_value,
        "projections": projections,
    }
