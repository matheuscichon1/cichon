"""Ingestão local e consulta de dispositivos legais vigentes."""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
from html.parser import HTMLParser
import json
import math
import re
from typing import Any

import httpx

from app.agent.schemas import ToolResponse
from app.auth.db import get_conn

_VECTOR_SIZE = 128
_BLOCK_TAGS = {
    "address", "article", "blockquote", "br", "dd", "div", "dt", "h1", "h2",
    "h3", "h4", "h5", "h6", "li", "ol", "p", "section", "table", "td", "th",
    "tr", "ul",
}
_HIDDEN_TAGS = {"del", "head", "s", "script", "style", "strike"}
_REVOCATION = re.compile(r"\((?:\s*)?(?:revogad[oa]s?|vetad[oa]s?)\b[^)]*\)", re.IGNORECASE)
_ARTICLE = re.compile(r"(?im)^\s*(?=Art\.?\s+\d+[º°o]?)")
_CLAUSE = re.compile(
    r"(?im)^\s*(?=Cl[aá]usula\s+(?:primeira|segunda|terceira|quarta|quinta|sexta|s[eé]tima|"
    r"oitava|nona|d[eé]cima|[0-9]+[ªa]?)\b)"
)
_VALIDATION_SECTION = re.compile(r"(?im)^\s*3\.\s*Regras\s+de\s+Valida[cç][aã]o\b")
_VALIDATION_RULE = re.compile(
    r"(?im)^\s*(?=(?:(?:RV\s+)?[A-Z]{1,3}\d{1,2}[A-Za-z]?(?:-\d{1,2}){1,2}|"
    r"Regra\s+de\s+Valida[cç][aã]o\s+[A-Z0-9.-]+))"
)
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_NORM_TYPES = (
    "LEI_COMPLEMENTAR",
    "EMENDA_CONSTITUCIONAL",
    "NOTA_TECNICA",
    "AJUSTE_SINIEF",
    "CONVENIO_ICMS",
    "PROTOCOLO_ICMS",
    "INSTRUCAO_NORMATIVA",
    "DECRETO",
    "RICMS",
    "DECRETO_ESTADUAL",
)
LEGAL_NORM_TYPES = _NORM_TYPES


def _norms_table_sql(table_name: str) -> str:
    type_values = ", ".join(f"'{value}'" for value in _NORM_TYPES)
    return f"""
        CREATE TABLE {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL CHECK(tipo IN ({type_values})),
            numero TEXT NOT NULL,
            ano INTEGER NOT NULL,
            titulo TEXT NOT NULL,
            esfera TEXT NOT NULL CHECK(esfera IN ('FEDERAL', 'NACIONAL', 'ESTADUAL')),
            uf TEXT,
            ufs_signatarias TEXT NOT NULL DEFAULT '[]',
            data_publicacao TEXT NOT NULL,
            inicio_vigencia TEXT NOT NULL,
            fim_vigencia TEXT,
            status_vigencia TEXT NOT NULL CHECK(status_vigencia IN (
                'VIGENTE', 'PARCIALMENTE_REVOGADA', 'REVOGADA', 'EM_VACATIO'
            )),
            norma_revogadora TEXT,
            url_oficial TEXT NOT NULL,
            hash_conteudo TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            UNIQUE(tipo, numero, ano, uf)
        );
    """


def _migrate_norm_type_check(conn: Any) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='legislacao_normas'"
    ).fetchone()
    if row is None:
        return
    schema = str(row["sql"] or "")
    columns = {item["name"] for item in conn.execute("PRAGMA table_info(legislacao_normas)").fetchall()}
    if all(f"'{kind}'" in schema for kind in _NORM_TYPES) and "ufs_signatarias" in columns:
        return
    if conn.in_transaction:
        raise RuntimeError("A migração de legislacao_normas precisa executar fora de uma transação.")

    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute(_norms_table_sql("legislacao_normas_migration"))
        signatories = "ufs_signatarias" if "ufs_signatarias" in columns else "'[]'"
        conn.execute(
            f"""
            INSERT INTO legislacao_normas_migration (
                id, tipo, numero, ano, titulo, esfera, uf, ufs_signatarias,
                data_publicacao, inicio_vigencia, fim_vigencia, status_vigencia,
                norma_revogadora, url_oficial, hash_conteudo, atualizado_em
            )
            SELECT id, tipo, numero, ano, titulo, esfera, uf, {signatories},
                   data_publicacao, inicio_vigencia, fim_vigencia, status_vigencia,
                   norma_revogadora, url_oficial, hash_conteudo, atualizado_em
            FROM legislacao_normas
            """
        )
        conn.execute("DROP TABLE legislacao_normas")
        conn.execute("ALTER TABLE legislacao_normas_migration RENAME TO legislacao_normas")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


