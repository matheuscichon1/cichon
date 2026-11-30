"""Testes dos endpoints FastAPI e entrega da interface Web."""

from fastapi.testclient import TestClient

from app.main import app
from app.samples import NFE_WITH_ERRORS_XML, VALID_NFE_XML

client = TestClient(app)


def test_health_and_index():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    index = client.get("/")
    assert index.status_code == 200
    assert "Revisor Automático de Notas Fiscais" in index.text


def test_review_batch_endpoint():
    response = client.post(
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


def test_sample_endpoints():
    resp = client.post("/api/review/sample/todos")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_files"] == 3

    missing = client.post("/api/review/sample/inexistente")
    assert missing.status_code == 404
