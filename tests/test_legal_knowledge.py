import json
from datetime import date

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
    get_applicable_legislation_updates,
    init_legal_schema,
    ingerir_legislacao_oficial,
)
import app.legislative_collectors as legislative_collectors
from app.legislative_collectors import (
    _extract_signatories,
    _revoked_ricms_articles,
    active_company_ufs,
    coletar_convenios_icms_confaz,
)
from app.routers.fiscal_alerts import _weekly_legislation_alert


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
    assert result["ui_blocks"][1]["type"] == "legal_citation"
    assert result["ui_blocks"][1]["dispositivo"] == "Art. 1º"
    assert result["ui_blocks"][1]["texto_literal"] == "regra de teste para IBS CBS"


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
    assert len(result["ui_blocks"]) == 1
    assert result["ui_blocks"][0]["type"] == "alert_banner"


def _convenio(number: str, signatories: list[str], text: str) -> dict:
    return {
        "tipo": "CONVENIO_ICMS",
        "numero": number,
        "ano": 2026,
        "titulo": f"Convênio ICMS {number}/2026",
        "esfera": "NACIONAL",
        "data_publicacao": "2026-01-01",
        "inicio_vigencia": "2026-01-01",
        "status_vigencia": "VIGENTE",
        "url_oficial": f"https://confaz.example/{number}",
        "ufs_signatarias": signatories,
    }


def test_convenio_signatories_filter_search_by_company_uf(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "signatories.db")
    ingerir_legislacao_oficial(
        _convenio("010", ["SP"], "Cláusula primeira. Regra de ICMS interestadual."),
        "Cláusula primeira. Regra de ICMS interestadual.",
    )
    ingerir_legislacao_oficial(
        _convenio("011", ["PR", "SC"], "Cláusula primeira. Regra de ICMS interestadual."),
        "Cláusula primeira. Regra de ICMS interestadual.",
    )
    result = consultar_legislacao_ativa(
        "regra de ICMS interestadual", data_referencia="2026-03-01", ufs=["PR"]
    )

    assert [item["norma"] for item in result["llm_context"]["dispositivos"]] == [
        "Convênio ICMS 011/2026 (CONVENIO_ICMS 011/2026)"
    ]


def test_updated_ricms_inactivates_removed_article_and_records_amending_decree(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "ricms.db")
    today = date.today().isoformat()
    ricms = {
        "tipo": "RICMS", "numero": "7871", "ano": 2017, "titulo": "RICMS Paraná",
        "esfera": "ESTADUAL", "uf": "PR", "data_publicacao": "2017-09-29",
        "inicio_vigencia": "2017-10-01", "status_vigencia": "VIGENTE",
        "url_oficial": "https://example.gov/ricms",
    }
    decree = {
        "tipo": "DECRETO_ESTADUAL", "numero": "123", "ano": date.today().year,
        "titulo": "Decreto Estadual 123/2026", "esfera": "ESTADUAL", "uf": "PR",
        "data_publicacao": today, "inicio_vigencia": today, "status_vigencia": "VIGENTE",
        "url_oficial": "https://example.gov/decreto-123",
    }

    class FakeRicmsCollector:
        def __init__(self, _uf):
            pass

        def collect(self):
            return [
                legislative_collectors.LegislativeDocument(
                    ricms,
                    "<p>Art. 1º Regra geral.</p><p>Art. 2º Regra substituída.</p>",
                ),
                legislative_collectors.LegislativeDocument(
                    decree, "O Decreto Estadual 123/2026 revoga o art. 2º do RICMS."
                ),
            ]

    monkeypatch.setattr(legislative_collectors, "coletar_convenios_icms_confaz", lambda: [])
    monkeypatch.setattr(
        legislative_collectors, "RICMS_COLLECTORS", {"PR": FakeRicmsCollector}
    )
    legislative_collectors.run_legislative_sync(["PR"])

    with auth_db.get_conn() as conn:
        removed = conn.execute(
            """
            SELECT ativo, fim_vigencia, norma_revogadora
            FROM legislacao_dispositivos WHERE identificador LIKE 'Art. 2%'
            """
        ).fetchone()
    assert removed["ativo"] == 0
    assert removed["fim_vigencia"] == today
    assert removed["norma_revogadora"] == "Decreto Estadual 123/2026"