class _OfficialHtmlText(HTMLParser):
    """Extrai texto preservando blocos e descartando redação tachada."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.block: list[str] = []
        self.hidden_depth = 0

    def _flush(self) -> None:
        text = "".join(self.block).strip()
        if text and not _REVOCATION.search(text):
            self.parts.append(text)
        self.block.clear()

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self.hidden_depth += 1
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS and self.hidden_depth:
            self.hidden_depth -= 1
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.block.append(data)


def _clean_text(content: str, content_type: str = "") -> str:
    if "html" in content_type.lower() or re.search(r"<\s*(?:html|body|p|article)\b", content[:1000], re.I):
        parser = _OfficialHtmlText()
        parser.feed(content)
        parser.close()
        parser._flush()
        text = "\n".join(parser.parts)
    else:
        text = re.sub(r"~~[^~]*~~", "", content)
        text = re.sub(r"<(?:strike|s|del)\b[^>]*>.*?</(?:strike|s|del)\s*>", "", text, flags=re.I | re.S)
        text = "\n".join(
            line for line in text.splitlines()
            if not _REVOCATION.search(line) and not re.search(r"\(\s*vetad[oa]\s*\)", line, re.I)
        )
    text = _REVOCATION.sub("", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf_text(content: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("A leitura de PDF requer a dependência pypdf.") from exc
    from io import BytesIO

    reader = PdfReader(BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _split_chunks(text: str, kind: str, header: str) -> list[tuple[str, str]]:
    marker = (
        _VALIDATION_RULE if kind == "NOTA_TECNICA"
        else _CLAUSE if kind == "CONVENIO_ICMS"
        else _ARTICLE
    )
    context = ""
    chunk_source = text
    if kind == "NOTA_TECNICA":
        sections = list(_VALIDATION_SECTION.finditer(text))
        section = sections[-1] if sections else None
        if section:
            introductions = list(re.finditer(r"(?im)^\s*1\.\s+Introdu[cç][aã]o\b", text))
            intro = introductions[-1] if introductions else None
            context = text[:intro.start()].strip() if intro else ""
            chunk_source = text[section.start():]
    matches = list(marker.finditer(chunk_source))
    chunks: list[tuple[str, str]] = []
    if not matches:
        if text:
            chunks.append(("Texto integral", text))
    else:
        if kind == "NOTA_TECNICA" and context:
            chunks.append(("Cronograma de implantação", context))
        for index, match in enumerate(matches):
            start = match.start()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(chunk_source)
            body = chunk_source[start:end].strip()
            if not body:
                continue
            first_line = body.splitlines()[0].strip()
            identifier = first_line[:160] or f"Trecho {index + 1}"
            if context:
                body = f"{context}\n\n{body}"
            chunks.append((identifier, body))
    return [(identifier, f"{header}\n\n{body}") for identifier, body in chunks]


def _embedding(text: str) -> list[float]:
    """Gera vetor lexical determinístico local, sem serviço de embeddings externo."""
    vector = [0.0] * _VECTOR_SIZE
    tokens = [token.lower() for token in _TOKEN.findall(text)]
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        slot = int.from_bytes(digest[:4], "big") % _VECTOR_SIZE
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[slot] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    return [round(value / norm, 8) for value in vector] if norm else vector


def init_legal_schema(conn: Any) -> None:
    """Migração SQLite idempotente para normas, dispositivos e índice FTS5."""
    _migrate_norm_type_check(conn)
    conn.executescript(
        _norms_table_sql("legislacao_normas").replace(
            "CREATE TABLE legislacao_normas",
            "CREATE TABLE IF NOT EXISTS legislacao_normas",
            1,
        )
        + """
        CREATE TABLE IF NOT EXISTS legislacao_dispositivos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            norma_id INTEGER NOT NULL REFERENCES legislacao_normas(id) ON DELETE CASCADE,
            identificador TEXT NOT NULL,
            texto_vigente TEXT NOT NULL,
            assunto_tags TEXT NOT NULL DEFAULT '[]',
            embedding TEXT NOT NULL DEFAULT '[]',
            ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0, 1)),
            inicio_vigencia TEXT,
            fim_vigencia TEXT,
            norma_revogadora TEXT,
            UNIQUE(norma_id, identificador)
        );
        CREATE INDEX IF NOT EXISTS idx_legislacao_vigencia
            ON legislacao_normas(status_vigencia, inicio_vigencia, fim_vigencia);
        CREATE INDEX IF NOT EXISTS idx_legislacao_dispositivos_ativo
            ON legislacao_dispositivos(ativo, norma_id);
        CREATE VIRTUAL TABLE IF NOT EXISTS legislacao_dispositivos_fts USING fts5(
            identificador, texto_vigente, assunto_tags,
            tokenize='unicode61 remove_diacritics 2'
        );
        CREATE TRIGGER IF NOT EXISTS legislacao_dispositivos_ai
        AFTER INSERT ON legislacao_dispositivos BEGIN
            INSERT INTO legislacao_dispositivos_fts(rowid, identificador, texto_vigente, assunto_tags)
            VALUES (new.id, new.identificador, new.texto_vigente, new.assunto_tags);
        END;
        CREATE TRIGGER IF NOT EXISTS legislacao_dispositivos_ad
        AFTER DELETE ON legislacao_dispositivos BEGIN
            DELETE FROM legislacao_dispositivos_fts WHERE rowid = old.id;
        END;
        CREATE TRIGGER IF NOT EXISTS legislacao_dispositivos_au
        AFTER UPDATE ON legislacao_dispositivos BEGIN
            DELETE FROM legislacao_dispositivos_fts WHERE rowid = old.id;
            INSERT INTO legislacao_dispositivos_fts(rowid, identificador, texto_vigente, assunto_tags)
            VALUES (new.id, new.identificador, new.texto_vigente, new.assunto_tags);
        END;
        CREATE TABLE IF NOT EXISTS legislacao_sync_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fonte TEXT NOT NULL CHECK(fonte IN ('CONFAZ_CONVENIOS', 'RICMS_ESTADUAL')),
            uf TEXT,
            status TEXT NOT NULL CHECK(status IN ('success', 'partial', 'failed')),
            started_at REAL NOT NULL,
            completed_at REAL NOT NULL,
            processed_count INTEGER NOT NULL DEFAULT 0,
            changed_count INTEGER NOT NULL DEFAULT 0,
            error_message TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_legislacao_sync_logs_source_date
            ON legislacao_sync_logs(fonte, uf, completed_at, status);
        """
    )
    device_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(legislacao_dispositivos)").fetchall()
    }
    if "inicio_vigencia" not in device_columns:
        conn.execute("ALTER TABLE legislacao_dispositivos ADD COLUMN inicio_vigencia TEXT")
    if "fim_vigencia" not in device_columns:
        conn.execute("ALTER TABLE legislacao_dispositivos ADD COLUMN fim_vigencia TEXT")
    if "norma_revogadora" not in device_columns:
        conn.execute("ALTER TABLE legislacao_dispositivos ADD COLUMN norma_revogadora TEXT")


def _ingest_content(conn: Any, metadata: dict[str, Any], content: str, content_type: str) -> int:
    kind = str(metadata["tipo"]).upper()
    publication_date = date.fromisoformat(str(metadata["data_publicacao"]))
    start_date = date.fromisoformat(str(metadata["inicio_vigencia"]))
    end_date = date.fromisoformat(str(metadata["fim_vigencia"])) if metadata.get("fim_vigencia") else None
    if end_date and end_date < start_date:
        raise ValueError("fim_vigencia não pode ser anterior a inicio_vigencia.")
    header = f"{metadata['titulo']} — {kind} {metadata['numero']}/{metadata['ano']}"
    cleaned = _clean_text(content, content_type)
    if not cleaned:
        raise ValueError("A fonte não contém texto extraível para indexação.")
    chunks = _split_chunks(cleaned, kind, header)
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    now = date.today().isoformat()
    signatories = sorted({
        str(uf).strip().upper()
        for uf in (metadata.get("ufs_signatarias") or [])
        if str(uf).strip()
    })
    if "ALL" in signatories:
        signatories = ["ALL"]
    norm_values = (
        kind, str(metadata["numero"]), int(metadata["ano"]), str(metadata["titulo"]),
        str(metadata["esfera"]).upper(), metadata.get("uf"),
        json.dumps(signatories, ensure_ascii=False), publication_date.isoformat(),
        start_date.isoformat(), end_date.isoformat() if end_date else None,
        str(metadata["status_vigencia"]).upper(), metadata.get("norma_revogadora"),
        str(metadata["url_oficial"]), digest, now,
    )
    norm = conn.execute(
        """
        SELECT id, hash_conteudo, titulo, esfera, ufs_signatarias,
               data_publicacao, inicio_vigencia, fim_vigencia, status_vigencia,
               norma_revogadora, url_oficial, atualizado_em
        FROM legislacao_normas WHERE tipo=? AND numero=? AND ano=? AND uf IS ?
        """,
        (kind, str(metadata["numero"]), int(metadata["ano"]), metadata.get("uf")),
    ).fetchone()
    if norm:
        norm_id = int(norm["id"])
        if norm["hash_conteudo"] == digest:
            metadata_unchanged = all(
                norm[field] == value
                for field, value in (
                    ("titulo", norm_values[3]),
                    ("esfera", norm_values[4]),
                    ("ufs_signatarias", norm_values[6]),
                    ("data_publicacao", norm_values[7]),
                    ("inicio_vigencia", norm_values[8]),
                    ("fim_vigencia", norm_values[9]),
                    ("status_vigencia", norm_values[10]),
                    ("norma_revogadora", norm_values[11]),
                    ("url_oficial", norm_values[12]),
                )
            )
            if metadata_unchanged:
                return 0
            conn.execute(
                """
                UPDATE legislacao_normas SET titulo=?, esfera=?, ufs_signatarias=?,
                    data_publicacao=?, inicio_vigencia=?, fim_vigencia=?,
                    status_vigencia=?, norma_revogadora=?, url_oficial=?, atualizado_em=?
                WHERE id=?
                """,
                (
                    norm_values[3], norm_values[4], norm_values[6], norm_values[7],
                    norm_values[8], norm_values[9], norm_values[10], norm_values[11],
                    norm_values[12], norm_values[14], norm_id,
                ),
            )
            return 0
        conn.execute(
            """
            UPDATE legislacao_normas SET
                titulo=?, esfera=?, ufs_signatarias=?, data_publicacao=?, inicio_vigencia=?,
                fim_vigencia=?, status_vigencia=?, norma_revogadora=?, url_oficial=?,
                hash_conteudo=?, atualizado_em=?
            WHERE id=?
            """,
            (
                norm_values[3], norm_values[4], norm_values[6], norm_values[7], norm_values[8],
                norm_values[9], norm_values[10], norm_values[11], norm_values[12],
                norm_values[13], norm_values[14], norm_id,
            ),
        )
    else:
        cursor = conn.execute(
            """
            INSERT INTO legislacao_normas (
                tipo, numero, ano, titulo, esfera, uf, ufs_signatarias, data_publicacao, inicio_vigencia,
                fim_vigencia, status_vigencia, norma_revogadora, url_oficial,
                hash_conteudo, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            norm_values,
        )
        norm_id = int(cursor.lastrowid)
    incoming_identifiers = {identifier for identifier, _text in chunks}
    explicit_revocations = metadata.get("dispositivos_revogados", [])
    revocation_date = date.fromisoformat(
        str(metadata.get("data_revogacao") or date.today().isoformat())
    ).isoformat()
    for existing in conn.execute(
        "SELECT identificador FROM legislacao_dispositivos WHERE norma_id = ? AND ativo = 1",
        (norm_id,),
    ).fetchall():
        identifier = str(existing["identificador"])
        if identifier not in incoming_identifiers or identifier in explicit_revocations:
            conn.execute(
                """
                UPDATE legislacao_dispositivos
                SET ativo=0, fim_vigencia=?, norma_revogadora=?
                WHERE norma_id=? AND identificador=?
                """,
                (
                    revocation_date, metadata.get("norma_revogadora"),
                    norm_id, identifier,
                ),
            )
    tags = json.dumps(metadata.get("assunto_tags", []), ensure_ascii=False)
    device_vigency = metadata.get("dispositivos_vigencia", {})
    for identifier, text in chunks:
        rule_code = identifier.split(maxsplit=1)[0]
        vigency = device_vigency.get(identifier, device_vigency.get(rule_code, device_vigency.get("*", {})))
        device_start = date.fromisoformat(vigency["inicio_vigencia"]).isoformat() if vigency.get("inicio_vigencia") else None
        device_end = date.fromisoformat(vigency["fim_vigencia"]).isoformat() if vigency.get("fim_vigencia") else None
        device_active = bool(vigency.get("ativo", True)) and identifier not in explicit_revocations
        if identifier in explicit_revocations:
            device_end = revocation_date
        conn.execute(
            """
            INSERT INTO legislacao_dispositivos
                (norma_id, identificador, texto_vigente, assunto_tags, embedding, ativo,
                 inicio_vigencia, fim_vigencia, norma_revogadora)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(norma_id, identificador) DO UPDATE SET
                texto_vigente=excluded.texto_vigente,
                assunto_tags=excluded.assunto_tags,
                embedding=excluded.embedding,
                ativo=excluded.ativo,
                inicio_vigencia=excluded.inicio_vigencia,
                fim_vigencia=excluded.fim_vigencia,
                norma_revogadora=excluded.norma_revogadora
            """,
            (
                norm_id, identifier, text, tags,
                json.dumps(_embedding(f"{identifier} {text}")), int(device_active),
                device_start, device_end,
                vigency.get("norma_revogadora")
                or (metadata.get("norma_revogadora") if identifier in explicit_revocations else None),
            ),
        )
    return len(chunks)


