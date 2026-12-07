"""Persistência de sessões de chat, anexos XML e Certificado Digital A1 isolados por usuário."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import time
import uuid
from typing import Any

from app.auth.db import DATA_DIR, get_conn

_KEY_FILE = DATA_DIR / ".a1_master.key"


def _master_key() -> bytes:
    """Obtém a chave mestra do servidor para cifrar certificados A1 fora do alcance do LLM."""
    env_secret = os.getenv("A1_ENCRYPTION_KEY") or os.getenv("SESSION_SECRET")
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()
    if _KEY_FILE.exists():
        raw = _KEY_FILE.read_bytes()
        if len(raw) >= 32:
            return raw[:32]
    key = secrets.token_bytes(32)
    try:
        _KEY_FILE.write_bytes(key)
        os.chmod(_KEY_FILE, 0o600)
    except OSError:
        pass
    return key


def _seal_bytes(plaintext: bytes) -> bytes:
    """Cifra autenticada (HMAC-SHA256 + keystream) em stdlib pura para segredos A1."""
    key = _master_key()
    nonce = secrets.token_bytes(16)
    enc_key = hmac.new(key, b"enc:" + nonce, hashlib.sha256).digest()
    mac_key = hmac.new(key, b"mac:" + nonce, hashlib.sha256).digest()

    out = bytearray(len(plaintext))
    counter = 0
    pos = 0
    while pos < len(plaintext):
        block = hmac.new(enc_key, counter.to_bytes(8, "big"), hashlib.sha256).digest()
        chunk = plaintext[pos : pos + len(block)]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ block[i]
        pos += len(chunk)
        counter += 1

    ciphertext = bytes(out)
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return nonce + tag + ciphertext


def _unseal_bytes(sealed: bytes) -> bytes:
    """Decifra payload selado validando integridade via HMAC."""
    if len(sealed) < 48:
        raise ValueError("Payload cifrado inválido.")
    key = _master_key()
    nonce = sealed[:16]
    tag = sealed[16:48]
    ciphertext = sealed[48:]
    enc_key = hmac.new(key, b"enc:" + nonce, hashlib.sha256).digest()
    mac_key = hmac.new(key, b"mac:" + nonce, hashlib.sha256).digest()
    expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Falha na verificação de integridade do certificado.")

    out = bytearray(len(ciphertext))
    counter = 0
    pos = 0
    while pos < len(ciphertext):
        block = hmac.new(enc_key, counter.to_bytes(8, "big"), hashlib.sha256).digest()
        chunk = ciphertext[pos : pos + len(block)]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ block[i]
        pos += len(chunk)
        counter += 1
    return bytes(out)


def init_chat_db() -> None:
    """Inicializa as tabelas de sessões de chat, mensagens, anexos e certificados A1."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_events_json TEXT NOT NULL DEFAULT '[]',
                rich_blocks_json TEXT NOT NULL DEFAULT '[]',
                followups_json TEXT NOT NULL DEFAULT '[]',
                attachments_json TEXT NOT NULL DEFAULT '[]',
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_attachments (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                session_id TEXT,
                filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                content_blob BLOB NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS a1_certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                company_cnpj TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL,
                subject_cn TEXT NOT NULL DEFAULT '',
                issuer_cn TEXT NOT NULL DEFAULT '',
                valid_until TEXT NOT NULL DEFAULT '',
                pfx_encrypted BLOB NOT NULL,
                password_encrypted BLOB NOT NULL,
                uploaded_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS learned_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                content_text TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empresa_id INTEGER,
                usuario_id INTEGER NOT NULL,
                conversa_id TEXT NOT NULL,
                prompt_usuario TEXT NOT NULL,
                tools_executadas TEXT NOT NULL DEFAULT '[]',
                latencia_ms INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            )
            """
        )


def create_chat_session(user_id: int, title: str = "Nova conversa") -> dict[str, Any]:
    init_chat_db()
    session_id = uuid.uuid4().hex
    now = time.time()
    clean_title = (title or "Nova conversa").strip()[:80] or "Nova conversa"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO chat_sessions (id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user_id, clean_title, now, now),
        )
    return {
        "id": session_id,
        "title": clean_title,
        "created_at": now,
        "updated_at": now,
    }


def list_chat_sessions(user_id: int, limit: int = 50) -> list[dict[str, Any]]:
    init_chat_db()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, s.updated_at,
                   (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
            FROM chat_sessions s
            WHERE s.user_id = ?
            ORDER BY s.updated_at DESC
            LIMIT ?
            """,
            (user_id, max(1, min(limit, 100))),
        ).fetchall()
    return [dict(r) for r in rows]


