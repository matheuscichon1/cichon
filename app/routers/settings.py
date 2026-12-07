"""Rotas de configurações da conta: empresas (Multi-CNPJ) e Certificado Digital A1."""

from __future__ import annotations

from datetime import date
import imaplib
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.agent.store import (
    delete_a1_certificate,
    get_a1_certificate_metadata,
    save_a1_certificate,
)
from app.auth.db import get_conn
from app.dependencies import require_current_user
from app.governance import get_access_context, require_admin
from app.legal_knowledge import (
    LEGAL_NORM_TYPES,
    ingerir_legislacao_oficial,
    init_legal_schema,
)
from app.routers.enterprise import _ensure_tables
from app.worker_imap_fiscal import (
    get_imap_settings,
    save_imap_settings,
    test_imap_connection,
)

router = APIRouter(prefix="/api/settings", tags=["Configurações Fiscais"])

MAX_PFX_BYTES = 5 * 1024 * 1024
MAX_LEGAL_PDF_BYTES = 25 * 1024 * 1024


@router.get("/overview")
def settings_overview(user_id: int = Depends(require_current_user)):
    """Retorna empresas cadastradas e metadados seguros do Certificado Digital A1."""
    _ensure_tables()
    with get_conn() as conn:
        companies = conn.execute(
            """
            SELECT id, cnpj, razao_social, uf, regime_tributario,
                   atividade_principal, regras_especificas, access_profile, created_at
            FROM companies WHERE user_id = ? ORDER BY razao_social ASC
            """,
            (user_id,),
        ).fetchall()
    return {
        "certificate_a1": get_a1_certificate_metadata(user_id),
        "companies": [dict(r) for r in companies],
        "access_profile": get_access_context(user_id).profile,
    }


@router.post("/certificate")
async def upload_a1_certificate(
    file: UploadFile = File(..., description="Arquivo do Certificado Digital A1 (.pfx ou .p12)"),
    password: str = Form(..., description="Senha do certificado A1 (armazenada cifrada no servidor)"),
    company_cnpj: str = Form(default=""),
    user_id: int = Depends(require_current_user),
):
    """Recebe, valida e armazena o Certificado Digital A1 cifrado fora do alcance do LLM."""
    require_admin(user_id)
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
    require_admin(user_id)
    removed = delete_a1_certificate(user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Nenhum certificado A1 configurado.")
    return {"status": "ok"}


def _official_legal_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host.endswith(".gov.br") or host == "gov.br"
    )


@router.get("/base-legal")
def list_indexed_legislation(user_id: int = Depends(require_current_user)):
    """Lista normas ativas indexadas na base jurídica."""
    reference = date.today().isoformat()
    with get_conn() as conn:
        init_legal_schema(conn)
        rows = conn.execute(
            """
            SELECT id, tipo, numero, ano, titulo, esfera, uf, inicio_vigencia,
                   fim_vigencia, status_vigencia, url_oficial, atualizado_em
            FROM legislacao_normas
            WHERE status_vigencia IN ('VIGENTE', 'PARCIALMENTE_REVOGADA')
              AND inicio_vigencia <= ?
              AND (fim_vigencia IS NULL OR fim_vigencia >= ?)
            ORDER BY ano DESC, numero DESC
            """,
            (reference, reference),
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/base-legal")
@router.post("/legislation/ingest", include_in_schema=False)
async def ingest_official_legislation(
    url_oficial: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    tipo: str = Form(...),
    numero: str = Form(...),
    ano: int = Form(...),
    titulo: str = Form(...),
    esfera: str = Form(default="FEDERAL"),
    uf: str | None = Form(default=None),
    data_publicacao: date = Form(...),
    inicio_vigencia: date = Form(...),
    user_id: int = Depends(require_current_user),
):
    """Ingere URL oficial ou PDF normativo na base de legislação."""
    require_admin(user_id)
    clean_url = url_oficial.strip()
    if file is None and (not clean_url or not _official_legal_url(clean_url)):
        raise HTTPException(status_code=400, detail="Informe uma URL oficial HTTPS de domínio .gov.br.")
    if clean_url and not _official_legal_url(clean_url):
        raise HTTPException(status_code=400, detail="A fonte deve usar HTTPS em domínio oficial .gov.br.")
    filename = file.filename if file else ""
    pdf_content: bytes | None = None
    if file is not None:
        if not (filename or "").lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Envie um arquivo normativo .pdf.")
        pdf_content = await file.read()
        if not pdf_content or len(pdf_content) > MAX_LEGAL_PDF_BYTES:
            raise HTTPException(status_code=400, detail="PDF vazio ou maior que 25 MiB.")
    metadata = {
        "tipo": tipo.strip().upper(),
        "numero": numero.strip(),
        "ano": ano,
        "titulo": titulo.strip(),
        "esfera": esfera.strip().upper(),
        "uf": uf.strip().upper() if uf and uf.strip() else None,
        "data_publicacao": data_publicacao.isoformat(),
        "inicio_vigencia": inicio_vigencia.isoformat(),
        "status_vigencia": "VIGENTE",
        "url_oficial": clean_url or f"upload://{filename}",
        "formato": "pdf" if pdf_content is not None else "",
    }
    if not metadata["titulo"] or not metadata["numero"] or not metadata["tipo"]:
        raise HTTPException(status_code=400, detail="Preencha tipo, número e título da norma.")
    if metadata["tipo"] not in LEGAL_NORM_TYPES:
        raise HTTPException(status_code=400, detail="Tipo de norma não suportado.")
    if metadata["esfera"] not in {"FEDERAL", "NACIONAL", "ESTADUAL"}:
        raise HTTPException(status_code=400, detail="Esfera da norma inválida.")
    if ano < 1800 or ano > 9999:
        raise HTTPException(status_code=400, detail="Ano da norma inválido.")
    try:
        return ingerir_legislacao_oficial(metadata, pdf_content)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/imap/{company_id}")
def read_imap_settings(company_id: int, user_id: int = Depends(require_current_user)):
    require_admin(user_id)
    _ensure_tables()
    with get_conn() as conn:
        company = conn.execute(
            "SELECT id, razao_social FROM companies WHERE id = ? AND user_id = ?",
            (company_id, user_id),
        ).fetchone()
    if company is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    settings = get_imap_settings(user_id, company_id)
    return settings or {
        "empresa_id": company_id,
        "empresa": company["razao_social"],
        "host": "",
        "porta": 993,
        "usuario": "",
        "pasta": "INBOX",
        "ativo": False,
        "senha_configurada": False,
    }


@router.put("/imap/{company_id}")
def update_imap_settings(
    company_id: int,
    host: str = Form(...),
    port: int = Form(...),
    username: str = Form(...),
    password: str = Form(default=""),
    monitored_folder: str = Form(default="INBOX"),
    active: bool = Form(default=False),
    user_id: int = Depends(require_current_user),
):
    require_admin(user_id)
    try:
        return save_imap_settings(
            user_id=user_id,
            company_id=company_id,
            host=host,
            port=port,
            username=username,
            password=password,
            monitored_folder=monitored_folder,
            active=active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/imap/test")
def test_imap_settings(
    host: str = Form(...),
    port: int = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    monitored_folder: str = Form(default="INBOX"),
    user_id: int = Depends(require_current_user),
):
    require_admin(user_id)
    try:
        test_imap_connection(host, port, username, password, monitored_folder)
    except (OSError, TimeoutError, imaplib.IMAP4.error) as exc:
        raise HTTPException(status_code=400, detail="Não foi possível conectar à caixa IMAP.") from exc
    return {"status": "ok", "message": "Conexão IMAP testada com sucesso."}
