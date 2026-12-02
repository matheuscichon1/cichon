"""Camada de persistência de usuários em SQLite (sem dependências externas)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "users.db"

# Tempo de validade do token de recuperação de senha, em segundos (1 hora).
RESET_TOKEN_TTL = 60 * 60


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Cria as tabelas necessárias caso ainda não existam."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                whatsapp TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "whatsapp" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN whatsapp TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS password_resets (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at REAL NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            )
            """
        )


# --- Hash de senha (PBKDF2-HMAC-SHA256, somente biblioteca padrão) ---------

def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    salt = bytes.fromhex(salt_hex)
    expected = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return hmac.compare_digest(expected.hex(), digest_hex)


# --- Usuários ---------------------------------------------------------------

def create_user(name: str, email: str, password: str, whatsapp: str = "") -> int:
    email_norm = email.strip().lower()
    password_hash = hash_password(password)
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO users (name, email, whatsapp, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (name.strip(), email_norm, whatsapp.strip(), password_hash, time.time()),
        )
        return cur.lastrowid


def get_user_by_email(email: str) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
        ).fetchone()


def get_user_by_id(user_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def email_exists(email: str) -> bool:
    return get_user_by_email(email) is not None


def update_password(user_id: int, new_password: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )


# --- Tokens de recuperação de senha ------------------------------------------

def create_reset_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO password_resets (token, user_id, created_at, used) VALUES (?, ?, ?, 0)",
            (token, user_id, time.time()),
        )
    return token


def get_valid_reset(token: str) -> sqlite3.Row | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM password_resets WHERE token = ?", (token,)
        ).fetchone()
    if row is None or row["used"]:
        return None
    if time.time() - row["created_at"] > RESET_TOKEN_TTL:
        return None
    return row


def consume_reset_token(token: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (token,))
