"""Testes dos endpoints FastAPI e entrega da interface Web."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.samples import NFE_WITH_ERRORS_XML, VALID_NFE_XML

client = TestClient(app)


@pytest.fixture()
def auth_client():
    """Cliente autenticado: cadastra e loga um usuário novo a cada teste."""
    email = f"user-{uuid.uuid4().hex}@example.com"
    authed = TestClient(app)
    register = authed.post(
        "/api/auth/register",
        json={"name": "Usuário Teste", "email": email, "whatsapp": "11999999999", "password": "senha1234"},
    )
    assert register.status_code == 201

    login = authed.post("/api/auth/login", json={"email": email, "password": "senha1234"})
    assert login.status_code == 200
    return authed


def test_health_and_login_redirect():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    index = client.get("/", follow_redirects=False)
    assert index.status_code == 307
    assert index.headers["location"] == "/login"

    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert '<div id="root"></div>' in login_page.text or "Entrar" in login_page.text


def test_index_requires_login(auth_client):
    index = auth_client.get("/", follow_redirects=False)
    assert index.status_code == 200
    assert "Revisor Automático de Notas Fiscais" in index.text


def test_review_batch_requires_login():
    response = client.post(
        "/api/review",
        files=[("files", ("valida.xml", VALID_NFE_XML.encode("utf-8"), "application/xml"))],
    )
    assert response.status_code == 401


def test_review_batch_endpoint(auth_client):
    response = auth_client.post(
        "/api/review",
        files=[
            ("files", ("valida.xml", VALID_NFE_XML.encode("utf-8"), "application/xml")),
            ("files", ("erros.xml", NFE_WITH_ERRORS_XML.encode("utf-8"), "application/xml")),
        ],
    )
    assert response.status_code == 200
    data = response.json()
    assert data["total_files"] == 2
    assert data["approved_count"] == 1
    assert data["rejected_count"] == 1
    assert data["total_issues"] > 0


def test_sample_endpoints(auth_client):
    resp = auth_client.post("/api/review/sample/todos")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_files"] == 3

    missing = auth_client.post("/api/review/sample/inexistente")
    assert missing.status_code == 404


def test_import_json_endpoint():
    sample_resp = client.post("/api/review/sample/nfe_valida")
    assert sample_resp.status_code == 200
    payload = sample_resp.text.encode("utf-8")

    imported = client.post(
        "/api/import/json",
        files=[("file", ("relatorio.json", payload, "application/json"))],
    )
    assert imported.status_code == 200
    data = imported.json()
    assert data["total_files"] == 1
    assert data["approved_count"] == 1

    invalid = client.post(
        "/api/import/json",
        files=[("file", ("invalido.json", b"{not-json", "application/json"))],
    )
    assert invalid.status_code == 400


def test_error_lookup_and_db_status():
    found = client.get("/api/errors/564")
    assert found.status_code == 200
    assert found.json()["code"] == "564"

    missing = client.get("/api/errors/CODIGO_INEXISTENTE_XYZ")
    assert missing.status_code == 404

    db_status = client.get("/api/db/status")
    assert db_status.status_code == 200
    assert db_status.json()["supabase_configured"] is False


def test_legislation_and_friendly_errors():
    all_ufs = client.get("/api/legislation")
    assert all_ufs.status_code == 200
    assert len(all_ufs.json()) == 27

    sp = client.get("/api/legislation/SP")
    assert sp.status_code == 200
    assert sp.json()["uf"] == "SP"

    invalid_uf = client.get("/api/legislation/XX")
    assert invalid_uf.status_code == 404
    body = invalid_uf.json()
    assert "friendly_title" in body
    assert "suggestion" in body


def test_nfse_nacional_detection_and_kmmsys_branding():
    index = client.get("/")
    assert index.status_code == 200
    assert "kmmsys" in index.text

    nfse_nacional_xml = (
        '<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse">'
        "<infNFSe><nNFSe>100</nNFSe></infNFSe>"
        "</NFSe>"
    )
    resp = client.post(
        "/api/review",
        files=[("files", ("nacional.xml", nfse_nacional_xml.encode("utf-8"), "application/xml"))],
    )
    assert resp.status_code == 200
    assert resp.json()["reports"][0]["document_type"] == "nfse_nacional"