def ingerir_legislacao_oficial(
    metadata: dict[str, Any],
    content: str | bytes | None = None,
    *,
    evaluate_impacts: bool = True,
) -> dict[str, Any]:
    """Importa e indexa uma norma de URL oficial ou conteúdo HTML, PDF ou Markdown."""
    content_type = ""
    raw: bytes
    if content is None:
        response = httpx.get(str(metadata["url_oficial"]), timeout=30, follow_redirects=True)
        response.raise_for_status()
        if len(response.content) > 25 * 1024 * 1024:
            raise ValueError("O documento excede o limite de 25 MiB.")
        raw = response.content
        content_type = response.headers.get("content-type", "")
    elif isinstance(content, str):
        raw = content.encode("utf-8")
    else:
        raw = content

    if "pdf" in content_type.lower() or str(metadata.get("formato", "")).lower() == "pdf" or str(metadata["url_oficial"]).lower().endswith(".pdf"):
        text = _extract_pdf_text(raw)
        content_type = "text/plain"
    else:
        text = raw.decode("utf-8", errors="replace")
        if not content_type:
            content_type = "text/html" if "<html" in text[:1000].lower() else "text/markdown"

    with get_conn() as conn:
        init_legal_schema(conn)
        count = _ingest_content(conn, metadata, text, content_type)
        norm = conn.execute(
            "SELECT id, status_vigencia FROM legislacao_normas "
            "WHERE tipo=? AND numero=? AND ano=? AND uf IS ?",
            (
                str(metadata["tipo"]).upper(), str(metadata["numero"]),
                int(metadata["ano"]), metadata.get("uf"),
            ),
        ).fetchone()
    impacts_created = 0
    if evaluate_impacts and count and norm and norm["status_vigencia"] == "VIGENTE":
        from app.legislative_impacts import avaliar_impacto_nova_norma

        impacts_created = avaliar_impacto_nova_norma(int(norm["id"]))
    return {
        "dispositivos_indexados": count,
        "impactos_avaliados": impacts_created,
        "url_oficial": metadata["url_oficial"],
    }


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True))


