from datetime import date, timedelta

from app.agent.fiscal_audit import audit_invoice_xml
from app.agent.historical_anomalies import obter_baseline_historico_90d
from app.auth import db as auth_db
from app.storage import init_app_db


def _setup_company_history_db(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "historical-anomalies.db")
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE companies (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                cnpj TEXT NOT NULL,
                razao_social TEXT NOT NULL,
                uf TEXT NOT NULL DEFAULT 'SP',
                regime_tributario TEXT NOT NULL DEFAULT 'Lucro Real',
                created_at REAL NOT NULL,
                UNIQUE(user_id, cnpj)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO companies (
                id, user_id, cnpj, razao_social, uf, regime_tributario, created_at
            ) VALUES (1, 7, '11222333000181', 'Empresa Histórico', 'SP', 'Lucro Real', 0)
            """
        )
    init_app_db()


def _insert_historical_item(
    *,
    code: str,
    ncm: str = "12345678",
    status: str = "AUTORIZADA",
    cst_icms: str = "000",
    cst_ibscbs: str = "000",
    c_class_trib: str = "000001",
    cfop: str = "5102",
    unit_price: float = 100.0,
    quantity: float = 1.0,
    operation: str = "SAIDA",
    scope: str = "1",
):
    with auth_db.get_conn() as conn:
        note = conn.execute(
            """
            INSERT INTO analyzed_notes (
                user_id, filename, doc_type, status, findings_json, analyzed_at
            ) VALUES (7, ?, 'nfe', 'Aprovada', '[]', 0)
            """,
            (f"{code}-{status}-{unit_price}.xml",),
        )
        note_id = int(note.lastrowid)
        document = conn.execute(
            """
            INSERT INTO fiscal_documentos (
                empresa_id, user_id, analyzed_note_id, chave_acesso,
                status_sefaz, tipo_operacao, data_emissao, id_destino
            ) VALUES (1, 7, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                f"{note_id:044d}",
                status,
                operation,
                (date.today() - timedelta(days=10)).isoformat(),
                scope,
            ),
        )
        conn.execute(
            """
            INSERT INTO fiscal_documento_itens (
                empresa_id, user_id, analyzed_note_id, documento_id, numero_item,
                chave_acesso, codigo_produto, ncm, cfop, cst_icms, cst_ibscbs,
                c_class_trib, valor_unitario, quantidade, valor_item,
                status_sefaz, data_emissao
            ) VALUES (1, 7, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                int(document.lastrowid),
                f"{note_id:044d}",
                code,
                ncm,
                cfop,
                cst_icms,
                cst_ibscbs,
                c_class_trib,
                unit_price,
                quantity,
                unit_price * quantity,
                status,
                (date.today() - timedelta(days=10)).isoformat(),
            ),
        )


def _audit_xml(
    code: str,
    *,
    ncm: str = "12345678",
    cfop: str = "5102",
    cst_icms: str = "200",
    cst_ibscbs: str = "200",
    c_class_trib: str = "000001",
    unit_price: str = "1000.00",
) -> bytes:
    return f"""<NFe xmlns="http://www.portalfiscal.inf.br/nfe">
      <infNFe>
        <ide><dhEmi>{date.today().isoformat()}T10:00:00-03:00</dhEmi><tpNF>1</tpNF><idDest>1</idDest></ide>
        <det nItem="1"><prod><cProd>{code}</cProd><xProd>Produto Exemplo</xProd>
          <NCM>{ncm}</NCM><CFOP>{cfop}</CFOP><qCom>1.0000</qCom>
          <vUnCom>{unit_price}</vUnCom><vProd>{unit_price}</vProd></prod>
          <imposto>
            <ICMS><ICMS00><CST>{cst_icms}</CST></ICMS00></ICMS>
            <IBSCBS><CST>{cst_ibscbs}</CST><cClassTrib>{c_class_trib}</cClassTrib></IBSCBS>
          </imposto>
        </det>
      </infNFe>
    </NFe>""".encode()


def test_audit_shows_tax_and_critical_price_deviations_against_product_history(
    monkeypatch,
    tmp_path,
):
    _setup_company_history_db(monkeypatch, tmp_path)
    for _ in range(10):
        _insert_historical_item(code="SKU-1")

    response = audit_invoice_xml(_audit_xml("SKU-1"), empresa_id=1)
    anomalies = response["llm_context"]["anomalias_historicas"]
    table = next(
        block for block in response["ui_blocks"]
        if block.get("title") == "Anomalias Detectadas vs. Histórico (Últimos 90 Dias)"
    )

    assert response["ui_blocks"][0]["severity"] == "critical"
    assert "potencial de rejeição" not in response["ui_blocks"][0]["description"]
    assert {row["campo"] for row in anomalies} == {"CST ICMS", "CST IBS/CBS", "vUnCom"}
    assert {row["encontrado"] for row in anomalies if row["campo"].startswith("CST")} == {"200"}
    assert all(
        row["padrao_historico"].startswith("CST 000 (100% em 10 notas)")
        for row in anomalies
        if row["campo"].startswith("CST")
    )
    price = next(row for row in table["rows"] if row["campo"] == "vUnCom")
    assert price["severidade"] == {"label": "Preço Atípico Crítico", "variant": "danger"}
    assert "R$ 100,00" in price["padrao_historico"]
    assert "(+900%" in price["padrao_historico"]
    assert table["columns"][-1] == {
        "key": "severidade",
        "label": "Severidade",
        "format": "badge",
    }
    assert "mudança de tabela de preços" in response["llm_context"]["resumo_historico"]


def test_new_product_with_fewer_than_three_notes_has_no_historical_false_positives(
    monkeypatch,
    tmp_path,
):
    _setup_company_history_db(monkeypatch, tmp_path)
    for _ in range(2):
        _insert_historical_item(
            code="SKU-NOVO",
            ncm="87654321",
            cst_icms="000",
            cst_ibscbs="000",
            unit_price=100,
        )

    response = audit_invoice_xml(
        _audit_xml("SKU-NOVO", ncm="87654321"),
        empresa_id=1,
    )

    assert response["llm_context"]["anomalias_historicas"] == []
    assert not any(
        block.get("title") == "Anomalias Detectadas vs. Histórico (Últimos 90 Dias)"
        for block in response["ui_blocks"]
    )


def test_tax_classification_and_cfop_modes_are_detected_within_the_same_scope(
    monkeypatch,
    tmp_path,
):
    _setup_company_history_db(monkeypatch, tmp_path)
    for _ in range(10):
        _insert_historical_item(code="SKU-MODE")

    response = audit_invoice_xml(
        _audit_xml(
            "SKU-MODE",
            cfop="6108",
            cst_icms="000",
            cst_ibscbs="000",
            c_class_trib="999999",
            unit_price="100.00",
        ),
        empresa_id=1,
    )

    anomalies = response["llm_context"]["anomalias_historicas"]
    assert {row["campo"] for row in anomalies} == {"cClassTrib", "CFOP"}
    assert {row["severidade"]["label"] for row in anomalies} == {
        "Desvio Tributário",
        "CFOP Incomum",
    }


def test_ncm_fallback_applies_only_to_classification_when_product_is_new(
    monkeypatch,
    tmp_path,
):
    _setup_company_history_db(monkeypatch, tmp_path)
    for _ in range(3):
        _insert_historical_item(
            code="SKU-REFERENCIA",
            ncm="87654321",
            cst_icms="000",
            cst_ibscbs="000",
            c_class_trib="000001",
            cfop="5102",
            unit_price=100,
        )

    response = audit_invoice_xml(
        _audit_xml(
            "SKU-NOVO",
            ncm="87654321",
            cfop="6108",
            unit_price="1000.00",
        ),
        empresa_id=1,
    )

    anomalies = response["llm_context"]["anomalias_historicas"]
    assert {row["campo"] for row in anomalies} == {"CST ICMS", "CST IBS/CBS"}


def test_cancelled_documents_do_not_influence_modes_or_price_baseline(
    monkeypatch,
    tmp_path,
):
    _setup_company_history_db(monkeypatch, tmp_path)
    for _ in range(3):
        _insert_historical_item(
            code="SKU-CANCEL",
            cst_icms="000",
            cst_ibscbs="000",
            cfop="5102",
            unit_price=100,
        )
    for _ in range(7):
        _insert_historical_item(
            code="SKU-CANCEL",
            status="CANCELADA",
            cst_icms="999",
            cst_ibscbs="999",
            c_class_trib="999999",
            cfop="6108",
            unit_price=1000,
        )

    baseline = obter_baseline_historico_90d(
        empresa_id=1,
        codigo_produto="SKU-CANCEL",
        ncm="12345678",
        tipo_operacao="SAIDA",
    )

    assert baseline["product_note_count"] == 3
    assert baseline["classification"]["cst_icms"]["value"] == "000"
    assert baseline["classification"]["cst_icms"]["predominance"] == 100
    assert baseline["unit_price"]["weighted_average"] == 100
    assert baseline["unit_price"]["minimum"] == 100
    assert baseline["unit_price"]["maximum"] == 100
