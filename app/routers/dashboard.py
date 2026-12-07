"""Rotas de dashboard, notas técnicas da SEFAZ e scrapers."""

import re
import time
from urllib.parse import urljoin
import urllib.request

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from app.auth.db import get_conn
from app.dependencies import require_current_user
from app.legislative_collectors import run_legislative_sync
from app.scrapers.faq_scraper import run_faq_scraper
from app.scrapers.sefaz_scraper import list_technical_notes, run_sefaz_scraper
from app.storage import get_dashboard_summary

router = APIRouter(prefix="/api", tags=["Dashboard e Scrapers"])


@router.get("/dashboard/summary")
def dashboard_summary(
    days: int = 0,
    doc_type: str = "ALL",
    user_id: int = Depends(require_current_user),
):
    """Retorna o resumo das notas analisadas (com filtros opcionais) e notas técnicas da SEFAZ."""
    summary = get_dashboard_summary(user_id)
    recent = summary.get("recent_reviews", [])
    if days > 0:
        cutoff = time.time() - (days * 86400)
        recent = [r for r in recent if float(r.get("created_at") or 0) >= cutoff]
    if doc_type and doc_type != "ALL":
        recent = [r for r in recent if str(r.get("document_type", "")).lower() == doc_type.lower()]
    summary["recent_reviews"] = recent
    summary["scraper_interval_seconds"] = 7200
    return summary


@router.get("/technical-notes")
def get_technical_notes(
    category: str = "ALL",
    q: str = "",
    _: int = Depends(require_current_user),
):
    """Lista notas técnicas da SEFAZ e comunicados do Comitê IBS/CBS."""
    return {"items": list_technical_notes(category=category, query=q)}


@router.post("/legislacao/sync")
def trigger_legislative_sync(_: int = Depends(require_current_user)):
    """Executa a sincronização oficial de convênios e normas estaduais ativas."""
    return run_legislative_sync()


@router.get("/technical-notes/{note_id}/pdf")
def open_technical_note_pdf(
    note_id: int,
    _: int = Depends(require_current_user),
):
    """Resolve e redireciona diretamente para o PDF da Nota Técnica."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT url FROM technical_notes WHERE id = ?",
            (note_id,),
        ).fetchone()
    if row is None or not row["url"]:
        raise HTTPException(status_code=404, detail="Nota técnica não encontrada.")

    target_url = row["url"]
    if target_url.lower().endswith(".pdf") or "exibirarquivo.aspx" in target_url.lower():
        return RedirectResponse(url=target_url)

    try:
        req = urllib.request.Request(target_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        match = re.search(
            r'href=["\']([^"\']*(?:exibirArquivo\.aspx\?[^"\']+|\.pdf))["\']',
            html,
            re.IGNORECASE,
        )
        if match:
            pdf_url = urljoin(target_url, match.group(1))
            return RedirectResponse(url=pdf_url)
    except Exception:
        pass

    return RedirectResponse(url=target_url)


@router.post("/scrapers/sefaz/run")
def trigger_sefaz_scraper(_: int = Depends(require_current_user)):
    """Executa o varredor de notas técnicas da SEFAZ e Comitê IBS/CBS."""
    return run_sefaz_scraper(include_live=True)


@router.post("/scrapers/faq/run")
def trigger_faq_scraper(_: int = Depends(require_current_user)):
    """Executa o varredor de erros e perguntas frequentes de documentos fiscais."""
    return run_faq_scraper()
