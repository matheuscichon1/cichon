from email.message import EmailMessage
import io
import json
import uuid
import zipfile

from fastapi.testclient import TestClient

from app.agent.tools import ToolContext, execute_tool
from app.auth import db as auth_db
from app.main import app
from app.samples import VALID_NFE_XML
from app.worker_imap_fiscal import process_imap_mailbox
from app.agent.store import _seal_bytes


def test_consulta_profile_cannot_execute_sefaz_manifestation():
    context = ToolContext(
        user_id=1,
        attachment_ids=[],
        access_profile="CONSULTA",
        tool_executions=[],
    )
    outcome = execute_tool(
        "manifestar_nfe",
        {"chave_acesso": "1" * 44, "codigo_evento": "210210"},
        context,
    )

    assert outcome.ok is False
    assert outcome.data["error"] == "PERMISSION_DENIED"
    assert outcome.rich_blocks[0]["type"] == "alert_banner"
    assert outcome.rich_blocks[0]["severity"] == "warning"
    assert "ADMIN" in outcome.rich_blocks[0]["description"]
    assert context.tool_executions[0]["status"] == "denied"

    client = TestClient(app)
    email = f"consulta-{uuid.uuid4().hex}@example.com"
    assert client.post(
        "/api/auth/register",
        json={
            "name": "Consulta",
            "email": email,
            "whatsapp": "11988887777",
            "password": "SenhaSegura123!",
        },
    ).status_code == 201
    assert client.post(
        "/api/auth/login",
        json={"email": email, "password": "SenhaSegura123!"},
    ).status_code == 200
    assert client.post(
        "/api/enterprise/companies",
        json={
            "cnpj": "11222333000181",
            "razao_social": "Empresa Consulta",
            "access_profile": "CONSULTA",
        },
    ).status_code == 200
    response = client.post(
        "/api/chat",
        json={
            "message": (
                "Confirmar manifestação 210210 da chave "
                "35200114200166000187550010000000011234567890"
            )
        },
    )
    assert response.status_code == 200
    assert response.json()["tool_events"][0]["ok"] is False
    warning = next(
        block for block in response.json()["rich_blocks"]
        if block["type"] == "alert_banner"
    )
    assert warning["severity"] == "warning"
    assert "ADMIN" in warning["description"]


def test_imap_ingests_xml_and_zip_attachment_only_once(monkeypatch, tmp_path):
    monkeypatch.setattr(auth_db, "DB_PATH", tmp_path / "imap.db")
    from app.routers.enterprise import _ensure_tables

    _ensure_tables()
    with auth_db.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO companies (user_id, cnpj, razao_social, uf, regime_tributario, created_at)
            VALUES (71, '11222333000181', 'Empresa IMAP', 'SP', 'Lucro Real', 0)
            """
        )

    xml_bytes = VALID_NFE_XML.encode("utf-8")
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("notas/nfe.xml", xml_bytes)
    message = EmailMessage()
    message.set_content("Documentos fiscais.")
    message.add_attachment(xml_bytes, maintype="application", subtype="xml", filename="nfe.xml")
    message.add_attachment(
        archive_bytes.getvalue(),
        maintype="application",
        subtype="zip",
        filename="notas.zip",
    )

    class MockIMAP:
        def __init__(self):
            self.marked_read = []

        def login(self, _username, _password):
            return "OK", []

        def select(self, _folder, readonly=False):
            return "OK", [b"1"]

        def search(self, _charset, _query):
            return "OK", [b"42"]

        def fetch(self, _message_id, _query):
            return "OK", [(b"message", message.as_bytes())]

        def store(self, message_id, _operation, _flags):
            self.marked_read.append(message_id)
            return "OK", []

        def logout(self):
            return "BYE", []

    fake_imap = MockIMAP()
    result = process_imap_mailbox(
        {
            "host": "imap.example.test",
            "port": 993,
            "username": "fiscal@example.test",
            "password_encrypted": _seal_bytes(b"secret"),
            "monitored_folder": "INBOX",
            "company_id": 1,
            "user_id": 71,
        },
        imap_factory=lambda *_args, **_kwargs: fake_imap,
    )

    assert result == {"emails": 1, "anexos": 2, "falhas": 0}
    assert fake_imap.marked_read == [b"42"]
    with auth_db.get_conn() as conn:
        assert conn.execute(
            "SELECT count(*) FROM analyzed_notes WHERE user_id = 71"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT count(*) FROM ingested_xml_documents WHERE company_id = 1"
        ).fetchone()[0] == 1


def test_chat_endpoint_persists_complete_ai_audit_record(monkeypatch):
    monkeypatch.setattr("app.agent.orchestrator._run_gemini_loop", lambda *_args, **_kwargs: None)
    client = TestClient(app)
    email = f"audit-{uuid.uuid4().hex}@example.com"
    register = client.post(
        "/api/auth/register",
        json={
            "name": "Auditoria",
            "email": email,
            "whatsapp": "11988887777",
            "password": "SenhaSegura123!",
        },
    )
    assert register.status_code == 201
    assert client.post(
        "/api/auth/login",
        json={"email": email, "password": "SenhaSegura123!"},
    ).status_code == 200

    response = client.post(
        "/api/chat",
        json={"message": "Listar notas emitidas nos últimos 7 dias"},
    )
    assert response.status_code == 200
    current_user = client.get("/api/auth/me").json()
    with auth_db.get_conn() as conn:
        row = conn.execute(
            """
            SELECT empresa_id, usuario_id, conversa_id, prompt_usuario,
                   tools_executadas, latencia_ms, created_at
            FROM ai_audit_logs WHERE usuario_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (current_user["id"],),
        ).fetchone()

    assert row is not None
    assert row["usuario_id"] == current_user["id"]
    assert row["conversa_id"] == response.json()["session_id"]
    assert row["prompt_usuario"] == "Listar notas emitidas nos últimos 7 dias"
    assert row["latencia_ms"] >= 0
    tools = json.loads(row["tools_executadas"])
    assert tools[0]["nome"] == "list_invoices"
    assert tools[0]["parametros"]["days"] == 7
    assert tools[0]["status"] == "success"
