"""Envio de email transacional via SMTP (servidor gratuito configurável).

Suporta qualquer provedor SMTP. Recomendado o uso do Brevo (antigo Sendinblue),
que oferece plano gratuito de 300 emails/dia sem precisar de cartão de crédito:
https://www.brevo.com

Configuração via variáveis de ambiente (veja .env.example):
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_USE_TLS

Se as variáveis não estiverem configuradas, os emails são apenas registrados
no console (modo de desenvolvimento), para não travar o fluxo localmente.
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger("cichon.email")


class EmailConfig:
    def __init__(self) -> None:
        self.host = os.getenv("SMTP_HOST", "")
        self.port = int(os.getenv("SMTP_PORT", "587"))
        self.user = os.getenv("SMTP_USER", "")
        self.password = os.getenv("SMTP_PASSWORD", "")
        self.sender = os.getenv("SMTP_FROM", self.user or "no-reply@cichon.local")
        self.use_tls = os.getenv("SMTP_USE_TLS", "true").lower() != "false"
        self.app_base_url = os.getenv("APP_BASE_URL", "http://127.0.0.1:8000")

    @property
    def configured(self) -> bool:
        return bool(self.host and self.user and self.password)


def send_email(to: str, subject: str, html_body: str, text_body: str | None = None) -> bool:
    """Envia um email. Retorna True se enviado (ou simulado em modo dev)."""
    config = EmailConfig()

    if not config.configured:
        logger.warning(
            "SMTP não configurado — email simulado.\nPara: %s\nAssunto: %s\nCorpo:\n%s",
            to,
            subject,
            text_body or html_body,
        )
        return True

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.sender
    message["To"] = to
    message.set_content(text_body or "Seu cliente de email não suporta HTML.")
    message.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(config.host, config.port, timeout=10) as server:
            if config.use_tls:
                server.starttls()
            server.login(config.user, config.password)
            server.send_message(message)
        return True
    except (smtplib.SMTPException, OSError):
        logger.exception("Falha ao enviar email para %s", to)
        return False


def send_password_reset_email(to: str, name: str, token: str) -> bool:
    config = EmailConfig()
    reset_link = f"{config.app_base_url}/reset-password?token={token}"

    html_body = f"""
    <div style="font-family: Inter, Arial, sans-serif; max-width: 480px; margin: 0 auto;
                background:#0f172a; color:#f1f5f9; padding: 32px; border-radius: 12px;">
      <h2 style="color:#3b82f6; margin-top:0;">Revisor de Notas Fiscais</h2>
      <p>Olá, {name},</p>
      <p>Recebemos uma solicitação para redefinir sua senha. Clique no botão abaixo
         para criar uma nova senha. Este link expira em 1 hora.</p>
      <p style="text-align:center; margin: 28px 0;">
        <a href="{reset_link}"
           style="background:#3b82f6; color:#fff; padding:12px 24px; border-radius:8px;
                  text-decoration:none; font-weight:600;">Redefinir senha</a>
      </p>
      <p style="color:#94a3b8; font-size:13px;">Se você não solicitou isso, ignore este email.</p>
      <p style="color:#94a3b8; font-size:12px;">Ou copie e cole este link no navegador:<br>{reset_link}</p>
    </div>
    """
    text_body = (
        f"Ola, {name},\n\n"
        "Recebemos uma solicitacao para redefinir sua senha.\n"
        f"Acesse o link abaixo para criar uma nova senha (valido por 1 hora):\n{reset_link}\n\n"
        "Se voce nao solicitou isso, ignore este email."
    )
    return send_email(to, "Redefinição de senha - Revisor de Notas Fiscais", html_body, text_body)
