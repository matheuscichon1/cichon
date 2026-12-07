"""Camada de persistência em SQLite para notas analisadas, notas técnicas e FAQs fiscais."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from app.auth.db import get_conn
from app.legal_knowledge import init_legal_schema
from app.data.rtc_classificacao_tributaria import RTC_CLASSIFICACOES_TRIBUTARIAS
from app.legislative_impacts import init_impact_schema, persist_invoice_items
from app.models import BatchReviewReport, ParsedInvoice


def _ensure_analyzed_notes_columns(conn: Any) -> None:
    """Adiciona colunas extras em analyzed_notes de forma idempotente."""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(analyzed_notes)").fetchall()}
    migrations = {
        "cfop_principal": "TEXT DEFAULT ''",
        "data_emissao": "TEXT DEFAULT ''",
        "destinatario_nome": "TEXT DEFAULT ''",
        "destinatario_cnpj": "TEXT DEFAULT ''",
        "has_protocol": "INTEGER NOT NULL DEFAULT 0",
        "impostos_json": "TEXT DEFAULT '{}'",
    }
    for col, col_def in migrations.items():
        if col not in cols:
            conn.execute(f"ALTER TABLE analyzed_notes ADD COLUMN {col} {col_def}")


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
        _ensure_analyzed_notes_columns(conn)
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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rtc_classificacao_tributaria (
                cst TEXT NOT NULL CHECK(length(cst) = 3 AND cst NOT GLOB '*[^0-9]*'),
                c_class_trib TEXT NOT NULL CHECK(length(c_class_trib) = 6 AND c_class_trib NOT GLOB '*[^0-9]*'),
                descricao TEXT NOT NULL,
                tributado_integralmente INTEGER NOT NULL DEFAULT 0 CHECK(tributado_integralmente IN (0, 1)),
                exige_reducao INTEGER NOT NULL DEFAULT 0 CHECK(exige_reducao IN (0, 1)),
                exige_diferimento INTEGER NOT NULL DEFAULT 0 CHECK(exige_diferimento IN (0, 1)),
                monofasico INTEGER NOT NULL DEFAULT 0 CHECK(monofasico IN (0, 1)),
                permite_valor_zero INTEGER NOT NULL DEFAULT 0 CHECK(permite_valor_zero IN (0, 1)),
                PRIMARY KEY (cst, c_class_trib)
            )
            """
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO rtc_classificacao_tributaria (
                cst, c_class_trib, descricao, tributado_integralmente,
                exige_reducao, exige_diferimento, monofasico, permite_valor_zero
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    item["cst"],
                    item["c_class_trib"],
                    item["descricao"],
                    int(item["tributado_integralmente"]),
                    int(item["exige_reducao"]),
                    int(item["exige_diferimento"]),
                    int(item["monofasico"]),
                    int(item["permite_valor_zero"]),
                )
                for item in RTC_CLASSIFICACOES_TRIBUTARIAS
            ],
        )
    with get_conn() as conn:
        init_legal_schema(conn)
        init_impact_schema(conn)


