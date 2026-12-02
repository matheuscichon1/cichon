"""Rotas de consulta às tabelas fiscais (CFOP, NCM, Reforma Tributária e NFS-e)."""

from fastapi import APIRouter, Depends

from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma
from app.dependencies import require_current_user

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
