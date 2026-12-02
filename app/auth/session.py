"""Sessão de login via cookie assinado (HMAC), sem dependências externas."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time

from fastapi import Request, Response

SESSION_COOKIE = "cichon_session"
SESSION_TTL = 60 * 60 * 24 * 7  # 7 dias

_SECRET = os.getenv("SESSION_SECRET", "")
if not _SECRET:
    # Gera uma chave aleatória por processo caso não configurada.
    # Em produção, defina SESSION_SECRET no ambiente para manter sessões entre reinícios.
    import secrets

    _SECRET = secrets.token_hex(32)


def _sign(value: str) -> str:
    mac = hmac.new(_SECRET.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{value}.{mac}"


def _unsign(signed: str) -> str | None:
    try:
        value, mac = signed.rsplit(".", 1)
    except ValueError:
        return None
    expected = hmac.new(_SECRET.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, mac):
        return None
    return value


def create_session_cookie(response: Response, user_id: int) -> None:
    payload = f"{user_id}:{int(time.time()) + SESSION_TTL}"
    encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("utf-8")
    signed = _sign(encoded)
    response.set_cookie(
        SESSION_COOKIE,
        signed,
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE)


def get_user_id_from_request(request: Request) -> int | None:
    signed = request.cookies.get(SESSION_COOKIE)
    if not signed:
        return None
    encoded = _unsign(signed)
    if encoded is None:
        return None
    try:
        payload = base64.urlsafe_b64decode(encoded.encode("utf-8")).decode("utf-8")
        user_id_str, expires_str = payload.split(":")
        user_id, expires = int(user_id_str), int(expires_str)
    except (ValueError, UnicodeDecodeError):
        return None
    if time.time() > expires:
        return None
    return user_id