def get_rtc_classification(cst: str, c_class_trib: str) -> dict[str, Any] | None:
    """Busca par CST/cClassTrib seedado na referência local."""
    init_app_db()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT cst, c_class_trib, descricao, tributado_integralmente,
                   exige_reducao, exige_diferimento, monofasico, permite_valor_zero
            FROM rtc_classificacao_tributaria
            WHERE cst = ? AND c_class_trib = ?
            """,
            (cst, c_class_trib),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    for field in (
        "tributado_integralmente",
        "exige_reducao",
        "exige_diferimento",
        "monofasico",
        "permite_valor_zero",
    ):
        result[field] = bool(result[field])
    return result


def _extract_invoice_metadata(parsed_map: dict[str, ParsedInvoice], filename: str) -> dict[str, Any]:
    invoice = parsed_map.get(filename)
    if invoice is None:
        return {
            "cfop_principal": "",
            "data_emissao": "",
            "destinatario_nome": "",
            "destinatario_cnpj": "",
            "has_protocol": 0,
            "impostos_json": "{}",
        }
    cfops = sorted({item.cfop for item in invoice.items if item.cfop})
    iss_val = invoice.nfse_service.valor_iss if invoice.nfse_service and invoice.nfse_service.valor_iss else Decimal("0")
    cents = Decimal("0.01")
    def money(value: Decimal) -> float:
        return float(value.quantize(cents, rounding=ROUND_HALF_UP))
    taxes = {
        "icms": money(invoice.totals.v_icms),
        "icms_st": money(invoice.totals.v_st),
        "ipi": money(invoice.totals.v_ipi),
        "pis": money(invoice.totals.v_pis),
        "cofins": money(invoice.totals.v_cofins),
        "iss": money(iss_val),
        "cfops": cfops,
    }
    return {
        "cfop_principal": cfops[0] if cfops else "",
        "data_emissao": (invoice.issue_date or "")[:19],
        "destinatario_nome": invoice.recipient.name or "",
        "destinatario_cnpj": invoice.recipient.cnpj or invoice.recipient.cpf or "",
        "has_protocol": 1 if invoice.has_protocol else 0,
        "impostos_json": json.dumps(taxes, ensure_ascii=False),
    }


def save_batch_report(
    user_id: int,
    report: BatchReviewReport,
    parsed_invoices: dict[str, ParsedInvoice] | None = None,
    connection: sqlite3.Connection | None = None,
) -> None:
    """Persiste cada documento analisado de um lote no banco de dados."""
    now = time.time()
    parsed_map = parsed_invoices or {}
    with (nullcontext(connection) if connection is not None else get_conn()) as conn:
        assert conn is not None
        _ensure_analyzed_notes_columns(conn)
        init_impact_schema(conn)
        for doc in report.reports:
            summary = doc.summary
            counts = doc.counts or {}
            errors_count = int(counts.get("critico", 0))
            warnings_count = int(counts.get("alerta", 0))
            infos_count = int(counts.get("info", 0))
            status = "Rejeitada" if errors_count > 0 else ("Atenção" if warnings_count > 0 else "Aprovada")
            valor_raw = summary.total_value or 0.0
            try:
                valor_total = float(Decimal(str(valor_raw).replace(",", ".")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            except (ValueError, TypeError, InvalidOperation):
                valor_total = 0.0

            meta = _extract_invoice_metadata(parsed_map, doc.filename)
            if not meta["data_emissao"] and getattr(summary, "issue_date", None):
                meta["data_emissao"] = str(summary.issue_date)[:19]
            if not meta["destinatario_nome"] and getattr(summary, "recipient_name", None):
                meta["destinatario_nome"] = str(summary.recipient_name)
            if not meta["destinatario_cnpj"] and getattr(summary, "recipient_document", None):
                meta["destinatario_cnpj"] = str(summary.recipient_document)
            if not meta["has_protocol"] and getattr(summary, "has_protocol", False):
                meta["has_protocol"] = 1

            findings_payload = [f.model_dump() for f in doc.issues]
            inserted = conn.execute(
                """
                INSERT INTO analyzed_notes (
                    user_id, filename, doc_type, chave_acesso, numero, serie,
                    emitente_nome, emitente_cnpj, valor_total, status,
                    errors_count, warnings_count, infos_count, findings_json, analyzed_at,
                    cfop_principal, data_emissao, destinatario_nome, destinatario_cnpj,
                    has_protocol, impostos_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    meta["cfop_principal"],
                    meta["data_emissao"],
                    meta["destinatario_nome"],
                    meta["destinatario_cnpj"],
                    meta["has_protocol"],
                    meta["impostos_json"],
                ),
            )
            invoice = parsed_map.get(doc.filename)
            if invoice is not None:
                persist_invoice_items(
                    conn,
                    user_id=user_id,
                    analyzed_note_id=int(inserted.lastrowid),
                    invoice=invoice,
                )


