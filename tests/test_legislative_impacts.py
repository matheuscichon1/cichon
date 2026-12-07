import json
from datetime import date, timedelta
from decimal import Decimal

from app.agent.tools import TOOL_DECLARATIONS, TOOL_HANDLERS, ToolContext, execute_tool
from app.agent.orchestrator import _plan_deterministic_tools
from app.auth import db as auth_db
from app.legal_knowledge import init_legal_schema, ingerir_legislacao_oficial
from app.legislative_impacts import _extract_norm_triggers, init_impact_schema
from app.models import (
    BatchReviewReport,
    InvoiceItem,
    InvoiceSummary,
    ParsedInvoice,
    PartyInfo,
    ReviewReport,
)
from app.routers import fiscal_alerts
from app.storage import init_app_db, save_batch_report


def _setup_database(monkeypatch, tmp_path, companies):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "impacts.db")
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
            CREATE TABLE analyzed_notes (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                findings_json TEXT NOT NULL,
                analyzed_at REAL NOT NULL
            )
            """
        )
        init_legal_schema(conn)
        init_impact_schema(conn)
        conn.executemany(
            """
            INSERT INTO companies
                (id, user_id, cnpj, razao_social, uf, regime_tributario)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            companies,
        )
        for company_id, user_id, *_ in companies:
            conn.execute(
                """
                INSERT INTO analyzed_notes
                    (id, user_id, filename, doc_type, findings_json, analyzed_at)
                VALUES (?, ?, ?, 'nfe', '[]', ?)
                """,
                (company_id, user_id, f"invoice-{company_id}.xml", date.today().isoformat()),
            )


