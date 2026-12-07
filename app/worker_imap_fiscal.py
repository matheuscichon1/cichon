"""Coleta agendada de documentos fiscais anexados a caixas IMAP."""

from __future__ import annotations

from email import policy
from email.parser import BytesParser
import hashlib
import imaplib
import io
import logging
import zipfile
from typing import Any, Callable

from app.agent.store import _seal_bytes, _unseal_bytes
from app.auth.db import get_conn
from app.models import ParsedInvoice
from app.parsers import parse_invoice_xml
from app.storage import init_app_db, save_batch_report
from app.validators import review_batch

logger = logging.getLogger("cichon.worker_imap_fiscal")
MAX_XML_BYTES = 10 * 1024 * 1024
MAX_ZIP_BYTES = 25 * 1024 * 1024
MAX_ZIP_XML_BYTES = 50 * 1024 * 1024
MAX_XML_FILES_PER_ZIP = 100
IMAP_TIMEOUT_SECONDS = 30


def init_imap_schema() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS company_imap_settings (
                company_id INTEGER PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL,
                host TEXT NOT NULL,
                port INTEGER NOT NULL,
                username TEXT NOT NULL,
                password_encrypted BLOB NOT NULL,
                monitored_folder TEXT NOT NULL DEFAULT 'INBOX',
                active INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ingested_xml_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                document_key TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                UNIQUE(company_id, document_key)
            )
            """
        )


def save_imap_settings(
    *,
    user_id: int,
    company_id: int,
    host: str,
    port: int,
    username: str,
    password: str,
    monitored_folder: str = "INBOX",
    active: bool = False,
) -> dict[str, Any]:
    init_imap_schema()
    clean_host = host.strip()
    clean_username = username.strip()
    clean_folder = monitored_folder.strip() or "INBOX"
    if not clean_host or not clean_username or not (1 <= port <= 65535):
        raise ValueError("Host, usuário e porta IMAP válida são obrigatórios.")
    with get_conn() as conn:
        company = conn.execute(
            "SELECT id FROM companies WHERE id = ? AND user_id = ?",
            (company_id, user_id),
        ).fetchone()
        if company is None:
            raise ValueError("Empresa não encontrada.")
        existing = conn.execute(
            "SELECT password_encrypted FROM company_imap_settings WHERE company_id = ?",
            (company_id,),
        ).fetchone()
        if password:
            sealed_password = _seal_bytes(password.encode("utf-8"))
        elif existing is not None:
            sealed_password = existing["password_encrypted"]
        else:
            raise ValueError("Informe a senha da caixa IMAP.")
        conn.execute(
            """
            INSERT INTO company_imap_settings (
                company_id, user_id, host, port, username, password_encrypted,
                monitored_folder, active, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%s','now'))
            ON CONFLICT(company_id) DO UPDATE SET
                user_id=excluded.user_id, host=excluded.host, port=excluded.port,
                username=excluded.username, password_encrypted=excluded.password_encrypted,
                monitored_folder=excluded.monitored_folder, active=excluded.active,
                updated_at=excluded.updated_at
            """,
            (
                company_id,
                user_id,
                clean_host,
                port,
                clean_username,
                sealed_password,
                clean_folder,
                1 if active else 0,
            ),
        )
    return {"empresa_id": company_id, "host": clean_host, "porta": port,
            "usuario": clean_username, "pasta": clean_folder, "ativo": active}


def get_imap_settings(user_id: int, company_id: int) -> dict[str, Any] | None:
    init_imap_schema()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT s.company_id, s.host, s.port, s.username, s.monitored_folder,
                   s.active, c.razao_social
            FROM company_imap_settings s
            JOIN companies c ON c.id = s.company_id
            WHERE s.company_id = ? AND s.user_id = ? AND c.user_id = ?
            """,
            (company_id, user_id, user_id),
        ).fetchone()
    if row is None:
        return None
    return {
        "empresa_id": int(row["company_id"]),
        "empresa": row["razao_social"],
        "host": row["host"],
        "porta": int(row["port"]),
        "usuario": row["username"],
        "pasta": row["monitored_folder"],
        "ativo": bool(row["active"]),
        "senha_configurada": True,
    }