def consultar_legislacao_ativa(
    consulta: str,
    esfera: str | None = None,
    uf: str | None = None,
    data_referencia: str | None = None,
    ufs: list[str] | None = None,
) -> dict[str, Any]:
    """Retorna até cinco dispositivos em vigor com ranking lexical e vetorial local."""
    query = " ".join((consulta or "").split()).strip()
    if not query:
        raise ValueError("Informe a consulta jurídica.")
    reference = date.fromisoformat(data_referencia) if data_referencia else date.today()
    reference_iso = reference.isoformat()
    conditions = [
        "n.status_vigencia IN ('VIGENTE', 'PARCIALMENTE_REVOGADA')",
        "d.ativo = 1",
        "n.inicio_vigencia <= ?",
        "(n.fim_vigencia IS NULL OR n.fim_vigencia >= ?)",
        "(d.inicio_vigencia IS NULL OR d.inicio_vigencia <= ?)",
        "(d.fim_vigencia IS NULL OR d.fim_vigencia >= ?)",
    ]
    params: list[Any] = [reference_iso, reference_iso, reference_iso, reference_iso]
    if esfera:
        normalized_esfera = esfera.upper()
        if normalized_esfera not in {"FEDERAL", "NACIONAL", "ESTADUAL"}:
            raise ValueError("Esfera inválida.")
        conditions.append("n.esfera = ?")
        params.append(normalized_esfera)
    selected_ufs = {
        str(value).strip().upper()
        for value in (ufs or ([uf] if uf else []))
        if str(value).strip()
    }

    with get_conn() as conn:
        init_legal_schema(conn)
        rows = conn.execute(
            f"""
            SELECT d.id, d.identificador, d.texto_vigente, d.assunto_tags, d.embedding,
                   n.tipo, n.numero, n.ano, n.titulo, n.esfera, n.uf, n.ufs_signatarias,
                   n.inicio_vigencia, n.fim_vigencia, n.status_vigencia, n.url_oficial,
                   d.inicio_vigencia AS dispositivo_inicio_vigencia,
                   d.fim_vigencia AS dispositivo_fim_vigencia
            FROM legislacao_dispositivos d
            JOIN legislacao_normas n ON n.id = d.norma_id
            WHERE {" AND ".join(conditions)}
            """,
            params,
        ).fetchall()
        if selected_ufs:
            applicable_rows = []
            for row in rows:
                if row["tipo"] == "CONVENIO_ICMS":
                    try:
                        signatories = set(json.loads(row["ufs_signatarias"] or "[]"))
                    except (TypeError, json.JSONDecodeError):
                        signatories = set()
                    if "ALL" in signatories or selected_ufs.intersection(signatories):
                        applicable_rows.append(row)
                elif row["esfera"] in {"FEDERAL", "NACIONAL"}:
                    applicable_rows.append(row)
                elif row["uf"] in selected_ufs:
                    applicable_rows.append(row)
            rows = applicable_rows
        tokens = [token.lower() for token in _TOKEN.findall(query)]
        fts_ids: list[int] = []
        if tokens:
            match_expr = " OR ".join(f'"{token.replace(chr(34), "")}"*' for token in tokens)
            fts_ids = [
                int(row["rowid"])
                for row in conn.execute(
                    """
                    SELECT rowid FROM legislacao_dispositivos_fts
                    WHERE legislacao_dispositivos_fts MATCH ?
                    ORDER BY bm25(legislacao_dispositivos_fts)
                    LIMIT 100
                    """,
                    (match_expr,),
                ).fetchall()
            ]

    rule_code = re.search(r"\b[A-Z]{1,3}\d{1,2}[A-Z]?(?:-\d{1,2}){1,2}\b", query, re.I)
    if rule_code:
        normalized_code = rule_code.group(0).upper()
        exact_rules = [
            row for row in rows
            if str(row["identificador"]).split(maxsplit=1)[0].upper() == normalized_code
        ]
        if exact_rules:
            rows = exact_rules
        else:
            rows = [
                row for row in rows
                if row["identificador"] == "Cronograma de implantação"
                and normalized_code.lower() in str(row["texto_vigente"]).lower()
            ]

    query_vector = _embedding(query)
    ranked: list[tuple[float, Any]] = []
    fts_rank = {item_id: 1 - index / max(len(fts_ids), 1) for index, item_id in enumerate(fts_ids)}
    for row in rows:
        searchable = " ".join((row["identificador"], row["titulo"], row["texto_vigente"], row["assunto_tags"])).lower()
        unique_tokens = set(tokens)
        overlap = sum(1 for token in unique_tokens if token in searchable) / max(len(unique_tokens), 1)
        exact = 1.0 if query.lower() in searchable else overlap
        try:
            vector = json.loads(row["embedding"])
        except (TypeError, json.JSONDecodeError):
            vector = []
        semantic = max(0.0, _cosine(query_vector, vector)) if vector else 0.0
        score = 0.45 * exact + 0.35 * fts_rank.get(int(row["id"]), 0.0) + 0.20 * semantic
        ranked.append((score, row))
    ranked.sort(key=lambda item: (item[0], item[1]["inicio_vigencia"]), reverse=True)

    devices = []
    for _score, row in ranked[:5]:
        signatories = []
        if row["tipo"] == "CONVENIO_ICMS":
            try:
                signatories = json.loads(row["ufs_signatarias"] or "[]")
            except (TypeError, json.JSONDecodeError):
                signatories = []
        abrangencia = (
            " / ".join(signatories) + " / Signatários"
            if signatories and "ALL" not in signatories
            else (
                "Nacional"
                if row["esfera"] in {"FEDERAL", "NACIONAL"}
                else str(row["uf"] or "Estadual")
            )
        )
        effective_date = (
            row["dispositivo_inicio_vigencia"] or row["inicio_vigencia"]
        )
        try:
            effective_label = date.fromisoformat(str(effective_date)).strftime("%d/%m/%Y")
        except (TypeError, ValueError):
            effective_label = str(effective_date or "")
        devices.append(
            {
                "norma": f"{row['titulo']} ({row['tipo']} {row['numero']}/{row['ano']})",
                "artigo": row["identificador"],
                "abrangencia": abrangencia,
                "data_inicio_vigencia": effective_date,
                "vigencia_badge_label": f"Vigente desde {effective_label}",
                "vigencia": (
                    f"{row['dispositivo_inicio_vigencia'] or row['inicio_vigencia']} a "
                    f"{row['dispositivo_fim_vigencia'] or row['fim_vigencia'] or 'vigente'}"
                ),
                "texto": row["texto_vigente"],
                "url": row["url_oficial"],
            }
        )

    summary = (
        f"Encontrados {len(devices)} dispositivo(s) vigente(s) para {reference.strftime('%d/%m/%Y')}."
        if devices
        else f"Nenhum dispositivo vigente encontrado para a consulta na data-base {reference.strftime('%d/%m/%Y')}."
    )
    legal_blocks = [
        {
            "type": "legal_citation",
            "norma": item["norma"],
            "dispositivo": item["artigo"],
            "vigencia_badge": {
                "label": item["vigencia_badge_label"],
                "variant": "success",
            },
            "abrangencia": item["abrangencia"],
            "resumo_pratico": item["texto"][:280].strip(),
            "texto_literal": item["texto"],
            "url_oficial": item["url"],
        }
        for item in devices
    ]
    payload = {
        "llm_context": {"resumo": summary, "dispositivos": devices},
        "ui_blocks": [
            {
                "type": "alert_banner",
                "severity": "info",
                "title": "Base legal vigente",
                "description": f"Base legal verificada para vigência em {reference.strftime('%d/%m/%Y')}.",
            },
            *legal_blocks,
        ],
    }
    return ToolResponse.model_validate(payload).model_dump()