def _insert_item(company_id: int, ncm: str, cfop: str, amount: float):
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO fiscal_documento_itens (
                empresa_id, user_id, analyzed_note_id, numero_item, chave_acesso,
                ncm, cfop, valor_item, status_sefaz, data_emissao
            ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, 'AUTORIZADA', ?)
            """,
            (
                company_id, 10, company_id, f"key-{company_id}", ncm, cfop,
                amount, (date.today() - timedelta(days=30)).isoformat(),
            ),
        )


def _norm_metadata(
    *,
    number: str,
    kind: str = "NOTA_TECNICA",
    sphere: str = "NACIONAL",
    uf: str | None = None,
) -> dict:
    today = date.today().isoformat()
    return {
        "tipo": kind,
        "numero": number,
        "ano": date.today().year,
        "titulo": f"NT {number} — leiaute IBS/CBS",
        "esfera": sphere,
        "uf": uf,
        "data_publicacao": today,
        "inicio_vigencia": today,
        "status_vigencia": "VIGENTE",
        "url_oficial": f"https://example.gov/{number}",
    }


def test_new_norm_creates_high_impact_with_90_day_volume(monkeypatch, tmp_path):
    _setup_database(
        monkeypatch,
        tmp_path,
        [(1, 10, "12345678000195", "Empresa PR", "PR", "Lucro Presumido")],
    )
    _insert_item(1, "85171300", "5102", 68400.00)
    synthesized = []

    def fake_synthesis(*, company, norm, matches, excerpts, fallback):
        synthesized.append((company["id"], norm["id"], matches, excerpts))
        return {
            "nivel_risco": "ALTO",
            "resumo_impacto": "A NT afeta produto movimentado pela empresa.",
            "acao_recomendada": "Revisar CST e cClassTrib antes da vigência.",
        }

    monkeypatch.setattr(
        "app.legislative_impacts._synthesize_impact", fake_synthesis
    )
    result = ingerir_legislacao_oficial(
        _norm_metadata(number="2026.008"),
        "NT 2026.008. NCM 8517.13.00 e CFOP 5102; leiaute IBS/CBS.",
    )

    with auth_db.get_conn() as conn:
        impact = conn.execute(
            """
            SELECT nivel_risco, motivos_match, resumo_impacto
            FROM legislacao_impacto_empresa WHERE empresa_id=1
            """
        ).fetchone()
    matching = json.loads(impact["motivos_match"])
    assert result["impactos_avaliados"] == 1
    assert impact["nivel_risco"] == "ALTO"
    assert matching["ncms_afetados"] == ["85171300"]
    assert matching["cfops_afetados"] == ["5102"]
    assert matching["volume_financeiro_90d"] == 68400.0
    assert len(synthesized) == 1


def test_impact_engine_filters_other_uf_and_unmoved_ncm(monkeypatch, tmp_path):
    _setup_database(
        monkeypatch,
        tmp_path,
        [
            (1, 10, "12345678000195", "Empresa PR", "PR", "Lucro Presumido"),
            (2, 20, "98765432000198", "Empresa SP", "SP", "Simples Nacional"),
        ],
    )
    _insert_item(1, "85171300", "5102", 1000)
    _insert_item(2, "85171300", "5102", 2000)
    monkeypatch.setattr(
        "app.legislative_impacts._synthesize_impact",
        lambda **_kwargs: {
            "nivel_risco": "ALTO",
            "resumo_impacto": "Impacto encontrado.",
            "acao_recomendada": "Revisar cadastro.",
        },
    )
    state_result = ingerir_legislacao_oficial(
        _norm_metadata(number="123", kind="DECRETO_ESTADUAL", sphere="ESTADUAL", uf="SP"),
        "Regra aplicável ao NCM 8517.13.00.",
    )
    unmatched_result = ingerir_legislacao_oficial(
        _norm_metadata(number="124", kind="DECRETO_ESTADUAL", sphere="ESTADUAL", uf="PR"),
        "Regra específica para o NCM 8504.40.00.",
    )
    with auth_db.get_conn() as conn:
        rows = conn.execute(
            "SELECT empresa_id, norma_id FROM legislacao_impacto_empresa ORDER BY norma_id"
        ).fetchall()
        state_norm = conn.execute(
            "SELECT id FROM legislacao_normas WHERE numero='123'"
        ).fetchone()

    assert state_result["impactos_avaliados"] == 1
    assert unmatched_result["impactos_avaliados"] == 0
    assert [(row["empresa_id"], row["norma_id"]) for row in rows] == [
        (2, state_norm["id"])
    ]


def test_fiscal_alerts_show_unread_impacts_and_tool_can_mark_read(monkeypatch, tmp_path):
    _setup_database(
        monkeypatch,
        tmp_path,
        [(1, 10, "12345678000195", "Empresa PR", "PR", "Lucro Presumido")],
    )
    _insert_item(1, "85171300", "5102", 68400.00)
    monkeypatch.setattr(
        "app.legislative_impacts._synthesize_impact",
        lambda **_kwargs: {
            "nivel_risco": "ALTO",
            "resumo_impacto": "A regra alcança produto vendido pela empresa.",
            "acao_recomendada": "Revisar CST.",
        },
    )
    ingerir_legislacao_oficial(
        _norm_metadata(number="2026.008"),
        "NT 2026.008: NCM 8517.13.00, IBS e CBS no leiaute.",
    )
    monkeypatch.setattr(fiscal_alerts, "get_a1_certificate_metadata", lambda _user: {})
    monkeypatch.setattr(fiscal_alerts, "query_analyzed_notes", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(fiscal_alerts, "lookup_cnpj_brasilapi", lambda _cnpj: None)

    response = fiscal_alerts.fiscal_alerts(user_id=10)
    impact_banner = next(
        item for item in response["items"]
        if "Impacto Tributário Detectado" in item["title"]
    )
    assert impact_banner["data"]["severity"] == "critical"
    assert "R$ 68.400,00" in impact_banner["data"]["description"]

    assert "consultar_impactos_legislativos" in TOOL_HANDLERS
    declaration = next(
        item for item in TOOL_DECLARATIONS
        if item["name"] == "consultar_impactos_legislativos"
    )
    assert declaration["parameters"]["properties"]["apenas_nao_lidos"]["type"] == "boolean"
    ctx = ToolContext(user_id=10, attachment_ids=[])
    result = execute_tool("consultar_impactos_legislativos", {}, ctx)
    assert result.ok
    assert result.rich_blocks[0]["type"] == "kpi_row"
    assert result.rich_blocks[1]["data"]["rows"][0]["row_actions"][0]["action_type"] == "send_query"

    read_result = execute_tool(
        "consultar_impactos_legislativos",
        {"marcar_lido_id": 1},
        ctx,
    )
    assert read_result.ok
    assert "marcado como lido" in read_result.summary
    assert execute_tool(
        "consultar_impactos_legislativos", {}, ctx
    ).data["impactos"] == []


def test_authorized_parsed_invoice_items_are_persisted_for_company(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "persisted-items.db")
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE companies (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                cnpj TEXT NOT NULL,
                razao_social TEXT NOT NULL,
                uf TEXT NOT NULL DEFAULT 'SP',
                regime_tributario TEXT NOT NULL DEFAULT 'Simples Nacional',
                created_at REAL NOT NULL,
                UNIQUE(user_id, cnpj)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO companies (id, user_id, cnpj, razao_social, uf, regime_tributario, created_at)
            VALUES (1, 10, '12345678000195', 'Empresa PR', 'PR', 'Lucro Presumido', 1)
            """
        )
    init_app_db()
    parsed = ParsedInvoice(
        document_type="nfe",
        filename="authorized.xml",
        access_key="1" * 44,
        issue_date=date.today().isoformat(),
        operation_type="1",
        destination_id="2",
        emitter=PartyInfo(cnpj="98765432000198"),
        recipient=PartyInfo(cnpj="12345678000195"),
        items=[
            InvoiceItem(
                number=1,
                code="PROD-1",
                ncm="85171300",
                cfop="5102",
                quantity=Decimal("2"),
                unit_value=Decimal("61.725"),
                total_value=Decimal("123.45"),
                icms_cst="000",
                cst_ibscbs="000",
                c_class_trib="000001",
            )
        ],
        has_protocol=True,
        protocol_status="100",
    )
    report = BatchReviewReport(
        total_files=1,
        approved_count=1,
        warning_count=0,
        rejected_count=0,
        total_issues=0,
        reports=[
            ReviewReport(
                filename="authorized.xml",
                document_type="nfe",
                status="aprovada",
                summary=InvoiceSummary(
                    document_type="nfe",
                    number="10",
                    access_key=parsed.access_key,
                    issue_date=parsed.issue_date,
                    total_value="123.45",
                    has_protocol=True,
                ),
                counts={},
                issues=[],
            )
        ],
    )

    save_batch_report(
        10, report, parsed_invoices={"authorized.xml": parsed}
    )
    with auth_db.get_conn() as conn:
        item = conn.execute(
            """
            SELECT empresa_id, codigo_produto, ncm, cfop, cst_icms, cst_ibscbs,
                   c_class_trib, valor_unitario, quantidade, valor_item,
                   status_sefaz, documento_id
            FROM fiscal_documento_itens
            """
        ).fetchone()
        document = conn.execute(
            "SELECT tipo_operacao, id_destino, status_sefaz FROM fiscal_documentos"
        ).fetchone()

    item_data = dict(item)
    assert item_data.pop("documento_id") > 0
    assert item_data == {
        "empresa_id": 1,
        "codigo_produto": "PROD-1",
        "ncm": "85171300",
        "cfop": "5102",
        "cst_icms": "000",
        "cst_ibscbs": "000",
        "c_class_trib": "000001",
        "valor_unitario": 61.725,
        "quantidade": 2.0,
        "valor_item": 123.45,
        "status_sefaz": "AUTORIZADA",
    }
    assert dict(document) == {
        "tipo_operacao": "SAIDA",
        "id_destino": "2",
        "status_sefaz": "AUTORIZADA",
    }


def test_deterministic_router_marks_impact_read_from_row_action():
    planned, direct = _plan_deterministic_tools(
        "Marcar impacto legislativo 12 como lido", [], user_id=10
    )

    assert direct is None
    assert planned == [
        ("consultar_impactos_legislativos", {"marcar_lido_id": 12})
    ]


def test_norm_trigger_extraction_reads_multiple_product_codes_and_regimes():
    triggers = _extract_norm_triggers(
        "NCMs 2203.00.00, 8517.13 e 8504; CFOPs 5102 e 6108. "
        "Lucro Presumido, IBS, CBS, ICMS-ST e DIFAL."
    )

    assert triggers["ncms"] == ["22030000", "8504", "851713"]
    assert triggers["cfops"] == ["5102", "6108"]
    assert triggers["regimes"] == ["Lucro Presumido"]
    assert triggers["concepts"] == ["CBS", "DIFAL", "IBS", "ST"]
