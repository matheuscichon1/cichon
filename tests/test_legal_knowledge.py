import json

from app.agent.tools import TOOL_DECLARATIONS, TOOL_HANDLERS, ToolOutcome
from app.agent.orchestrator import (
    SYSTEM_PROMPT,
    _build_deterministic_reply,
    _plan_deterministic_tools,
)
from app.auth import db as auth_db
from app.legal_knowledge import (
    _split_chunks,
    consultar_legislacao_ativa,
    init_legal_schema,
    ingerir_legislacao_oficial,
)


def _insert_norm(
    conn,
    *,
    number: str,
    status: str = "VIGENTE",
    start: str = "2024-01-01",
    active: bool = True,
    device_start: str | None = None,
) -> None:
    cursor = conn.execute(
        """
        INSERT INTO legislacao_normas (
            tipo, numero, ano, titulo, esfera, data_publicacao, inicio_vigencia,
            status_vigencia, url_oficial, hash_conteudo, atualizado_em
        ) VALUES ('LEI_COMPLEMENTAR', ?, 2024, ?, 'NACIONAL', '2024-01-01', ?, ?, ?, 'hash', '2024-01-01')
        """,
        (number, f"Lei {number}", start, status, f"https://example.gov/{number}"),
    )
    conn.execute(
        """
        INSERT INTO legislacao_dispositivos (
            norma_id, identificador, texto_vigente, assunto_tags, embedding, ativo, inicio_vigencia
        ) VALUES (?, 'Art. 1º', ?, '[]', ?, ?, ?)
        """,
        (
            cursor.lastrowid,
            "regra de teste para IBS CBS",
            json.dumps([0.0] * 128),
            int(active),
            device_start,
        ),
    )


def test_legal_search_excludes_revoked_future_and_inactive_records(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "legal.db")
    with auth_db.get_conn() as conn:
        init_legal_schema(conn)
        _insert_norm(conn, number="active")
        _insert_norm(conn, number="revoked", status="REVOGADA")
        _insert_norm(conn, number="future", start="2030-01-01")
        _insert_norm(conn, number="future-device", device_start="2030-01-01")
        _insert_norm(conn, number="inactive", active=False)

    result = consultar_legislacao_ativa("regra de teste IBS CBS", data_referencia="2026-03-01")

    assert [item["norma"] for item in result["llm_context"]["dispositivos"]] == [
        "Lei active (LEI_COMPLEMENTAR active/2024)"
    ]
    assert result["ui_blocks"][0]["type"] == "alert_banner"
    assert result["ui_blocks"][1]["type"] == "table"


def test_ingestion_removes_struck_and_revoked_html_and_chunks_articles(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "ingest.db")
    metadata = {
        "tipo": "LEI_COMPLEMENTAR",
        "numero": "999",
        "ano": 2025,
        "titulo": "Lei de teste",
        "esfera": "NACIONAL",
        "data_publicacao": "2025-01-01",
        "inicio_vigencia": "2025-01-01",
        "status_vigencia": "VIGENTE",
        "url_oficial": "https://example.gov/lei",
    }

    result = ingerir_legislacao_oficial(
        metadata,
        """
        <html><body>
        <p>Art. 1º Regra atualmente vigente.</p>
        <p><del>Art. 2º Redação revogada.</del></p>
        <p>Art. 3º Redação anterior (Revogado pela Lei nº 1).</p>
        </body></html>
        """,
    )

    assert result["dispositivos_indexados"] == 1
    with auth_db.get_conn() as conn:
        rows = conn.execute("SELECT identificador, texto_vigente FROM legislacao_dispositivos").fetchall()
    assert len(rows) == 1
    assert rows[0]["identificador"] == "Art. 1º Regra atualmente vigente."
    assert "Redação revogada" not in rows[0]["texto_vigente"]
    assert "Revogado pela" not in rows[0]["texto_vigente"]


def test_technical_note_chunks_validation_rules_and_preserves_schedule_context():
    text = """
    Sumário
    1. Introdução
    3. Regras de Validação
    Cronograma menciona NB01-30 e início em 14/12/2026.
    1. Introdução
    Conteúdo inicial não é regra de validação.
    3. Regras de Validação
    B25-80 55 Regra de identificação.
    I11c-10 55/65 Regra de valor líquido.
    """

    chunks = _split_chunks(text, "NOTA_TECNICA", "NT 2026.008")

    assert [identifier for identifier, _content in chunks] == [
        "Cronograma de implantação",
        "B25-80 55 Regra de identificação.",
        "I11c-10 55/65 Regra de valor líquido.",
    ]
    assert all("Cronograma menciona NB01-30" in content for _identifier, content in chunks)


def test_legal_tool_is_registered_with_required_query():
    assert "consultar_legislacao_ativa" in TOOL_HANDLERS
    declaration = next(
        tool for tool in TOOL_DECLARATIONS if tool["name"] == "consultar_legislacao_ativa"
    )
    assert declaration["parameters"]["required"] == ["consulta"]
    assert callable(TOOL_HANDLERS["consultar_legislacao_ativa"])
    assert "data de vigência" in SYSTEM_PROMPT


def test_legal_queries_are_routed_to_active_legislation_search():
    planned, direct = _plan_deterministic_tools(
        "Qual a base legal da LC 214/2025 sobre IBS?", [], [], user_id=1
    )

    assert direct is None
    assert planned == [
        (
            "consultar_legislacao_ativa",
            {"consulta": "Qual a base legal da LC 214/2025 sobre IBS?"},
        )
    ]


def test_deterministic_reply_cites_norm_article_vigency_and_official_source():
    outcome = ToolOutcome(
        ok=True,
        summary="Encontrado 1 dispositivo vigente.",
        data={
            "dispositivos": [
                {
                    "norma": "Lei Complementar 214/2025",
                    "artigo": "Art. 1º",
                    "vigencia": "2025-01-16 a vigente",
                    "texto": "Institui IBS, CBS e IS.",
                    "url": "https://www.planalto.gov.br/lei.htm",
                }
            ]
        },
        rich_blocks=[],
        followups=[],
    )

    reply, _followups = _build_deterministic_reply(
        "Qual é a base legal?", [("consultar_legislacao_ativa", outcome)]
    )

    assert "Lei Complementar 214/2025" in reply
    assert "Art. 1º" in reply
    assert "2025-01-16" in reply
    assert "Fonte oficial" in reply


def test_legal_search_returns_empty_result_without_inventing_devices(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "empty.db")
    result = consultar_legislacao_ativa("cClassTrib não indexado", data_referencia="2026-03-01")

    assert result["llm_context"]["dispositivos"] == []
    assert "Nenhum dispositivo vigente" in result["llm_context"]["resumo"]
    assert result["ui_blocks"][1]["data"]["rows"] == []
