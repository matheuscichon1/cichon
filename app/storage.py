"""Camada de persistência em SQLite para notas analisadas, notas técnicas e FAQs fiscais."""

from __future__ import annotations

import json
import time
from typing import Any

from app.auth.db import get_conn
from app.models import BatchReviewReport


def init_app_db() -> None:
    """Cria as tabelas de negócio caso ainda não existam."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyzed_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                chave_acesso TEXT,
                numero TEXT,
                serie TEXT,
                emitente_nome TEXT,
                emitente_cnpj TEXT,
                valor_total REAL DEFAULT 0.0,
                status TEXT NOT NULL,
                errors_count INTEGER NOT NULL DEFAULT 0,
                warnings_count INTEGER NOT NULL DEFAULT 0,
                infos_count INTEGER NOT NULL DEFAULT 0,
                findings_json TEXT NOT NULL,
                analyzed_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS technical_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                category TEXT NOT NULL,
                published_at TEXT NOT NULL,
                url TEXT NOT NULL,
                fetched_at REAL NOT NULL,
                UNIQUE(source, code, title)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fiscal_faqs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                solution TEXT NOT NULL,
                source_url TEXT NOT NULL,
                updated_at REAL NOT NULL,
                UNIQUE(code, title)
            )
            """
        )


def save_batch_report(user_id: int, report: BatchReviewReport) -> None:
    """Persiste cada documento analisado de um lote no banco de dados."""
    now = time.time()
    with get_conn() as conn:
        for doc in report.reports:
            summary = doc.summary
            counts = doc.counts or {}
            errors_count = int(counts.get("critico", 0))
            warnings_count = int(counts.get("alerta", 0))
            infos_count = int(counts.get("info", 0))
            status = "Rejeitada" if errors_count > 0 else ("Atenção" if warnings_count > 0 else "Aprovada")
            valor_raw = summary.total_value or 0.0
            try:
                valor_total = float(str(valor_raw).replace(",", "."))
            except (ValueError, TypeError):
                valor_total = 0.0

            findings_payload = [f.model_dump() for f in doc.issues]
            conn.execute(
                """
                INSERT INTO analyzed_notes (
                    user_id, filename, doc_type, chave_acesso, numero, serie,
                    emitente_nome, emitente_cnpj, valor_total, status,
                    errors_count, warnings_count, infos_count, findings_json, analyzed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    doc.filename,
                    doc.document_type,
                    getattr(summary, "access_key", "") or "",
                    str(getattr(summary, "number", "") or ""),
                    str(getattr(summary, "series", "") or ""),
                    getattr(summary, "emitter_name", "") or getattr(summary, "issuer_name", "") or "",
                    getattr(summary, "emitter_document", "") or getattr(summary, "issuer_document", "") or "",
                    valor_total,
                    status,
                    errors_count,
                    warnings_count,
                    infos_count,
                    json.dumps(findings_payload, ensure_ascii=False),
                    now,
                ),
            )


def get_dashboard_summary(user_id: int) -> dict[str, Any]:
    """Retorna estatísticas das notas analisadas pelo usuário e resumo das notas técnicas."""
    with get_conn() as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_notes,
                COALESCE(SUM(CASE WHEN status = 'Aprovada' THEN 1 ELSE 0 END), 0) AS approved,
                COALESCE(SUM(CASE WHEN status = 'Atenção' THEN 1 ELSE 0 END), 0) AS with_warnings,
                COALESCE(SUM(CASE WHEN status = 'Rejeitada' THEN 1 ELSE 0 END), 0) AS rejected,
                COALESCE(SUM(errors_count), 0) AS total_errors,
                COALESCE(SUM(warnings_count), 0) AS total_warnings,
                COALESCE(SUM(valor_total), 0.0) AS total_value
            FROM analyzed_notes
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        by_type_rows = conn.execute(
            """
            SELECT doc_type, COUNT(*) AS count
            FROM analyzed_notes
            WHERE user_id = ?
            GROUP BY doc_type
            """,
            (user_id,),
        ).fetchall()

        recent_rows = conn.execute(
            """
            SELECT id, filename, doc_type, numero, emitente_nome, valor_total,
                   status, errors_count, warnings_count, analyzed_at
            FROM analyzed_notes
            WHERE user_id = ?
            ORDER BY analyzed_at DESC
            LIMIT 10
            """,
            (user_id,),
        ).fetchall()

        tech_notes_rows = conn.execute(
            """
            SELECT id, source, code, title, summary, category, published_at, url
            FROM technical_notes
            ORDER BY published_at DESC, id DESC
            LIMIT 6
            """
        ).fetchall()

    return {
        "notes_summary": dict(totals) if totals else {
            "total_notes": 0,
            "approved": 0,
            "with_warnings": 0,
            "rejected": 0,
            "total_errors": 0,
            "total_warnings": 0,
            "total_value": 0.0,
        },
        "by_doc_type": {row["doc_type"]: row["count"] for row in by_type_rows},
        "recent_notes": [dict(r) for r in recent_rows],
        "sefaz_summary": [dict(r) for r in tech_notes_rows],
    }
