"""Aplicação FastAPI e servidor da interface Web do revisor de notas fiscais."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from app.auth import db as auth_db
from app.auth.routes import router as auth_router
from app.agent.store import init_chat_db
from app.dependencies import get_optional_user_id
from app.routers.ai import router as ai_router
from app.routers.cavok_dictionary import router as cavok_dictionary_router
from app.routers.chat import router as chat_router
from app.routers.dashboard import router as dashboard_router
from app.routers.enterprise import router as enterprise_router
from app.routers.fiscal_tables import router as fiscal_tables_router
from app.routers.review import router as review_router
from app.routers.settings import router as settings_router
from app.scrapers.faq_scraper import run_faq_scraper
from app.scrapers.sefaz_scraper import run_sefaz_scraper
from app.storage import init_app_db

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
FRONTEND_ASSETS = FRONTEND_DIST / "assets"
WEB_DIR = BASE_DIR / "web"
STATIC_DIR = WEB_DIR / "static"

BRT_TZ = ZoneInfo("America/Sao_Paulo")


async def _daily_legislation_scheduler() -> None:
    """Executa a cada 2 horas (7200s) a varredura automática de legislações, NTs e FAQs fiscais."""
    while True:
        await asyncio.sleep(7200)
        try:
            await asyncio.to_thread(run_sefaz_scraper, True)
            await asyncio.to_thread(run_faq_scraper)
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_daily_legislation_scheduler())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(
    title="KMM Sys • Assistente Fiscal Chat-First",
    description="API e interface Chat-First com Function Calling determinístico para operação fiscal (NF-e, NFC-e, NFS-e).",
    version="0.3.0",
    lifespan=lifespan,
)


@app.exception_handler(HTTPException)
async def friendly_http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "friendly_title": "Não foi possível concluir a operação",
            "suggestion": "Verifique os dados enviados ou pergunte ao Assistente Fiscal no chat.",
            "status_code": exc.status_code,
        },
    )

auth_db.init_db()
init_app_db()
init_chat_db()
run_sefaz_scraper(include_live=False)
run_faq_scraper()

if FRONTEND_ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS), name="assets")
elif STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(settings_router)
app.include_router(review_router)
app.include_router(dashboard_router)
app.include_router(enterprise_router)
app.include_router(ai_router)
app.include_router(fiscal_tables_router)
app.include_router(cavok_dictionary_router)


def _spa_or_legacy(legacy_file: str) -> FileResponse:
    dist_index = FRONTEND_DIST / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    return FileResponse(WEB_DIR / legacy_file)


@app.get("/", include_in_schema=False)
def serve_index(request: Request):
    """Entrega a página principal, redirecionando para o login se necessário."""
    if get_optional_user_id(request) is None:
        return RedirectResponse(url="/login")
    return _spa_or_legacy("index.html")


@app.get("/login", include_in_schema=False)
def serve_login(request: Request):
    if get_optional_user_id(request) is not None:
        return RedirectResponse(url="/")
    return _spa_or_legacy("login.html")


@app.get("/register", include_in_schema=False)
def serve_register(request: Request):
    if get_optional_user_id(request) is not None:
        return RedirectResponse(url="/")
    return _spa_or_legacy("login.html")


@app.get("/forgot-password", include_in_schema=False)
def serve_forgot_password() -> FileResponse:
    return _spa_or_legacy("forgot-password.html")


@app.get("/reset-password", include_in_schema=False)
def serve_reset_password() -> FileResponse:
    return _spa_or_legacy("reset-password.html")


@app.get("/health")
def healthcheck() -> dict[str, str]:
    """Verifica a disponibilidade do serviço."""
    return {"status": "ok"}


@app.get("/health/details")
def healthcheck_details() -> dict[str, object]:
    """Verifica a disponibilidade do serviço e estatísticas básicas."""
    from app.data.fiscal_tables import NCM_LOCAL_TABLE, UF_TAXPAYER_PORTALS

    return {
        "status": "ok",
        "ncm_count": len(NCM_LOCAL_TABLE),
        "uf_portals_count": len(UF_TAXPAYER_PORTALS),
        "scraper_interval_seconds": 7200,
    }
