"""Testes para Dashboard, Varredores SEFAZ/IBS-CBS, IA/FAQ, CFOP e NCM."""

from fastapi.testclient import TestClient

from app.main import app


def _authenticated_client() -> TestClient:
    client = TestClient(app)
    client.post(
        "/api/auth/register",
        json={
            "name": "Tester Fiscal",
            "email": "fiscal.tester@example.com",
            "whatsapp": "11999999999",
            "password": "SenhaForte123!",
        },
    )
    resp = client.post(
        "/api/auth/login",
        json={"email": "fiscal.tester@example.com", "password": "SenhaForte123!"},
    )
    assert resp.status_code == 200
    return client


def test_dashboard_and_note_persistence() -> None:
    client = _authenticated_client()
    rev = client.post("/api/review/sample/nfe_valida")
    assert rev.status_code == 200

    dash = client.get("/api/dashboard/summary")
    assert dash.status_code == 200
    data = dash.json()
    assert data["notes_summary"]["total_notes"] >= 1
    assert len(data["recent_notes"]) >= 1
    assert len(data["sefaz_summary"]) >= 1


def test_technical_notes_and_scraper() -> None:
    client = _authenticated_client()
    notes = client.get("/api/technical-notes?category=REFORMA")
    assert notes.status_code == 200
    assert any("2025.001" in item["code"] for item in notes.json()["items"])


def test_ai_faq_and_question() -> None:
    client = _authenticated_client()
    faqs = client.get("/api/ai/faqs?q=610")
    assert faqs.status_code == 200
    assert len(faqs.json()["items"]) >= 1

    ask = client.post("/api/ai/ask", json={"question": "O que significa Rejeição 610?"})
    assert ask.status_code == 200
    assert "610" in ask.json()["answer"]


def test_cfop_and_ncm_consultation() -> None:
    client = _authenticated_client()
    cfop = client.get("/api/cfop?q=5102")
    assert cfop.status_code == 200
    assert cfop.json()["items"][0]["code"] == "5102"

    ncm = client.get("/api/ncm?q=85171300&live=false")
    assert ncm.status_code == 200
    assert ncm.json()["items"][0]["code"] == "85171300"

    icms = client.get("/api/fiscal-reference/icms?uf=SP")
    assert icms.status_code == 200
    icms_data = icms.json()
    assert icms_data["uf_rates"][0]["status"] == "pendente_legislacao_local"
    assert icms_data["uf_rates"][0]["internal_rate_pct"] is None
    assert {rule["rate_pct"] for rule in icms_data["federal_interstate_rules"]} == {
        "4.00",
        "7.00",
        "12.00",
    }
    matrix_7 = client.get("/api/fiscal-reference/icms?origin_uf=SP&destination_uf=BA")
    assert matrix_7.json()["interstate_rule"]["rate_pct"] == "7.00"
    matrix_12 = client.get("/api/fiscal-reference/icms?origin_uf=SP&destination_uf=PR")
    assert matrix_12.json()["interstate_rule"]["rate_pct"] == "12.00"
    matrix_4 = client.get(
        "/api/fiscal-reference/icms?origin_uf=SP&destination_uf=RJ&imported_qualifying_goods=true"
    )
    assert matrix_4.json()["interstate_rule"]["rate_pct"] == "4.00"
    assert matrix_4.json()["interstate_rule"]["warning"]
    difal = client.get(
        "/api/fiscal-reference/icms?origin_uf=SP&destination_uf=BA&difal_requested=true"
        "&final_consumer=true&recipient_is_icms_taxpayer=false"
    )
    assert difal.json()["difal"]["difal_applicable"] is True
    assert difal.json()["difal"]["status"] == "pendente_legislacao_local"

    mva = client.get("/api/fiscal-reference/mva?ncm=22030000&origin_uf=SP&destination_uf=RJ")
    assert mva.status_code == 200
    assert mva.json()["status"] == "pendente_legislacao_local"
    assert mva.json()["records"] == []

    iss = client.get("/api/fiscal-reference/iss?municipality_code=3550308&service_code=01.01")
    assert iss.status_code == 200
    iss_data = iss.json()
    assert iss_data["federal_fallback"]["minimum_rate_pct"] == "2.00"
    assert iss_data["federal_fallback"]["maximum_rate_pct"] == "5.00"
    assert iss_data["status"] == "pendente_legislacao_local"
    assert iss_data["services"][0]["municipal_rate_pct"] is None
    assert iss_data["service_catalog_coverage"].startswith("parcial")


def test_reforma_classifications_keep_normative_metadata() -> None:
    client = _authenticated_client()
    reform = client.get("/api/reforma?q=alimentos")
    assert reform.status_code == 200
    items = reform.json()["items"]
    assert items
    assert any(
        item["cClassTrib"] == "200034"
        and item["pRedIBS"] == "60"
        and item["pRedCBS"] == "60"
        and item["dIniVig"] == "2026-01-01"
        for item in items
    )


def test_uf_portals_and_enterprise_endpoints():
    from fastapi.testclient import TestClient
    from app.dependencies import require_current_user
    from app.main import app

    app.dependency_overrides[require_current_user] = lambda: 1
    try:
        client = TestClient(app)
        uf_resp = client.get("/api/uf-portals")
        assert uf_resp.status_code == 200
        assert len(uf_resp.json()["items"]) == 27

        key_resp = client.post("/api/enterprise/api-keys", json={"name": "ERP Teste"})
        assert key_resp.status_code == 200
        assert key_resp.json()["api_key"].startswith("cichon_")

        comp_resp = client.post(
            "/api/enterprise/companies",
            json={"cnpj": "11.222.333/0001-81", "razao_social": "Empresa Teste LTDA", "uf": "SP"},
        )
        assert comp_resp.status_code == 200
        assert comp_resp.json()["cnpj"] == "11222333000181"
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    r = client.get("/health/details")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["ncm_count"] >= 10000
    assert data["uf_portals_count"] == 27
