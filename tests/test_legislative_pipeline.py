from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.auth import db as auth_db
from app.legislative_collectors import LegislativeDocument
from app import legislative_pipeline as pipeline
from app.storage import init_app_db


SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def _setup_pipeline_db(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "pipeline.db")
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE companies (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                cnpj TEXT NOT NULL,
                razao_social TEXT NOT NULL,
                uf TEXT NOT NULL,
                regime_tributario TEXT NOT NULL,
                atividade_principal TEXT NOT NULL DEFAULT '',
                regras_especificas TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            INSERT INTO companies (
                id, user_id, cnpj, razao_social, uf, regime_tributario
            ) VALUES (1, 7, '11222333000181', 'Empresa Teste', 'SP', 'Lucro Real')
            """
        )
    init_app_db()
    pipeline.init_pipeline_schema()


def test_worker_lock_prevents_overlapping_cycles(monkeypatch, tmp_path):
    _setup_pipeline_db(monkeypatch, tmp_path)

    owner = pipeline.acquire_worker_lock(now=100, owner_id="worker-1", lease_seconds=60)

    assert owner == "worker-1"
    assert pipeline.acquire_worker_lock(now=101, owner_id="worker-2") is None
    assert pipeline.acquire_worker_lock(now=161, owner_id="worker-2") == "worker-2"


def test_schedule_uses_two_fixed_sao_paulo_runs():
    assert pipeline.next_scheduled_run(
        datetime(2026, 12, 7, 6, 29, tzinfo=SAO_PAULO)
    ) == datetime(2026, 12, 7, 6, 30, tzinfo=SAO_PAULO)
    assert pipeline.next_scheduled_run(
        datetime(2026, 12, 7, 6, 30, tzinfo=SAO_PAULO)
    ) == datetime(2026, 12, 7, 18, 30, tzinfo=SAO_PAULO)


def test_http_cache_skips_304_and_identical_content(monkeypatch, tmp_path):
    _setup_pipeline_db(monkeypatch, tmp_path)
    url = "https://nfe.fazenda.gov.br/regras"
    request = httpx.Request("GET", url)

    class FakeClient:
        def __init__(self):
            self.responses = [
                httpx.Response(200, headers={"etag": '"v1"'}, content=b"official", request=request),
                httpx.Response(304, request=request),
                httpx.Response(200, headers={"etag": '"v2"'}, content=b"official", request=request),
            ]
            self.request_headers = []

        def get(self, _url, *, headers, timeout):
            self.request_headers.append(headers)
            return self.responses.pop(0)

    client = FakeClient()

    first = pipeline.cached_http_get(
        client, url, allowed_hosts={"nfe.fazenda.gov.br"}
    )
    not_modified = pipeline.cached_http_get(
        client, url, allowed_hosts={"nfe.fazenda.gov.br"}
    )
    same_hash = pipeline.cached_http_get(
        client, url, allowed_hosts={"nfe.fazenda.gov.br"}
    )

    assert first is not None
    assert not_modified is None
    assert same_hash is None
    assert client.request_headers[1] == {"If-None-Match": '"v1"'}
    assert client.request_headers[2] == {"If-None-Match": '"v1"'}


def test_http_cache_reuses_cached_html_for_portal_discovery(monkeypatch, tmp_path):
    _setup_pipeline_db(monkeypatch, tmp_path)
    url = "https://nfe.fazenda.gov.br/portal/documentos"
    request = httpx.Request("GET", url)

    class FakeClient:
        def __init__(self):
            self.responses = [
                httpx.Response(
                    200,
                    headers={"etag": '"docs-v1"', "content-type": "text/html"},
                    content=b"<html>official links</html>",
                    request=request,
                ),
                httpx.Response(304, request=request),
            ]

        def get(self, _url, *, headers, timeout):
            return self.responses.pop(0)

    client = FakeClient()
    pipeline.cached_http_get(
        client,
        url,
        allowed_hosts={"nfe.fazenda.gov.br"},
        reuse_cached_body=True,
    )
    reused = pipeline.cached_http_get(
        client,
        url,
        allowed_hosts={"nfe.fazenda.gov.br"},
        reuse_cached_body=True,
    )

    assert reused is not None
    assert reused.content == b"<html>official links</html>"


def test_source_alert_requires_three_failures_and_more_than_36_hours(
    monkeypatch,
    tmp_path,
):
    _setup_pipeline_db(monkeypatch, tmp_path)
    now = 2_000_000.0
    with auth_db.get_conn() as conn:
        for offset in (3, 2, 1):
            conn.execute(
                """
                INSERT INTO legislacao_sync_logs (
                    fonte, status, started_at, completed_at, processed_count,
                    changed_count, error_message
                ) VALUES ('DOU_FISCAL', 'failed', ?, ?, 0, 0, 'timeout')
                """,
                (now - offset * 3600, now - offset * 3600),
            )
        for offset in (40, 39, 38):
            conn.execute(
                """
                INSERT INTO legislacao_sync_logs (
                    fonte, status, started_at, completed_at, processed_count,
                    changed_count, error_message
                ) VALUES ('CONFAZ', 'failed', ?, ?, 0, 0, 'timeout')
                """,
                (now - offset * 3600, now - offset * 3600),
            )

    assert pipeline.unhealthy_collector_sources(now=now) == [
        {
            "fonte": "CONFAZ",
            "ultima_sincronizacao_bem_sucedida": "nunca",
        }
    ]


def test_simulated_dou_act_updates_ncm_matrix_and_creates_company_impact(
    monkeypatch,
    tmp_path,
):
    _setup_pipeline_db(monkeypatch, tmp_path)
    with auth_db.get_conn() as conn:
        note = conn.execute(
            """
            INSERT INTO analyzed_notes (
                user_id, filename, doc_type, status, findings_json, analyzed_at
            ) VALUES (7, 'nota.xml', 'nfe', 'Aprovada', '[]', 0)
            """
        )
        conn.execute(
            """
            INSERT INTO fiscal_documento_itens (
                empresa_id, user_id, analyzed_note_id, numero_item, chave_acesso,
                ncm, cfop, valor_item, status_sefaz, data_emissao
            ) VALUES (1, 7, ?, 1, '1', '12345678', '5102', 100, 'AUTORIZADA', '2026-12-07')
            """,
            (int(note.lastrowid),),
        )

    document = LegislativeDocument(
        {
            "tipo": "DECRETO",
            "numero": "9001",
            "ano": 2026,
            "titulo": "Ato fiscal sobre benefício tributário",
            "esfera": "FEDERAL",
            "data_publicacao": "2026-12-07",
            "inicio_vigencia": "2027-01-01",
            "status_vigencia": "VIGENTE",
            "url_oficial": "https://www.in.gov.br/web/dou/-/ato-fiscal-9001",
            "formato": "html",
        },
        "Ato tributário que altera benefícios fiscais aplicáveis a produtos selecionados.",
    )
    extraction = {
        "tipo_atualizacao": "BENEFICIO_NCM_RTC",
        "ncms_afetados": ["12345678"],
        "ufs_afetadas": ["SP"],
        "c_benef_codigos": [],
        "cst_afetados": ["200"],
        "c_class_trib_codigos": ["000001"],
        "inicio_vigencia": "2027-01-01",
        "fim_vigencia": "",
        "revoga_ato_anterior": "",
    }

    monkeypatch.setattr(pipeline, "_official_client", lambda: nullcontext(object()))
    monkeypatch.setattr(pipeline, "coletar_portal_nfe", lambda _client: [])
    monkeypatch.setattr(pipeline, "coletar_confaz", lambda _client: [])
    monkeypatch.setattr(pipeline, "coletar_dou_fiscal", lambda _client: [document])
    monkeypatch.setattr(pipeline, "coletar_estaduais_ativos", lambda _client: [])
    monkeypatch.setattr(pipeline, "coletar_tabela_ncm_vigente", lambda _client: [])
    monkeypatch.setattr(pipeline, "_structured_extraction", lambda _text: extraction)

    result = pipeline.run_normative_sync()

    assert result["status"] == "completed"
    with auth_db.get_conn() as conn:
        matrix = conn.execute(
            """
            SELECT ncm, uf, inicio_vigencia, tipo_atualizacao
            FROM ncm_matriz_tributaria
            WHERE origem='NORMA'
            """
        ).fetchone()
        impact = conn.execute(
            """
            SELECT empresa_id FROM legislacao_impacto_empresa
            WHERE empresa_id=1
            """
        ).fetchone()
        act = conn.execute(
            "SELECT fonte, numero_ato FROM diario_oficial_atos"
        ).fetchone()

    assert dict(matrix) == {
        "ncm": "12345678",
        "uf": "SP",
        "inicio_vigencia": "2027-01-01",
        "tipo_atualizacao": "BENEFICIO_NCM_RTC",
    }
    assert dict(impact) == {"empresa_id": 1}
    assert dict(act) == {"fonte": "DOU_FISCAL", "numero_ato": "9001"}
