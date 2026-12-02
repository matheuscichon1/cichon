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