def get_chat_session(user_id: int, session_id: str) -> dict[str, Any] | None:
    init_chat_db()
    with get_conn() as conn:
        sess = conn.execute(
            "SELECT id, title, created_at, updated_at FROM chat_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if sess is None:
            return None
        msgs = conn.execute(
            """
            SELECT id, role, content, tool_events_json, rich_blocks_json,
                   followups_json, attachments_json, created_at
            FROM chat_messages
            WHERE session_id = ? AND user_id = ?
            ORDER BY id ASC
            """,
            (session_id, user_id),
        ).fetchall()

    parsed_msgs: list[dict[str, Any]] = []
    for m in msgs:
        parsed_msgs.append(
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"],
                "tool_events": json.loads(m["tool_events_json"] or "[]"),
                "rich_blocks": json.loads(m["rich_blocks_json"] or "[]"),
                "followups": json.loads(m["followups_json"] or "[]"),
                "attachments": json.loads(m["attachments_json"] or "[]"),
                "created_at": m["created_at"],
            }
        )
    return {**dict(sess), "messages": parsed_msgs}


def update_chat_session_title(user_id: int, session_id: str, title: str) -> bool:
    init_chat_db()
    clean_title = (title or "").strip()[:80]
    if not clean_title:
        return False
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (clean_title, time.time(), session_id, user_id),
        )
        return cur.rowcount > 0


def delete_chat_session(user_id: int, session_id: str) -> bool:
    init_chat_db()
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM chat_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        )
        return cur.rowcount > 0


def append_chat_message(
    user_id: int,
    session_id: str,
    role: str,
    content: str,
    *,
    tool_events: list[dict[str, Any]] | None = None,
    rich_blocks: list[dict[str, Any]] | None = None,
    followups: list[str] | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> int:
    init_chat_db()
    now = time.time()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO chat_messages (
                session_id, user_id, role, content,
                tool_events_json, rich_blocks_json, followups_json, attachments_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                user_id,
                role,
                content,
                json.dumps(tool_events or [], ensure_ascii=False),
                json.dumps(rich_blocks or [], ensure_ascii=False),
                json.dumps(followups or [], ensure_ascii=False),
                json.dumps(attachments or [], ensure_ascii=False),
                now,
            ),
        )
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ? WHERE id = ? AND user_id = ?",
            (now, session_id, user_id),
        )
        return int(cur.lastrowid)


def save_chat_attachment(
    user_id: int,
    filename: str,
    content_type: str,
    content_bytes: bytes,
    session_id: str | None = None,
) -> dict[str, Any]:
    init_chat_db()
    att_id = uuid.uuid4().hex
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO chat_attachments (id, user_id, session_id, filename, content_type, size_bytes, content_blob, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (att_id, user_id, session_id, filename, content_type, len(content_bytes), content_bytes, now),
        )
    return {
        "id": att_id,
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(content_bytes),
    }


def load_chat_attachments(user_id: int, attachment_ids: list[str]) -> list[tuple[str, bytes]]:
    """Carrega apenas anexos pertencentes ao usuário autenticado."""
    if not attachment_ids:
        return []
    init_chat_db()
    placeholders = ",".join("?" for _ in attachment_ids)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT filename, content_blob FROM chat_attachments WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *attachment_ids),
        ).fetchall()
    return [(r["filename"], bytes(r["content_blob"])) for r in rows]


