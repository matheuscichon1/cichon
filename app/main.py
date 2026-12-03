"""Aplicação FastAPI e servidor da interface Web do revisor de notas fiscais."""

<<<<<<< HEAD
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
=======
import difflib
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

<<<<<<< HEAD
from app.auth import db as auth_db
from app.auth.routes import router as auth_router
from app.dependencies import get_optional_user_id
from app.routers.ai import router as ai_router
from app.routers.dashboard import router as dashboard_router
from app.routers.enterprise import router as enterprise_router
from app.routers.fiscal_tables import router as fiscal_tables_router
from app.routers.review import router as review_router
from app.scrapers.faq_scraper import run_faq_scraper
from app.scrapers.sefaz_scraper import run_sefaz_scraper
from app.storage import init_app_db
=======
from app.assimilator import assimilate_erp_nfe_json
from app.auth import AuthEmailRequest, AuthLoginRequest, authenticate_user, request_auto_password
from app.db import is_supabase_configured, save_batch_to_supabase
from app.error_catalog import ERROR_CATALOG, ErrorCatalogEntry, lookup_error_code
from app.gazettes import GazetteSource, search_gazettes
from app.models import BatchReviewReport, ReviewReport
from app.samples import SAMPLES
from app.tax_legislation import UF_TAX_RULES, UfTaxRule, get_uf_tax_rule, list_uf_tax_rules
from app.tax_reform import TAX_REFORM_NOTES, TaxReformNote
from app.validators import review_batch
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)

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
<<<<<<< HEAD
    title="Revisor Automático de Notas Fiscais",
    description="API e interface Web para revisão estrutural, fiscal e matemática de XMLs de NF-e, NFC-e e NFS-e.",
    version="0.2.0",
    lifespan=lifespan,
)

auth_db.init_db()
init_app_db()
run_sefaz_scraper(include_live=False)
run_faq_scraper()

if FRONTEND_ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS), name="assets")
elif STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(auth_router)
app.include_router(review_router)
app.include_router(dashboard_router)
app.include_router(enterprise_router)
app.include_router(ai_router)
app.include_router(fiscal_tables_router)


def _spa_or_legacy(legacy_file: str) -> FileResponse:
    dist_index = FRONTEND_DIST / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    return FileResponse(WEB_DIR / legacy_file)
=======
    title="kmmsys • Revisor Automático",
    description="API e interface Web para revisão estrutural, fiscal e matemática de XMLs e JSONs fiscais.",
    version="0.3.0",
)