def test_weekly_legislation_alerts_only_include_company_uf(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "alerts.db")
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE companies (
                id INTEGER PRIMARY KEY, user_id INTEGER, cnpj TEXT, razao_social TEXT,
                uf TEXT, regime_tributario TEXT NOT NULL DEFAULT 'Simples Nacional',
                atividade_principal TEXT NOT NULL DEFAULT '',
                regras_especificas TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.executemany(
            "INSERT INTO companies (id, user_id, cnpj, razao_social, uf) VALUES (?, ?, ?, ?, ?)",
            [(1, 21, "1", "Empresa PR", "PR"), (2, 22, "2", "Empresa SP", "SP")],
        )
    today = date.today().isoformat()
    for metadata, content in (
        (
            _convenio("020", ["SP"], "Cláusula primeira. Regra de ICMS específica."),
            "Cláusula primeira. Regra de ICMS específica.",
        ),
        (
            _convenio("021", ["PR"], "Cláusula primeira. Regra de ICMS paranaense."),
            "Cláusula primeira. Regra de ICMS paranaense.",
        ),
    ):
        metadata["data_publicacao"] = today
        metadata["inicio_vigencia"] = today
        ingerir_legislacao_oficial(metadata, content)

    assert active_company_ufs(21) == ["PR"]
    updates = get_applicable_legislation_updates(["PR"], since=date.today())
    assert [item["numero"] for item in updates] == ["021"]
    alert = _weekly_legislation_alert(["PR"], today=date.today())
    assert alert is not None
    assert "021" in alert["data"]["description"]
    assert "020" not in alert["data"]["description"]


def test_legacy_norm_migration_preserves_device_foreign_key(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "legacy.db")
    with auth_db.get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE legislacao_normas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL CHECK(tipo IN ('LEI_COMPLEMENTAR', 'EMENDA_CONSTITUCIONAL')),
                numero TEXT NOT NULL, ano INTEGER NOT NULL, titulo TEXT NOT NULL,
                esfera TEXT NOT NULL CHECK(esfera IN ('FEDERAL', 'NACIONAL', 'ESTADUAL')),
                uf TEXT, data_publicacao TEXT NOT NULL, inicio_vigencia TEXT NOT NULL,
                fim_vigencia TEXT,
                status_vigencia TEXT NOT NULL CHECK(status_vigencia IN
                    ('VIGENTE', 'PARCIALMENTE_REVOGADA', 'REVOGADA', 'EM_VACATIO')),
                norma_revogadora TEXT, url_oficial TEXT NOT NULL, hash_conteudo TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            );
            CREATE TABLE legislacao_dispositivos (
                id INTEGER PRIMARY KEY, norma_id INTEGER NOT NULL
                    REFERENCES legislacao_normas(id) ON DELETE CASCADE,
                identificador TEXT NOT NULL, texto_vigente TEXT NOT NULL,
                assunto_tags TEXT NOT NULL DEFAULT '[]', embedding TEXT NOT NULL DEFAULT '[]',
                ativo INTEGER NOT NULL DEFAULT 1,
                UNIQUE(norma_id, identificador)
            );
            INSERT INTO legislacao_normas
                (id, tipo, numero, ano, titulo, esfera, data_publicacao, inicio_vigencia,
                 status_vigencia, url_oficial, hash_conteudo, atualizado_em)
            VALUES
                (1, 'LEI_COMPLEMENTAR', '1', 2025, 'Lei antiga', 'NACIONAL',
                 '2025-01-01', '2025-01-01', 'VIGENTE', 'https://example.gov/1',
                 'hash', '2025-01-01');
            INSERT INTO legislacao_dispositivos
                (id, norma_id, identificador, texto_vigente)
            VALUES (1, 1, 'Art. 1º', 'Texto preservado');
            """
        )
    with auth_db.get_conn() as conn:
        init_legal_schema(conn)
        device = conn.execute(
            "SELECT norma_id, texto_vigente FROM legislacao_dispositivos WHERE id=1"
        ).fetchone()
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        columns = {
            row["name"] for row in conn.execute(
                "PRAGMA table_info(legislacao_normas)"
            ).fetchall()
        }

    assert dict(device) == {"norma_id": 1, "texto_vigente": "Texto preservado"}
    assert violations == []
    assert "ufs_signatarias" in columns


def test_confaz_collector_extracts_states_from_official_convenio_page():
    class FakeResponse:
        def __init__(self, text: str):
            self.text = text
            self.content = text.encode()
            self.is_success = True

        def raise_for_status(self):
            return None

    class FakeClient:
        def get(self, url: str):
            if url.endswith("/2026"):
                return FakeResponse(
                    '<a href="/legislacao/convenios/2026/CV008_26">Convênio ICMS 008/2026</a>'
                )
            if url.endswith("/CV008_26"):
                return FakeResponse(
                    "<html><body><p>Convênio ICMS 008/2026</p>"
                    "<p>Publicado no DOU em 02/01/2026.</p>"
                    "<p>Estados do Paraná e São Paulo.</p>"
                    "<p>Substituição tributária do ICMS-ST.</p></body></html>"
                )
            return FakeResponse("<html><body>Convênio ICMS 142/2018.</body></html>")

    documents = coletar_convenios_icms_confaz(current_year=2026, client=FakeClient())
    collected = next(item for item in documents if item.metadata["numero"] == "008")

    assert collected.metadata["ufs_signatarias"] == ["PR", "SP"]
    assert collected.metadata["data_publicacao"] == "2026-01-02"
    assert "ICMS-ST" in collected.metadata["assunto_tags"]
    assert _extract_signatories("Estados: Mato Grosso do Sul.") == ["MS"]
    assert _revoked_ricms_articles("Fica revogado o art. 12 e 13 do RICMS.", {}) == [
        "Art. 12",
        "Art. 13",
    ]
    assert _revoked_ricms_articles(
        "Fica revogado o inciso II do art. 12 do RICMS.", {}
    ) == []