def _get_active_mailboxes() -> list[dict[str, Any]]:
    init_imap_schema()
    with get_conn() as conn:
        return [
            dict(row)
            for row in conn.execute(
                """
                SELECT company_id, user_id, host, port, username,
                       password_encrypted, monitored_folder
                FROM company_imap_settings WHERE active = 1
                """
            ).fetchall()
        ]


def test_imap_connection(
    host: str,
    port: int,
    username: str,
    password: str,
    monitored_folder: str = "INBOX",
    *,
    imap_factory: Callable[..., Any] | None = None,
) -> bool:
    factory = imap_factory or imaplib.IMAP4_SSL
    client = factory(host, port, timeout=IMAP_TIMEOUT_SECONDS)
    try:
        client.login(username, password)
        status, _ = client.select(monitored_folder, readonly=True)
        if status != "OK":
            raise ConnectionError("A pasta IMAP não pôde ser aberta.")
        return True
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            logger.debug("Falha ao encerrar a conexão de teste IMAP.")


def _extract_xml_attachments(message_bytes: bytes) -> tuple[list[tuple[str, bytes]], list[str]]:
    message = BytesParser(policy=policy.default).parsebytes(message_bytes)
    xml_files: list[tuple[str, bytes]] = []
    errors: list[str] = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        if not filename:
            continue
        lower = filename.lower()
        if not lower.endswith((".xml", ".zip")):
            continue
        content = part.get_payload(decode=True) or b""
        if lower.endswith(".xml"):
            if len(content) > MAX_XML_BYTES:
                errors.append(f"{filename}: arquivo excede 10 MiB.")
            elif content:
                xml_files.append((filename, content))
            else:
                errors.append(f"{filename}: anexo vazio.")
            continue
        if len(content) > MAX_ZIP_BYTES:
            errors.append(f"{filename}: ZIP excede 25 MiB.")
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                total_xml_size = 0
                xml_count = 0
                for member in archive.infolist():
                    if member.is_dir() or not member.filename.lower().endswith(".xml"):
                        continue
                    if xml_count >= MAX_XML_FILES_PER_ZIP:
                        errors.append(f"{filename}: ZIP contém mais de 100 XMLs.")
                        break
                    if member.file_size > MAX_XML_BYTES:
                        errors.append(f"{filename}/{member.filename}: arquivo excede 10 MiB.")
                        continue
                    if total_xml_size + member.file_size > MAX_ZIP_XML_BYTES:
                        errors.append(f"{filename}: XMLs extraídos excedem 50 MiB.")
                        break
                    total_xml_size += member.file_size
                    xml_count += 1
                    try:
                        xml_files.append(
                            (member.filename, archive.read(member))
                        )
                    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                        errors.append(f"{filename}/{member.filename}: {exc}")
        except (zipfile.BadZipFile, OSError) as exc:
            errors.append(f"{filename}: ZIP inválido ({exc}).")
    return xml_files, errors


def ingerir_documento_ou_evento_xml(
    *,
    company_id: int,
    user_id: int,
    filename: str,
    content: bytes,
) -> dict[str, Any]:
    """Valida e persiste XML com deduplicação por chave fiscal ou conteúdo."""
    init_app_db()
    init_imap_schema()
    _root, invoice = parse_invoice_xml(content, filename=filename)
    report = review_batch([(filename, content)])
    content_hash = hashlib.sha256(content).hexdigest()
    document_key = invoice.access_key or content_hash
    parsed: dict[str, ParsedInvoice] = {filename: invoice}
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        exists = conn.execute(
            """
            SELECT 1 FROM ingested_xml_documents
            WHERE company_id = ? AND document_key = ?
            """,
            (company_id, document_key),
        ).fetchone()
        if exists is not None:
            return {"status": "duplicado", "chave": document_key}
        if invoice.access_key:
            already_analyzed = conn.execute(
                """
                SELECT 1 FROM analyzed_notes
                WHERE user_id = ? AND chave_acesso = ? LIMIT 1
                """,
                (user_id, invoice.access_key),
            ).fetchone()
            if already_analyzed is not None:
                conn.execute(
                    """
                    INSERT INTO ingested_xml_documents (
                        company_id, user_id, document_key, content_hash, created_at
                    ) VALUES (?, ?, ?, ?, strftime('%s','now'))
                    """,
                    (company_id, user_id, document_key, content_hash),
                )
                return {"status": "duplicado", "chave": document_key}
        save_batch_report(
            user_id,
            report,
            parsed_invoices=parsed,
            connection=conn,
        )
        conn.execute(
            """
            INSERT INTO ingested_xml_documents (
                company_id, user_id, document_key, content_hash, created_at
            ) VALUES (?, ?, ?, ?, strftime('%s','now'))
            """,
            (company_id, user_id, document_key, content_hash),
        )
    return {"status": "ingerido", "chave": document_key}