@app.exception_handler(HTTPException)
async def friendly_http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    """Padroniza retornos de erro com mensagem amigável e orientação ao usuário."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "friendly_title": "Não foi possível concluir a operação",
            "suggestion": "Verifique os dados enviados ou consulte o código de erro na barra de busca.",
            "status_code": exc.status_code,
        },
    )

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)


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


<<<<<<< HEAD
@app.get("/health/details")
def healthcheck_details() -> dict[str, object]:
    """Verifica a disponibilidade do serviço e estatísticas básicas."""
    from app.data.fiscal_tables import NCM_LOCAL_TABLE, UF_TAXPAYER_PORTALS

    return {
        "status": "ok",
        "ncm_count": len(NCM_LOCAL_TABLE),
        "uf_portals_count": len(UF_TAXPAYER_PORTALS),
        "scraper_interval_seconds": 7200,
=======
@app.post("/api/review", response_model=BatchReviewReport)
async def review_uploaded_xmls(
    files: list[UploadFile] = File(..., description="Um ou mais arquivos XML de NF-e ou NFS-e"),
    xsd: UploadFile | None = File(default=None, description="Arquivo XSD opcional para validação de schema"),
) -> BatchReviewReport:
    """Recebe XMLs via upload multipart e retorna o relatório consolidado de revisão."""
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo XML.")

    xsd_bytes: bytes | None = None
    if xsd is not None and xsd.filename:
        xsd_bytes = await xsd.read()
        if len(xsd_bytes) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo XSD excede o limite de 10 MB.")
        if not xsd_bytes.strip():
            xsd_bytes = None

    loaded_files: list[tuple[str, bytes]] = []
    for upload in files:
        content = await upload.read()
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"O arquivo '{upload.filename or 'sem_nome'}' excede o limite de 10 MB.",
            )
        loaded_files.append((upload.filename or "nota.xml", content))

    report = review_batch(loaded_files, xsd_bytes=xsd_bytes)
    save_batch_to_supabase(report, source="xml")
    return report


@app.post("/api/review/sample/{sample_id}", response_model=BatchReviewReport)
def review_sample(sample_id: str) -> BatchReviewReport:
    """Executa a revisão usando um dos XMLs de exemplo embutidos."""
    if sample_id == "todos":
        batch = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        return review_batch(batch)

    sample = SAMPLES.get(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Exemplo não encontrado.")

    filename, xml = sample
    return review_batch([(filename, xml.encode("utf-8"))])


def _build_batch_from_reports(reports: list[ReviewReport]) -> BatchReviewReport:
    """Consolida uma lista de ReviewReport em BatchReviewReport."""
    approved = sum(1 for r in reports if r.status == "aprovada")
    warning = sum(1 for r in reports if r.status == "aprovada_com_alertas")
    rejected = sum(1 for r in reports if r.status == "reprovada")
    total_issues = sum(len(r.issues) for r in reports)
    return BatchReviewReport(
        total_files=len(reports),
        approved_count=approved,
        warning_count=warning,
        rejected_count=rejected,
        total_issues=total_issues,
        reports=reports,
    )


@app.post("/api/import/json", response_model=BatchReviewReport)
async def import_json_report(
    file: UploadFile = File(..., description="Arquivo JSON de relatório exportado anteriormente"),
) -> BatchReviewReport:
    """Importa um relatório em JSON (lote, lista de notas ou nota única) para visualização."""
    content = await file.read()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo JSON excede o limite de 10 MB.")

    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=f"JSON inválido: {exc}") from exc

    if isinstance(payload, dict) and "reports" in payload:
        try:
            batch = BatchReviewReport.model_validate(payload)
            save_batch_to_supabase(batch, source="json")
            return batch
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Estrutura de lote JSON inválida: {exc}") from exc

    if isinstance(payload, list):
        try:
            reports = [ReviewReport.model_validate(item) for item in payload]
            batch = _build_batch_from_reports(reports)
            save_batch_to_supabase(batch, source="json")
            return batch
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Lista de relatórios JSON inválida: {exc}") from exc

    if isinstance(payload, dict) and ("items" in payload or "uf_emitente" in payload):
        batch = assimilate_erp_nfe_json(payload, filename=file.filename or "nota.json")
        save_batch_to_supabase(batch, source="json")
        return batch

    if isinstance(payload, dict):
        try:
            report = ReviewReport.model_validate(payload)
            batch = _build_batch_from_reports([report])
            save_batch_to_supabase(batch, source="json")
            return batch
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Relatório JSON inválido: {exc}") from exc

    raise HTTPException(status_code=400, detail="Formato JSON não reconhecido para importação.")


@app.get("/api/errors/{code}", response_model=ErrorCatalogEntry)
def get_error_explanation(code: str) -> ErrorCatalogEntry:
    """Retorna explicação amigável e orientação de correção para um código de erro."""
    entry = lookup_error_code(code)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"Código '{code}' não encontrado no catálogo. Tente códigos como 204, 564, 610 ou CHAVE_INVALIDA.",
        )
    return entry


@app.get("/api/db/status")
def get_db_status() -> dict[str, bool | str]:
    """Informa se a integração com o Supabase está configurada."""
    configured = is_supabase_configured()
    return {
        "supabase_configured": configured,
        "mode": "supabase" if configured else "local_memory",
    }


@app.get("/api/legislation", response_model=list[UfTaxRule])
def list_legislation() -> list[UfTaxRule]:
    """Lista o resumo da legislação tributária vigente por UF."""
    return list_uf_tax_rules()


@app.get("/api/legislation/{uf}", response_model=UfTaxRule)
def get_legislation_by_uf(uf: str) -> UfTaxRule:
    """Retorna a legislação tributária vigente da UF para entendimento do cliente."""
    rule = get_uf_tax_rule(uf)
    if rule is None:
        raise HTTPException(
            status_code=404,
            detail=f"UF '{uf}' não encontrada. Informe uma sigla válida (ex: SP, RJ, MG, PR, SC).",
        )
    return rule


@app.get("/api/gazettes", response_model=list[GazetteSource])
def get_gazettes(uf: str = "", q: str = "") -> list[GazetteSource]:
    """Busca fontes de Diários Oficiais dos Estados e Municípios."""
    return search_gazettes(uf=uf, query=q)


@app.get("/api/tax-reform", response_model=list[TaxReformNote])
def get_tax_reform_notes() -> list[TaxReformNote]:
    """Retorna a base de Notas Técnicas da Reforma Tributária (IBS, CBS e IS)."""
    return TAX_REFORM_NOTES


@app.post("/api/auth/request-password")
def auth_request_password(req: AuthEmailRequest) -> dict[str, str | bool]:
    """Gera e envia automaticamente senha para o e-mail informado."""
    try:
        return request_auto_password(req.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Falha ao enviar senha por e-mail via SMTP: {exc}",
        ) from exc


@app.post("/api/auth/login")
def auth_login(req: AuthLoginRequest) -> dict[str, str]:
    """Autentica usuário com e-mail e senha enviada."""
    try:
        return authenticate_user(req.email, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


CORRECTED_NOTES_MEMORY: list[dict[str, Any]] = []


class JsonFixRequest(BaseModel):
    """Requisição de comparação e aplicação de correção em JSON."""

    original: dict[str, Any]
    modified: dict[str, Any]


class JsonFixResponse(BaseModel):
    """Retorno com diff estilo Git e mensagem formal para contabilidade."""

    diff_lines: list[str]
    changed_fields_count: int
    accounting_message: str
    review: BatchReviewReport


@app.post("/api/json/apply-fix", response_model=JsonFixResponse)
def apply_json_fix(req: JsonFixRequest) -> JsonFixResponse:
    """Compara JSON original x corrigido estilo Git, aplica revisão e gera mensagem para contabilidade."""
    orig_lines = json.dumps(req.original, indent=2, ensure_ascii=False).splitlines()
    mod_lines = json.dumps(req.modified, indent=2, ensure_ascii=False).splitlines()
    diff = list(
        difflib.unified_diff(
            orig_lines,
            mod_lines,
            fromfile="original.json",
            tofile="corrigido.json",
            lineterm="",
        )
    )
    changed = sum(1 for line in diff if (line.startswith("+") or line.startswith("-")) and not line.startswith(("+++", "---")))

    review = assimilate_erp_nfe_json(req.modified, filename="corrigido.json")
    CORRECTED_NOTES_MEMORY.append(
        {
            "uf_emitente": req.modified.get("uf_emitente"),
            "uf_destinatario": req.modified.get("uf_destinatario"),
            "changed_lines": changed,
            "status": review.reports[0].status if review.reports else "aprovada",
        }
    )

    uf_e = req.modified.get("uf_emitente", "-")
    uf_d = req.modified.get("uf_destinatario", "-")
    total = req.modified.get("valor_total", "-")
    accounting_msg = (
        f"Prezados da Contabilidade, aplicamos {changed} ajuste(s) no JSON da nota "
        f"({uf_e} -> {uf_d}, valor total R$ {total}). "
        f"Status após validação automática kmmsys: {review.reports[0].status.upper()}. "
        "Solicitamos validação fiscal final para transmissão."
    )
    return JsonFixResponse(
        diff_lines=diff,
        changed_fields_count=changed,
        accounting_message=accounting_msg,
        review=review,
    )


class ChatRequest(BaseModel):
    """Pergunta enviada ao assistente tributário integrado."""

    message: str


@app.post("/api/assistant/chat")
def assistant_chat(req: ChatRequest) -> dict[str, str]:
    """IA integrada populada com legislações estaduais, catálogo de erros e notas corrigidas."""
    q = req.message.strip()
    q_upper = q.upper()

    # 1. Verifica se mencionou alguma UF
    for uf, rule in UF_TAX_RULES.items():
        if f" {uf} " in f" {q_upper} " or q_upper.endswith(uf):
            return {
                "reply": (
                    f"Sobre {rule.state_name} ({rule.uf}): a alíquota interna padrão de ICMS é {rule.icms_internal_rate}. "
                    f"{rule.client_explanation} {rule.difal_note}"
                )
            }

    # 2. Verifica se mencionou algum código de erro
    for code, entry in ERROR_CATALOG.items():
        if code in q_upper:
            return {
                "reply": f"Erro {entry.code} ({entry.title}): {entry.description} Como resolver: {entry.how_to_fix}"
            }

    # 2.5 Verifica se mencionou Reforma Tributária (IBS / CBS / IS)
    if any(term in q_upper for term in ("REFORMA", "IBS", "CBS", "CCLASSTRIB", "NT 2024", "NT 2025")):
        note = TAX_REFORM_NOTES[0]
        return {
            "reply": (
                f"{note.code} — {note.title} ({note.effective_period}): {note.summary} "
                f"Campos obrigatórios: {', '.join(note.required_fields)}."
            )
        }

    # 3. Usa memória de notas corrigidas
    if CORRECTED_NOTES_MEMORY and ("CORRIG" in q_upper or "HISTORICO" in q_upper or "NOTA" in q_upper):
        last = CORRECTED_NOTES_MEMORY[-1]
        return {
            "reply": (
                f"Tenho {len(CORRECTED_NOTES_MEMORY)} nota(s) corrigida(s) na base desta sessão. "
                f"A última foi {last['uf_emitente']} -> {last['uf_destinatario']} "
                f"({last['changed_lines']} linha(s) ajustada(s), status: {last['status']})."
            )
        }

    return {
        "reply": (
            "Posso ajudar com dúvidas sobre códigos de erro (ex: 564, 204, 610), "
            "legislação de qualquer estado (ex: SP, GO, PR, RJ) ou revisar ajustes do comparador JSON. "
            "Pergunte, por exemplo: 'Qual a regra de ICMS em SP?' ou 'Como resolver erro 564?'."
        )
>>>>>>> 2908841 (wip: salvar trabalho local antes de sincronizar)
    }
