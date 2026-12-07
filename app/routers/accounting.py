"""Endpoints autenticados de exportação contábil e DANFE."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from app.accounting import (
    EXPORT_DIR,
    find_invoice_xml,
    generate_accounting_package,
    generate_danfe_pdf,
)
from app.dependencies import require_current_user

router = APIRouter(prefix="/api/accounting", tags=["Exportação Contábil"])


@router.get("/package")
def accounting_package(
    data_inicio: str = Query(...),
    data_fim: str = Query(...),
    tipo: str = Query("todos"),
    user_id: int = Depends(require_current_user),
):
    try:
        return generate_accounting_package(user_id, data_inicio, data_fim, tipo)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/danfe/{access_key}")
def danfe_pdf(
    access_key: str,
    user_id: int = Depends(require_current_user),
):
    found = find_invoice_xml(user_id, access_key)
    if found is None:
        raise HTTPException(status_code=404, detail="XML da NF-e não encontrado para esta conta.")
    filename, _content, invoice = found
    pdf_bytes = generate_danfe_pdf(filename, invoice)
    safe_key = "".join(ch for ch in access_key if ch.isdigit())
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="danfe_{safe_key[-12:] or "nota"}.pdf"'},
    )


@router.get("/download/{filename}")
def download_export(
    filename: str,
    user_id: int = Depends(require_current_user),
):
    if filename != filename.strip() or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido.")
    if not filename.startswith(f"user_{user_id}_"):
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    path = (EXPORT_DIR / filename).resolve()
    if EXPORT_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if filename.endswith(".xlsx") else "application/zip"
    return FileResponse(path, media_type=media, filename=filename)