def get_applicable_legislation_updates(
    ufs: list[str],
    since: date | None = None,
) -> list[dict[str, str]]:
    """Lista normas vigentes atualizadas no período e aplicáveis às UFs informadas."""
    normalized_ufs = {
        str(value).strip().upper() for value in ufs if str(value).strip()
    }
    if not normalized_ufs:
        return []
    cutoff = (since or date.today()).isoformat()
    with get_conn() as conn:
        init_legal_schema(conn)
        rows = conn.execute(
            """
            SELECT tipo, numero, ano, titulo, esfera, uf, ufs_signatarias,
                   status_vigencia, url_oficial, atualizado_em
            FROM legislacao_normas
            WHERE status_vigencia IN ('VIGENTE', 'PARCIALMENTE_REVOGADA')
              AND atualizado_em >= ?
            ORDER BY atualizado_em DESC, ano DESC, numero DESC
            """,
            (cutoff,),
        ).fetchall()
    updates: list[dict[str, str]] = []
    for row in rows:
        applicable = row["esfera"] in {"FEDERAL", "NACIONAL"}
        if row["tipo"] == "CONVENIO_ICMS":
            try:
                signatories = set(json.loads(row["ufs_signatarias"] or "[]"))
            except (TypeError, json.JSONDecodeError):
                signatories = set()
            applicable = "ALL" in signatories or bool(normalized_ufs.intersection(signatories))
        elif row["esfera"] == "ESTADUAL":
            applicable = row["uf"] in normalized_ufs
        if applicable:
            updates.append({
                "tipo": str(row["tipo"]),
                "numero": str(row["numero"]),
                "ano": str(row["ano"]),
                "titulo": str(row["titulo"]),
                "url_oficial": str(row["url_oficial"]),
                "atualizado_em": str(row["atualizado_em"]),
            })
    return updates