def load_chat_attachments_full(user_id: int, attachment_ids: list[str]) -> list[dict[str, Any]]:
    """Carrega anexos completos (incluindo content_type e bytes) isolados por usuário."""
    if not attachment_ids:
        return []
    init_chat_db()
    placeholders = ",".join("?" for _ in attachment_ids)
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT id, filename, content_type, size_bytes, content_blob
            FROM chat_attachments
            WHERE user_id = ? AND id IN ({placeholders})
            """,
            (user_id, *attachment_ids),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "filename": r["filename"],
            "content_type": r["content_type"],
            "size_bytes": r["size_bytes"],
            "content_bytes": bytes(r["content_blob"]),
        }
        for r in rows
    ]


def load_all_chat_attachments_full(user_id: int) -> list[dict[str, Any]]:
    """Carrega todos os anexos XML/ZIP do usuário para exportação e geração de DANFE."""
    init_chat_db()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, content_type, size_bytes, content_blob, created_at
            FROM chat_attachments
            WHERE (user_id = ? AND LOWER(filename) LIKE '%.xml')
               OR (user_id = ? AND LOWER(filename) LIKE '%.zip')
            ORDER BY created_at DESC
            """,
            (user_id, user_id),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "filename": r["filename"],
            "content_type": r["content_type"],
            "size_bytes": r["size_bytes"],
            "content_bytes": bytes(r["content_blob"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def save_learned_document(
    user_id: int,
    filename: str,
    file_type: str,
    content_text: str,
    summary: str = "",
) -> int:
    """Persiste conteúdo aprendido a partir de um anexo enviado pelo usuário."""
    init_chat_db()
    now = time.time()
    clean_text = (content_text or "")[:100_000]
    clean_summary = (summary or clean_text[:300]).strip()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO learned_documents (user_id, filename, file_type, content_text, summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, filename, file_type, clean_text, clean_summary, now),
        )
        return int(cur.lastrowid)


def search_learned_documents(user_id: int, query: str = "", limit: int = 5) -> list[dict[str, Any]]:
    """Busca documentos/regras aprendidos pelo usuário no histórico de anexos."""
    init_chat_db()
    tokens = [t.lower() for t in re.findall(r"[a-zA-Z0-9À-ÿ]{3,}", query or "")]
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, file_type, content_text, summary, created_at
            FROM learned_documents
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 50
            """,
            (user_id,),
        ).fetchall()

    docs = [dict(r) for r in rows]
    if not tokens:
        return docs[:limit]

    scored: list[tuple[int, dict[str, Any]]] = []
    for d in docs:
        hay = f"{d['filename']} {d['summary']} {d['content_text']}".lower()
        score = sum(1 for t in tokens if t in hay)
        if score > 0:
            scored.append((score, d))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def _inspect_pfx_metadata(pfx_bytes: bytes, password: str) -> dict[str, str]:
    """Extrai metadados não sensíveis do certificado A1 (.pfx/.p12) via OpenSSL."""
    try:
        proc = subprocess.run(
            ["openssl", "pkcs12", "-info", "-nokeys", "-nomacver", "-passin", "stdin"],
            input=(password + "\n").encode("utf-8") + pfx_bytes,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return {"subject_cn": "", "issuer_cn": "", "valid_until": "", "cnpj": ""}

    # Quando passin=stdin lê a senha da primeira linha, OpenSSL pode precisar de arquivo temporário em memória via fd/pipe.
    # Se falhar via stdin misto, usa /dev/stdin apenas para pfx com -passin env:
    if proc.returncode != 0:
        env = {**os.environ, "A1_PFX_PASS": password}
        try:
            proc = subprocess.run(
                ["openssl", "pkcs12", "-clcerts", "-nokeys", "-nomacver", "-passin", "env:A1_PFX_PASS"],
                input=pfx_bytes,
                capture_output=True,
                timeout=5,
                env=env,
                check=False,
            )
        except Exception:
            return {"subject_cn": "", "issuer_cn": "", "valid_until": "", "cnpj": ""}

    if proc.returncode != 0:
        stderr_txt = proc.stderr.decode("utf-8", errors="ignore")
        if "mac verify error" in stderr_txt.lower() or "invalid password" in stderr_txt.lower():
            raise ValueError("Senha do certificado A1 incorreta ou arquivo .pfx inválido.")
        return {"subject_cn": "", "issuer_cn": "", "valid_until": "", "cnpj": ""}

    pem_output = proc.stdout
    try:
        x509 = subprocess.run(
            ["openssl", "x509", "-noout", "-subject", "-issuer", "-enddate"],
            input=pem_output,
            capture_output=True,
            timeout=5,
            check=False,
        )
        info_txt = x509.stdout.decode("utf-8", errors="ignore")
    except Exception:
        info_txt = ""

    subject_cn = ""
    issuer_cn = ""
    valid_until = ""
    cnpj = ""
    for line in info_txt.splitlines():
        if line.startswith("subject="):
            cn_match = re.search(r"CN\s*=\s*([^,/]+)", line)
            if cn_match:
                subject_cn = cn_match.group(1).strip()
            cnpj_match = re.search(r"(\d{14})", line)
            if cnpj_match:
                cnpj = cnpj_match.group(1)
        elif line.startswith("issuer="):
            cn_match = re.search(r"CN\s*=\s*([^,/]+)", line)
            if cn_match:
                issuer_cn = cn_match.group(1).strip()
        elif line.startswith("notAfter="):
            valid_until = line.split("=", 1)[1].strip()

    return {
        "subject_cn": subject_cn,
        "issuer_cn": issuer_cn,
        "valid_until": valid_until,
        "cnpj": cnpj,
    }


def save_a1_certificate(
    user_id: int,
    filename: str,
    pfx_bytes: bytes,
    password: str,
    company_cnpj: str = "",
) -> dict[str, Any]:
    """Valida, cifra e persiste o certificado A1 no servidor (sem expor bytes/senha)."""
    init_chat_db()
    meta = _inspect_pfx_metadata(pfx_bytes, password)
    cnpj_digits = "".join(ch for ch in (company_cnpj or meta["cnpj"]) if ch.isdigit())[:14]
    sealed_pfx = _seal_bytes(pfx_bytes)
    sealed_pwd = _seal_bytes(password.encode("utf-8"))
    now = time.time()

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO a1_certificates (
                user_id, company_cnpj, filename, subject_cn, issuer_cn,
                valid_until, pfx_encrypted, password_encrypted, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                company_cnpj = excluded.company_cnpj,
                filename = excluded.filename,
                subject_cn = excluded.subject_cn,
                issuer_cn = excluded.issuer_cn,
                valid_until = excluded.valid_until,
                pfx_encrypted = excluded.pfx_encrypted,
                password_encrypted = excluded.password_encrypted,
                uploaded_at = excluded.uploaded_at
            """,
            (
                user_id,
                cnpj_digits,
                filename,
                meta["subject_cn"] or filename,
                meta["issuer_cn"] or "ICP-Brasil",
                meta["valid_until"],
                sealed_pfx,
                sealed_pwd,
                now,
            ),
        )

    return {
        "configured": True,
        "filename": filename,
        "company_cnpj": cnpj_digits,
        "subject_cn": meta["subject_cn"] or filename,
        "issuer_cn": meta["issuer_cn"] or "ICP-Brasil",
        "valid_until": meta["valid_until"],
        "uploaded_at": now,
    }


def get_a1_certificate_metadata(user_id: int) -> dict[str, Any]:
    """Retorna somente metadados seguros do certificado A1 do usuário autenticado."""
    init_chat_db()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT filename, company_cnpj, subject_cn, issuer_cn, valid_until, uploaded_at
            FROM a1_certificates
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return {"configured": False}
    return {"configured": True, **dict(row)}


def delete_a1_certificate(user_id: int) -> bool:
    init_chat_db()
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM a1_certificates WHERE user_id = ?", (user_id,))
        return cur.rowcount > 0