def _process_message(
    client: Any,
    message_id: bytes,
    *,
    company_id: int,
    user_id: int,
) -> tuple[bool, int]:
    status, fetched = client.fetch(message_id, "(BODY.PEEK[])")
    if status != "OK":
        raise ConnectionError(f"Falha ao buscar mensagem {message_id.decode(errors='ignore')}.")
    message_bytes = next(
        (item[1] for item in fetched if isinstance(item, tuple) and isinstance(item[1], bytes)),
        None,
    )
    if message_bytes is None:
        raise ValueError("Mensagem IMAP sem conteúdo legível.")
    attachments, extraction_errors = _extract_xml_attachments(message_bytes)
    if not attachments and not extraction_errors:
        return False, 0
    failed = bool(extraction_errors)
    processed = 0
    for filename, xml_bytes in attachments:
        try:
            ingerir_documento_ou_evento_xml(
                company_id=company_id,
                user_id=user_id,
                filename=filename,
                content=xml_bytes,
            )
            processed += 1
        except Exception as exc:
            failed = True
            logger.exception(
                "Falha ao ingerir anexo XML %s da empresa %s: %s",
                filename,
                company_id,
                exc,
            )
    for error in extraction_errors:
        logger.error("Falha ao extrair anexo da empresa %s: %s", company_id, error)
    if not failed:
        status, _ = client.store(message_id, "+FLAGS", "\\Seen")
        if status != "OK":
            raise ConnectionError("O e-mail foi processado, mas não pôde ser marcado como lido.")
    return not failed, processed


def process_imap_mailbox(
    mailbox: dict[str, Any],
    *,
    imap_factory: Callable[..., Any] | None = None,
) -> dict[str, int]:
    factory = imap_factory or imaplib.IMAP4_SSL
    client = factory(
        str(mailbox["host"]),
        int(mailbox["port"]),
        timeout=IMAP_TIMEOUT_SECONDS,
    )
    stats = {"emails": 0, "anexos": 0, "falhas": 0}
    try:
        client.login(
            str(mailbox["username"]),
            _unseal_bytes(bytes(mailbox["password_encrypted"])).decode("utf-8"),
        )
        status, _ = client.select(str(mailbox["monitored_folder"]))
        if status != "OK":
            raise ConnectionError("A pasta monitorada não pôde ser aberta.")
        status, data = client.search(None, "UNSEEN")
        if status != "OK":
            raise ConnectionError("Falha ao buscar e-mails não lidos.")
        message_ids = (data[0] or b"").split()
        for message_id in message_ids:
            try:
                _, count = _process_message(
                    client,
                    message_id,
                    company_id=int(mailbox["company_id"]),
                    user_id=int(mailbox["user_id"]),
                )
                stats["emails"] += 1
                stats["anexos"] += count
            except Exception:
                stats["falhas"] += 1
                logger.exception(
                    "Falha ao processar e-mail %s da empresa %s.",
                    message_id.decode(errors="ignore"),
                    mailbox["company_id"],
                )
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            logger.debug("Falha ao encerrar conexão IMAP da empresa %s.", mailbox["company_id"])
    return stats


def process_active_mailboxes() -> dict[str, int]:
    totals = {"caixas": 0, "emails": 0, "anexos": 0, "falhas": 0}
    for mailbox in _get_active_mailboxes():
        totals["caixas"] += 1
        try:
            result = process_imap_mailbox(mailbox)
            for key in ("emails", "anexos", "falhas"):
                totals[key] += result[key]
        except Exception:
            totals["falhas"] += 1
            logger.exception("Falha ao executar worker IMAP da empresa %s.", mailbox["company_id"])
    return totals