def revoke_legal_devices(
    uf: str,
    identifiers: list[str],
    norma_revogadora: str,
    data_revogacao: str,
) -> int:
    """Inativa artigos específicos do RICMS atingidos por decreto estadual."""
    normalized_uf = uf.strip().upper()
    effective_date = date.fromisoformat(data_revogacao).isoformat()
    updated = 0
    with get_conn() as conn:
        init_legal_schema(conn)
        for identifier in identifiers:
            article = re.match(r"\s*Art\.?\s*(\d+)", identifier, re.I)
            if not article:
                continue
            article_number = article.group(1)
            candidates = conn.execute(
                """
                SELECT d.id, d.identificador
                FROM legislacao_dispositivos d
                JOIN legislacao_normas n ON n.id=d.norma_id
                WHERE n.tipo='RICMS' AND n.uf=? AND d.ativo=1
                """,
                (normalized_uf,),
            ).fetchall()
            device_ids = [
                int(row["id"])
                for row in candidates
                if (
                    match := re.match(r"\s*Art\.?\s*(\d+)", str(row["identificador"]), re.I)
                )
                and match.group(1) == article_number
            ]
            for device_id in device_ids:
                cursor = conn.execute(
                    """
                    UPDATE legislacao_dispositivos
                    SET ativo=0, fim_vigencia=?, norma_revogadora=?
                    WHERE id=? AND ativo=1
                    """,
                    (effective_date, norma_revogadora, device_id),
                )
                updated += cursor.rowcount
        if updated:
            conn.execute(
                """
                UPDATE legislacao_normas SET status_vigencia='PARCIALMENTE_REVOGADA',
                    norma_revogadora=?, atualizado_em=?
                WHERE tipo='RICMS' AND uf=? AND status_vigencia='VIGENTE'
                """,
                (norma_revogadora, date.today().isoformat(), normalized_uf),
            )
    return updated


