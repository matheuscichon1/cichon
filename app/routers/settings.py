"""Rotas de configurações da conta: empresas (Multi-CNPJ) e Certificado Digital A1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.agent.store import (
    delete_a1_certificate,
    get_a1_certificate_metadata,
    save_a1_certificate,
)
from app.auth.db import get_conn
from app.dependencies import require_current_user
from app.routers.enterprise import _ensure_tables

router = APIRouter(prefix="/api/settings", tags=["Configurações Fiscais"])

MAX_PFX_BYTES = 5 * 1024 * 1024


@router.get("/overview")
def settings_overview(user_id: int = Depends(require_current_user)):
    """Retorna empresas cadastradas e metadados seguros do Certificado Digital A1."""
    _ensure_tables()
    with get_conn() as conn:
        companies = conn.execute(
            """
            SELECT id, cnpj, razao_social, uf, regime_tributario,
                   atividade_principal, regras_especificas, created_at
            FROM companies WHERE user_id = ? ORDER BY razao_social ASC
            """,
            (user_id,),
        ).fetchall()
    return {
        "certificate_a1": get_a1_certificate_metadata(user_id),
        "companies": [dict(r) for r in companies],
    }


@router.post("/certificate")
async def upload_a1_certificate(
    file: UploadFile = File(..., description="Arquivo do Certificado Digital A1 (.pfx ou .p12)"),
    password: str = Form(..., description="Senha do certificado A1 (armazenada cifrada no servidor)"),
    company_cnpj: str = Form(default=""),
    user_id: int = Depends(require_current_user),
):
    """Recebe, valida e armazena o Certificado Digital A1 cifrado fora do alcance do LLM."""
    fname = file.filename or "certificado.pfx"
    if not fname.lower().endswith((".pfx", ".p12")):
        raise HTTPException(status_code=400, detail="Envie um arquivo de certificado A1 válido (.pfx ou .p12).")

    pfx_bytes = await file.read()
    if not pfx_bytes or len(pfx_bytes) > MAX_PFX_BYTES:
        raise HTTPException(status_code=400, detail="Arquivo de certificado inválido ou maior que 5 MB.")
    if not password:
        raise HTTPException(status_code=400, detail="Informe a senha do certificado A1.")

    try:
        meta = save_a1_certificate(
            user_id=user_id,
            filename=fname,
            pfx_bytes=pfx_bytes,
            password=password,
            company_cnpj=company_cnpj,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return meta


@router.delete("/certificate")
def remove_a1_certificate(user_id: int = Depends(require_current_user)):
    """Remove o Certificado Digital A1 cadastrado pelo usuário."""
    removed = delete_a1_certificate(user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Nenhum certificado A1 configurado.")
    return {"status": "ok"}
