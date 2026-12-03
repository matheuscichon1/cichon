"""Autenticação por e-mail e geração/envio automático de senha via SMTP."""

import hashlib
import os
import secrets
import smtplib
from email.message import EmailMessage

from pydantic import BaseModel

_USERS: dict[str, tuple[str, str]] = {}  # email -> (salt, password_hash)
_SESSIONS: dict[str, str] = {}  # token -> email


class AuthEmailRequest(BaseModel):
    """Solicitação de senha automática por e-mail."""

    email: str


class AuthLoginRequest(BaseModel):
    """Credenciais de login."""

    email: str
    password: str


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def is_smtp_configured() -> bool:
    """Verifica se um servidor SMTP gratuito (ex: Brevo, Resend, Gmail) está configurado."""
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASS"))


def send_password_email(recipient: str, password: str) -> bool:
    """Envia a senha gerada automaticamente usando SMTP configurado."""
    host = os.getenv("SMTP_HOST", "")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "")
    passwd = os.getenv("SMTP_PASS", "")
    sender = os.getenv("SMTP_FROM", user)

    msg = EmailMessage()
    msg["Subject"] = "Sua senha de acesso • kmmsys Revisor Automático"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(
        f"Olá,\n\nSua senha de acesso ao Revisor Automático kmmsys é: {password}\n\n"
        "Use seu e-mail e esta senha para entrar na plataforma."
    )

    with smtplib.SMTP(host, port, timeout=15) as server:
        server.starttls()
        server.login(user, passwd)
        server.send_message(msg)
    return True


def request_auto_password(email: str) -> dict[str, str | bool]:
    """Gera senha automática para o e-mail e envia via SMTP (ou retorna modo preview local)."""
    normalized = email.strip().lower()
    if "@" not in normalized or "." not in normalized.split("@")[-1]:
        raise ValueError("Informe um e-mail válido.")

    password = secrets.token_urlsafe(8)
    salt = secrets.token_hex(8)
    _USERS[normalized] = (salt, _hash_password(password, salt))

    if is_smtp_configured():
        send_password_email(normalized, password)
        return {
            "sent": True,
            "mode": "smtp",
            "message": f"Senha gerada e enviada automaticamente para {normalized}.",
        }

    return {
        "sent": False,
        "mode": "local_preview",
        "preview_password": password,
        "message": (
            "SMTP não configurado no .env (recomendado gratuito: Brevo smtp-relay.brevo.com:587 ou Resend). "
            f"Senha temporária para teste local: {password}"
        ),
    }


def authenticate_user(email: str, password: str) -> dict[str, str]:
    """Valida e-mail e senha e retorna token de sessão."""
    normalized = email.strip().lower()
    record = _USERS.get(normalized)
    if not record:
        raise ValueError("E-mail não cadastrado. Solicite a senha automática primeiro.")
    salt, expected_hash = record
    if _hash_password(password.strip(), salt) != expected_hash:
        raise ValueError("Senha incorreta.")
    token = secrets.token_hex(24)
    _SESSIONS[token] = normalized
    return {"email": normalized, "token": token, "message": f"Bem-vindo(a), {normalized}!"}
