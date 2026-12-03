"""Rotas corporativas: API Keys para ERPs, Cadastro Multi-CNPJ e Histórico de Auditoria."""

from __future__ import annotations

import hashlib
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth.db import get_conn
from app.dependencies import require_current_user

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


def resolve_user_by_api_key(raw_key: str) -> int | None:
    """Valida uma X-API-Key e retorna o user_id correspondente."""
    _ensure_tables()
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    with get_conn() as conn:
        row = conn.execute("SELECT user_id FROM api_keys WHERE key_hash = ?", (key_hash,)).fetchone()
    return int(row["user_id"]) if row else None


class ApiKeyCreate(BaseModel):
    name: str = "ERP Principal"


class CompanyCreate(BaseModel):
    cnpj: str
    razao_social: str
    uf: str = "SP"
    regime_tributario: str = "Simples Nacional"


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
    _ensure_tables()
    cnpj_digits = "".join(ch for ch in payload.cnpj if ch.isdigit())
    if len(cnpj_digits) != 14:
        raise HTTPException(status_code=400, detail="CNPJ deve conter 14 dígitos.")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO companies (user_id, cnpj, razao_social, uf, regime_tributario, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, cnpj_digits, payload.razao_social.strip(), payload.uf.upper()[:2], payload.regime_tributario, time.time()),
        )
    return {"status": "ok", "cnpj": cnpj_digits, "razao_social": payload.razao_social.strip()}


@router.get("/companies")
def list_companies(user_id: int = Depends(require_current_user)):
    """Lista as empresas/CNPJs cadastradas pelo usuário."""
    _ensure_tables()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, cnpj, razao_social, uf, regime_tributario, created_at FROM companies WHERE user_id = ? ORDER BY razao_social ASC",
            (user_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}