def query_analyzed_notes(
    user_id: int,
    *,
    days: int | None = None,
    status: str | None = None,
    doc_type: str | None = None,
    cfop: str | None = None,
    cnpj: str | None = None,
    access_key: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Consulta parametrizada de notas analisadas isoladas por user_id."""
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]

    if days is not None and days > 0:
        since = time.time() - (days * 86400)
        clauses.append("analyzed_at >= ?")
        params.append(since)

    if status:
        status_norm = status.strip().lower()
        mapping = {
            "aprovada": "Aprovada",
            "autorizada": "Aprovada",
            "atencao": "Atenção",
            "atenção": "Atenção",
            "alerta": "Atenção",
            "pendente": "Atenção",
            "rejeitada": "Rejeitada",
            "reprovada": "Rejeitada",
        }
        mapped = mapping.get(status_norm)
        if mapped:
            clauses.append("status = ?")
            params.append(mapped)

    if doc_type:
        clauses.append("LOWER(doc_type) = ?")
        params.append(doc_type.strip().lower())

    if cfop:
        cfop_digits = "".join(ch for ch in cfop if ch.isdigit())
        if cfop_digits:
            clauses.append("(cfop_principal = ? OR impostos_json LIKE ?)")
            params.extend([cfop_digits, f'%"{cfop_digits}"%'])

    if cnpj:
        cnpj_digits = "".join(ch for ch in cnpj if ch.isdigit())
        if cnpj_digits:
            clauses.append("(emitente_cnpj = ? OR destinatario_cnpj = ?)")
            params.extend([cnpj_digits, cnpj_digits])

    if access_key:
        key_digits = "".join(ch for ch in access_key if ch.isdigit())
        if key_digits:
            clauses.append("chave_acesso = ?")
            params.append(key_digits)

    safe_limit = max(1, min(int(limit), 100))
    where_sql = " AND ".join(clauses)
    params.append(safe_limit)

    with get_conn() as conn:
        _ensure_analyzed_notes_columns(conn)
        rows = conn.execute(
            f"""
            SELECT id, filename, doc_type, chave_acesso, numero, serie,
                   emitente_nome, emitente_cnpj, destinatario_nome, destinatario_cnpj,
                   valor_total, status, errors_count, warnings_count, infos_count,
                   cfop_principal, data_emissao, has_protocol, impostos_json, analyzed_at
            FROM analyzed_notes
            WHERE {where_sql}
            ORDER BY analyzed_at DESC, id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()

    items: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        try:
            item["impostos"] = json.loads(item.pop("impostos_json") or "{}")
        except json.JSONDecodeError:
            item["impostos"] = {}
        items.append(item)
    return items


def get_tax_period_summary(user_id: int, days: int = 30) -> dict[str, Any]:
    """Calcula resumo fiscal e tributário agregado das notas analisadas no período."""
    since = time.time() - (max(1, days) * 86400)
    with get_conn() as conn:
        _ensure_analyzed_notes_columns(conn)
        rows = conn.execute(
            """
            SELECT doc_type, status, valor_total, errors_count, warnings_count, impostos_json
            FROM analyzed_notes
            WHERE user_id = ? AND analyzed_at >= ?
            """,
            (user_id, since),
        ).fetchall()

    totals = {
        "total_notes": len(rows),
        "approved": 0,
        "with_warnings": 0,
        "rejected": 0,
        "total_value": Decimal("0"),
        "icms": Decimal("0"),
        "icms_st": Decimal("0"),
        "ipi": Decimal("0"),
        "pis": Decimal("0"),
        "cofins": Decimal("0"),
        "iss": Decimal("0"),
    }
    by_doc_type: dict[str, int] = {}

    for row in rows:
        status = row["status"]
        if status == "Aprovada":
            totals["approved"] += 1
        elif status == "Atenção":
            totals["with_warnings"] += 1
        else:
            totals["rejected"] += 1
        totals["total_value"] += Decimal(str(row["valor_total"] or "0"))
        dt = row["doc_type"] or "desconhecido"
        by_doc_type[dt] = by_doc_type.get(dt, 0) + 1
        try:
            imp = json.loads(row["impostos_json"] or "{}")
        except json.JSONDecodeError:
            imp = {}
        for tax_key in ("icms", "icms_st", "ipi", "pis", "cofins", "iss"):
            totals[tax_key] += Decimal(str(imp.get(tax_key) or "0"))

    total_taxes = totals["icms"] + totals["icms_st"] + totals["ipi"] + totals["pis"] + totals["cofins"] + totals["iss"]
    effective_rate = (total_taxes / totals["total_value"] * Decimal("100")) if totals["total_value"] > 0 else Decimal("0")
    cents = Decimal("0.01")
    decimal_totals = {
        k: float(v.quantize(cents, rounding=ROUND_HALF_UP)) if isinstance(v, Decimal) else v
        for k, v in totals.items()
    }

    return {
        "period_days": days,
        **decimal_totals,
        "total_taxes": float(total_taxes.quantize(cents, rounding=ROUND_HALF_UP)),
        "effective_tax_rate_pct": float(effective_rate.quantize(cents, rounding=ROUND_HALF_UP)),
        "by_doc_type": by_doc_type,
    }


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
