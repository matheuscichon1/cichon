"""Rotas corporativas: API Keys para ERPs, Cadastro Multi-CNPJ e Histórico de Auditoria."""

from __future__ import annotations

import hashlib
import os
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException

from app.auth.db import get_conn
from app.dependencies import require_current_user
from app.governance import require_admin
from app.schemas.enterprise import ApiKeyCreate, CompanyCreate

router = APIRouter(prefix="/api/enterprise", tags=["Corporativo & ERP"])


def _ensure_tables() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                key_prefix TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                cnpj TEXT NOT NULL,
                razao_social TEXT NOT NULL,
                uf TEXT NOT NULL DEFAULT 'SP',
                regime_tributario TEXT NOT NULL DEFAULT 'Simples Nacional',
                created_at REAL NOT NULL,
                UNIQUE(user_id, cnpj)
            )
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(companies)").fetchall()}
        if "atividade_principal" not in cols:
            conn.execute("ALTER TABLE companies ADD COLUMN atividade_principal TEXT NOT NULL DEFAULT ''")
        if "regras_especificas" not in cols:
            conn.execute("ALTER TABLE companies ADD COLUMN regras_especificas TEXT NOT NULL DEFAULT ''")
        if "access_profile" not in cols:
            conn.execute("ALTER TABLE companies ADD COLUMN access_profile TEXT NOT NULL DEFAULT 'ADMIN'")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS webhooks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                event TEXT NOT NULL DEFAULT 'sefaz_nt_updated',
                created_at REAL NOT NULL
            )
            """
        )


def resolve_user_by_api_key(raw_key: str) -> int | None:
    """Valida uma X-API-Key e retorna o user_id correspondente."""
    _ensure_tables()
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    with get_conn() as conn:
        row = conn.execute("SELECT user_id FROM api_keys WHERE key_hash = ?", (key_hash,)).fetchone()
    return int(row["user_id"]) if row else None


@router.post("/api-keys")
def create_api_key(payload: ApiKeyCreate, user_id: int = Depends(require_current_user)):
    """Gera uma nova chave de API (X-API-Key) para integração com ERPs."""
    _ensure_tables()
    raw_key = f"cichon_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    prefix = raw_key[:14] + "..."
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO api_keys (user_id, name, key_prefix, key_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, payload.name.strip() or "ERP", prefix, key_hash, time.time()),
        )
    return {"name": payload.name, "api_key": raw_key, "prefix": prefix}


@router.get("/api-keys")
def list_api_keys(user_id: int = Depends(require_current_user)):
    """Lista as chaves de API do usuário (mascaradas)."""
    _ensure_tables()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, key_prefix, created_at FROM api_keys WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/companies")
def create_company(payload: CompanyCreate, user_id: int = Depends(require_current_user)):
    """Cadastra uma empresa/CNPJ cliente para organização multi-CNPJ."""
    require_admin(user_id)
    _ensure_tables()
    cnpj_digits = "".join(ch for ch in payload.cnpj if ch.isdigit())
    if len(cnpj_digits) != 14:
        raise HTTPException(status_code=400, detail="CNPJ deve conter 14 dígitos.")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO companies (
                user_id, cnpj, razao_social, uf, regime_tributario,
                atividade_principal, regras_especificas, created_at, access_profile
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, cnpj) DO UPDATE SET
                razao_social=excluded.razao_social,
                uf=excluded.uf,
                regime_tributario=excluded.regime_tributario,
                atividade_principal=excluded.atividade_principal,
                regras_especificas=excluded.regras_especificas
            """,
            (
                user_id,
                cnpj_digits,
                payload.razao_social.strip(),
                payload.uf.upper()[:2],
                payload.regime_tributario,
                payload.atividade_principal.strip(),
                payload.regras_especificas.strip(),
                time.time(),
                payload.access_profile,
            ),
        )
    return {
        "status": "ok",
        "cnpj": cnpj_digits,
        "razao_social": payload.razao_social.strip(),
        "access_profile": payload.access_profile,
    }


@router.get("/companies")
def list_companies(user_id: int = Depends(require_current_user)):
    """Lista as empresas/CNPJs cadastradas pelo usuário."""
    _ensure_tables()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, cnpj, razao_social, uf, regime_tributario,
                   atividade_principal, regras_especificas, access_profile, created_at
            FROM companies WHERE user_id = ? ORDER BY razao_social ASC
            """,
            (user_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/webhooks")
def register_webhook(url: str, event: str = "sefaz_nt_updated", user_id: int = Depends(require_current_user)):
    """Cadastra um webhook para notificar ERPs sobre novas Notas Técnicas ou revisões."""
    _ensure_tables()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL do webhook deve iniciar com http:// ou https://.")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO webhooks (user_id, url, event, created_at) VALUES (?, ?, ?, ?)",
            (user_id, url.strip(), event.strip(), time.time()),
        )
    return {"status": "ok", "url": url.strip(), "event": event.strip()}


@router.get("/webhooks")
def list_webhooks(user_id: int = Depends(require_current_user)):
    """Lista os webhooks cadastrados pelo usuário."""
    _ensure_tables()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, url, event, created_at FROM webhooks WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/admin/users")
def admin_list_users(user_id: int = Depends(require_current_user)):
    """Acesso Admin: lista todos os usuários cadastrados (sem expor senhas)."""
    admin_emails = {"matheus.cichon@cavoktecnologia.com"} | {
        e.strip().lower()
        for e in os.getenv("ADMIN_EMAILS", "").split(",")
        if e.strip()
    }
    with get_conn() as conn:
        me = conn.execute("SELECT id, email FROM users WHERE id = ?", (user_id,)).fetchone()
        if not me or me["email"].lower() not in admin_emails:
            raise HTTPException(status_code=403, detail="Acesso restrito ao administrador.")
        rows = conn.execute(
            """
            SELECT u.id, u.name, u.email, u.created_at,
                   COALESCE(GROUP_CONCAT(c.razao_social || ' (' || c.cnpj || ')', ', '), '-') AS company
            FROM users u
            LEFT JOIN companies c ON c.user_id = u.id
            GROUP BY u.id
            ORDER BY u.id DESC
            """
        ).fetchall()
    return {"total": len(rows), "items": [dict(r) for r in rows]}


@router.get("/admin/summary")
def admin_summary(user_id: int = Depends(require_current_user)):
    """Resumo administrativo: totais de usuários, empresas, API keys e webhooks."""
    _ensure_tables()
    admin_emails = {"matheus.cichon@cavoktecnologia.com"} | {
        e.strip().lower()
        for e in os.getenv("ADMIN_EMAILS", "").split(",")
        if e.strip()
    }
    with get_conn() as conn:
        me = conn.execute("SELECT id, email FROM users WHERE id = ?", (user_id,)).fetchone()
        if not me or me["email"].lower() not in admin_emails:
            raise HTTPException(status_code=403, detail="Acesso restrito ao administrador.")
        users_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        companies_count = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        keys_count = conn.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0]
        webhooks_count = conn.execute("SELECT COUNT(*) FROM webhooks").fetchone()[0]
    return {
        "users_count": users_count,
        "companies_count": companies_count,
        "api_keys_count": keys_count,
        "webhooks_count": webhooks_count,
        "scraper_interval_seconds": 7200,
    }