INITIAL_OFFICIAL_SOURCES = [
    {
        "tipo": "EMENDA_CONSTITUCIONAL",
        "numero": "132",
        "ano": 2023,
        "titulo": "Emenda Constitucional nº 132, de 20 de dezembro de 2023",
        "esfera": "NACIONAL",
        "data_publicacao": "2023-12-21",
        "inicio_vigencia": "2023-12-21",
        "status_vigencia": "VIGENTE",
        "url_oficial": "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc132.htm",
        "assunto_tags": ["reforma tributária", "IBS", "CBS", "IS"],
    },
    {
        "tipo": "LEI_COMPLEMENTAR",
        "numero": "214",
        "ano": 2025,
        "titulo": "Lei Complementar nº 214, de 16 de janeiro de 2025",
        "esfera": "NACIONAL",
        "data_publicacao": "2025-01-16",
        "inicio_vigencia": "2025-01-16",
        "status_vigencia": "VIGENTE",
        "url_oficial": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm",
        "assunto_tags": ["reforma tributária", "IBS", "CBS", "IS"],
    },
    {
        "tipo": "NOTA_TECNICA",
        "numero": "2026.008",
        "ano": 2026,
        "titulo": "Nota Técnica 2026.008 — Versão 1.02 — NF-e/NFC-e Valor Líquido",
        "esfera": "NACIONAL",
        # O corpo indica novembro/2026; o dia vem do metadado /CreationDate do PDF oficial.
        "data_publicacao": "2026-11-13",
        "inicio_vigencia": "2026-11-13",
        "status_vigencia": "VIGENTE",
        "url_oficial": "https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=rOcNQUi7Alw=",
        "formato": "pdf",
        "assunto_tags": ["NF-e", "NFC-e", "RTC", "valor líquido", "regras de validação"],
        # Datas de produção da v1.02; as regras com implementação futura ficam inativas.
        "dispositivos_vigencia": {
            "Cronograma de implantação": {"inicio_vigencia": "2026-11-13"},
            "*": {"inicio_vigencia": "2026-12-14"},
            "NB01-30": {"inicio_vigencia": "2027-03-01"},
            "VB01-10": {"ativo": False},
            "VB01-20": {"ativo": False},
        },
    },
]


def seed_initial_legislation(
    nt_pdf_path: str | None = None,
    nt_only: bool = False,
) -> list[dict[str, Any]]:
    """Carrega EC 132, LC 214 e NT 2026.008 a partir das fontes oficiais."""
    if nt_only and not nt_pdf_path:
        raise ValueError("--nt-only requer --nt-pdf com o arquivo oficial da NT.")
    sources = (
        [source for source in INITIAL_OFFICIAL_SOURCES if source["tipo"] == "NOTA_TECNICA"]
        if nt_only
        else INITIAL_OFFICIAL_SOURCES
    )
    results = []
    for source in sources:
        if source["tipo"] == "NOTA_TECNICA" and nt_pdf_path:
            from pathlib import Path

            results.append(ingerir_legislacao_oficial(source, Path(nt_pdf_path).read_bytes()))
        else:
            results.append(ingerir_legislacao_oficial(source))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Carrega legislação oficial na base local.")
    parser.add_argument("--seed", action="store_true", help="Baixa e indexa a carga legal inicial.")
    parser.add_argument("--nt-pdf", help="Usa um PDF local da NT 2026.008 em vez de baixá-lo.")
    parser.add_argument("--nt-only", action="store_true", help="Indexa somente a NT local, sem baixar Planalto.")
    args = parser.parse_args()
    if not args.seed:
        parser.error("Use --seed para carregar as fontes oficiais iniciais.")
    print(
        json.dumps(
            seed_initial_legislation(args.nt_pdf, nt_only=args.nt_only),
            ensure_ascii=False,
            indent=2,
        )
    )
