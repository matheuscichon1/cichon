"""Testes do Orquestrador Chat-First, Tools Determinísticas, Streaming e Certificado A1."""

import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.samples import NFE_WITH_ERRORS_XML, VALID_NFE_XML
from app.validators.common import calculate_nfe_key_dv
from app.agent.tools import TOOL_HANDLERS, ToolContext, ToolOutcome, execute_tool
from app.agent.orchestrator import SYSTEM_PROMPT, _build_user_system_prompt, _plan_deterministic_tools


def _make_auth_client() -> TestClient:
    client = TestClient(app)
    email = f"chat-{uuid.uuid4().hex}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Operador Fiscal",
            "email": email,
            "whatsapp": "11988887777",
            "password": "SenhaSegura123!",
        },
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "SenhaSegura123!"},
    )
    assert login.status_code == 200
    return client


def test_deterministic_fiscal_answers_include_source_vigency_and_local_gaps(monkeypatch):
    client = _make_auth_client()
    monkeypatch.setattr("app.agent.orchestrator._run_gemini_loop", lambda *_args, **_kwargs: None)

    icms_plan, _ = _plan_deterministic_tools(
        "Qual ICMS interestadual de SP para BA?", [], [], user_id=1
    )
    assert icms_plan == [
        ("lookup_fiscal_reference", {"dataset": "icms", "origin_uf": "SP", "destination_uf": "BA"}),
        ("consultar_legislacao_ativa", {"consulta": "Qual ICMS interestadual de SP para BA?"}),
    ]
    icms = client.post("/api/chat", json={"message": "Qual ICMS interestadual de SP para BA?"})
    assert icms.status_code == 200
    assert icms.json()["tool_events"][0]["tool"] == "lookup_fiscal_reference"
    assert "7.00%" in icms.json()["reply"]
    assert "Resolução do Senado Federal nº 22/1989" in icms.json()["reply"]
    assert "1989-05-01" in icms.json()["reply"]

    mva = client.post(
        "/api/chat",
        json={"message": "Qual a MVA ST do NCM 22030000 de SP para RJ?"},
    )
    assert mva.status_code == 200
    assert "pendente_legislacao_local" in mva.json()["reply"]
    assert "Não estime MVA" in mva.json()["reply"]

    iss = client.post(
        "/api/chat",
        json={"message": "Qual o ISS do serviço 01.01 no município IBGE 3550308?"},
    )
    assert iss.status_code == 200
    assert "pendente_legislacao_local" in iss.json()["reply"]
    assert "2% a 5%" in iss.json()["reply"]
    assert "não foi assumida alíquota nem retenção" in iss.json()["reply"].lower()
    assert "vigência" in SYSTEM_PROMPT.lower()
    assert "não invente" in SYSTEM_PROMPT.lower()


def test_chat_endpoints_require_auth() -> None:
    anon = TestClient(app)
    assert anon.get("/api/chat/sessions").status_code == 401
    assert anon.post("/api/chat", json={"message": "oi"}).status_code == 401
    assert anon.get("/api/settings/overview").status_code == 401


def test_chat_xml_upload_review_and_history_persistence() -> None:
    client = _make_auth_client()

    up = client.post(
        "/api/chat/attachments",
        files=[
            ("files", ("nfe_ok.xml", VALID_NFE_XML.encode("utf-8"), "application/xml")),
            ("files", ("nfe_err.xml", NFE_WITH_ERRORS_XML.encode("utf-8"), "application/xml")),
        ],
    )
    assert up.status_code == 200
    att_ids = [item["id"] for item in up.json()["items"]]
    assert len(att_ids) == 2

    chat_res = client.post(
        "/api/chat",
        json={"message": "Audite estes XMLs", "attachment_ids": att_ids},
    )
    assert chat_res.status_code == 200
    data = chat_res.json()
    assert data["tool_events"][0]["tool"] == "auditar_xml_fiscal"
    assert any(b["type"] == "alert_banner" for b in data["rich_blocks"])
    table = next(b for b in data["rich_blocks"] if b["type"] == "table")
    assert {"columns", "rows"} <= table.keys()
    assert {"item", "tag", "encontrado", "esperado", "severidade"} <= table["rows"][0].keys()
    assert any(b["type"] == "table" for b in data["rich_blocks"])
    assert len(data["followups"]) >= 1

    session_id = data["session_id"]

    # Verifica que as notas persistiram e podem ser consultadas via linguagem natural
    list_res = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Listar notas emitidas nos últimos 7 dias"},
    )
    assert list_res.status_code == 200
    assert list_res.json()["tool_events"][0]["tool"] == "list_invoices"
    assert "2 nota" in list_res.json()["reply"]

    # Verifica resumo de impostos do mês
    tax_res = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Resumo de impostos do mês"},
    )
    assert tax_res.status_code == 200
    assert tax_res.json()["tool_events"][0]["tool"] == "get_tax_summary"

    # Verifica histórico completo persistido na sessão
    detail = client.get(f"/api/chat/sessions/{session_id}")
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 6  # 3 user + 3 assistant


def test_fiscal_alerts_endpoint_returns_active_alert_contract() -> None:
    client = _make_auth_client()
    response = client.get("/api/fiscal/alerts")
    assert response.status_code == 200
    payload = response.json()
    assert "items" in payload
    assert isinstance(payload["items"], list)


def test_company_tax_profile_is_persisted_and_injected_in_prompt() -> None:
    client = _make_auth_client()
    response = client.post(
        "/api/enterprise/companies",
        json={
            "cnpj": "11222333000181",
            "razao_social": "Empresa Perfil Teste",
            "uf": "SP",
            "regime_tributario": "Lucro Presumido",
            "atividade_principal": "Comércio de peças",
            "regras_especificas": "Aplicar benefício fiscal estadual no CFOP 6108",
        },
    )
    assert response.status_code == 200

    overview = client.get("/api/settings/overview")
    assert overview.status_code == 200
    company = overview.json()["companies"][0]
    assert company["atividade_principal"] == "Comércio de peças"
    assert "benefício fiscal" in company["regras_especificas"]

    me = client.get("/api/auth/me")
    user_id = me.json()["id"]
    prompt = _build_user_system_prompt(user_id)
    assert "Lucro Presumido" in prompt
    assert "benefício fiscal estadual" in prompt


def test_chat_access_key_and_cnpj_digit_validation(monkeypatch) -> None:
    client = _make_auth_client()

    # Garante que nenhuma chamada externa é feita quando os dígitos são inválidos
    called = {"brasilapi": False}

    def fake_lookup(_cnpj: str):
        called["brasilapi"] = True
        return None

    monkeypatch.setattr("app.agent.tools.lookup_cnpj_brasilapi", fake_lookup)

    bad_cnpj = client.post("/api/chat", json={"message": "Consultar CNPJ 12.345.678/0001-99"})
    assert bad_cnpj.status_code == 200
    assert bad_cnpj.json()["tool_events"][0]["ok"] is False
    assert called["brasilapi"] is False

    # Chave de acesso válida (44 dígitos com DV módulo 11 calculado)
    key_43 = "3525031122233300018155001000000123123456789"
    valid_key = key_43 + calculate_nfe_key_dv(key_43)
    good_key_res = client.post("/api/chat", json={"message": f"Consultar chave {valid_key}"})
    assert good_key_res.status_code == 200
    assert good_key_res.json()["tool_events"][0]["tool"] == "check_nfe_access_key"
    assert good_key_res.json()["tool_events"][0]["ok"] is True

    # Chave com último dígito adulterado deve falhar localmente
    wrong_dv = str((int(valid_key[-1]) + 1) % 10)
    bad_key_res = client.post("/api/chat", json={"message": f"Consultar chave {key_43}{wrong_dv}"})
    assert bad_key_res.status_code == 200
    assert bad_key_res.json()["tool_events"][0]["ok"] is False


def test_chat_sse_stream_and_user_isolation() -> None:
    user_a = _make_auth_client()
    user_b = _make_auth_client()

    with user_a.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "Consultar CFOP 5102"},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
        assert "event: session" in body
        assert "event: status" in body
        assert "event: tool_result" in body
        assert "event: delta" in body
        assert "event: done" in body

    sessions_a = user_a.get("/api/chat/sessions").json()["items"]
    assert len(sessions_a) == 1
    sid = sessions_a[0]["id"]

    # Usuário B não pode acessar nem excluir sessão do Usuário A
    assert user_b.get(f"/api/chat/sessions/{sid}").status_code == 404
    assert user_b.delete(f"/api/chat/sessions/{sid}").status_code == 404


def test_a1_certificate_server_isolation() -> None:
    client = _make_auth_client()
    fake_pfx = b"MIIFakeCertificateBytesForUnitTest"
    secret_pass = "SuperSenhaA1Secreta!"

    up = client.post(
        "/api/settings/certificate",
        files={"file": ("empresa.pfx", fake_pfx, "application/x-pkcs12")},
        data={"password": secret_pass, "company_cnpj": "11.222.333/0001-81"},
    )
    assert up.status_code == 200
    assert up.json()["configured"] is True
    assert up.json()["company_cnpj"] == "11222333000181"
    assert secret_pass not in up.text

    ov = client.get("/api/settings/overview")
    assert ov.status_code == 200
    assert ov.json()["certificate_a1"]["configured"] is True
    assert secret_pass not in ov.text

    chat_cert = client.post("/api/chat", json={"message": "Qual o status do meu Certificado A1?"})
    assert chat_cert.status_code == 200
    assert secret_pass not in chat_cert.text

    rem = client.delete("/api/settings/certificate")
    assert rem.status_code == 200
    assert client.get("/api/settings/overview").json()["certificate_a1"]["configured"] is False


def test_chat_conversation_and_web_search(monkeypatch) -> None:
    client = _make_auth_client()

    # 1. Saudação conversacional
    hello = client.post("/api/chat", json={"message": "Olá, tudo bem?"})
    assert hello.status_code == 200
    sid = hello.json()["session_id"]
    assert "Assistente Fiscal" in hello.json()["reply"]

    # 2. Pergunta sobre UF e continuação multi-turno
    sp = client.post("/api/chat", json={"session_id": sid, "message": "Qual a regra de ICMS em SP?"})
    assert sp.status_code == 200
    assert "SP" in sp.json()["reply"]
    assert sp.json()["tool_events"][0]["tool"] == "get_legislation_and_technical_notes"

    internal_rate = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Qual a alíquota interna de ICMS em SP?"},
    )
    assert internal_rate.status_code == 200
    assert "pendente_legislacao_local" in internal_rate.json()["reply"]
    assert "Legislação estadual vigente" in internal_rate.json()["reply"]

    rj = client.post("/api/chat", json={"session_id": sid, "message": "e no RJ?"})
    assert rj.status_code == 200
    assert "RJ" in rj.json()["reply"]

    # 3. Busca na web (mockada para teste determinístico offline)
    def fake_web_search(query: str, *, fiscal_context: bool = True, limit: int = 5):
        return [
            {
                "title": "Portal Oficial da Reforma Tributária",
                "url": "https://www.gov.br/fazenda/reforma-tributaria",
                "domain": "www.gov.br",
                "snippet": "Diretrizes da LC 214/2025 sobre IBS, CBS e Split Payment.",
                "official": "Oficial",
            }
        ]

    monkeypatch.setattr("app.agent.tools.search_web_sources", fake_web_search)

    web_res = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Pesquise na web sobre split payment na Reforma Tributária"},
    )
    assert web_res.status_code == 200
    payload = web_res.json()
    assert payload["tool_events"][0]["tool"] == "search_web_fiscal"
    assert "https://www.gov.br/fazenda/reforma-tributaria" in payload["reply"]
    assert any(b["type"] == "table" for b in payload["rich_blocks"])

    # 4. Leitura segura de URL bloqueia endereços internos (SSRF)
    ssrf_res = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Leia http://127.0.0.1:8000/health"},
    )
    assert ssrf_res.status_code == 200
    assert ssrf_res.json()["tool_events"][0]["tool"] == "read_web_page"
    assert ssrf_res.json()["tool_events"][0]["ok"] is False

    # 5. Taxas econômicas (Selic/CDI/IPCA)
    monkeypatch.setattr(
        "app.agent.tools.fetch_brasilapi_rates",
        lambda: [{"nome": "Selic", "valor": 10.5}, {"nome": "CDI", "valor": 10.4}],
    )
    rates_res = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Qual a taxa Selic atual?"},
    )
    assert rates_res.status_code == 200
    assert rates_res.json()["tool_events"][0]["tool"] == "get_economic_rates"
    assert "Selic" in rates_res.json()["reply"]


def test_multiformat_attachments_and_agent_learning() -> None:
    client = _make_auth_client()

    md_content = (
        "# Política Fiscal Interna KMM\n"
        "Para operações de remessa em comodato em SC, utilizar CFOP 5908 e CST 41.\n"
    ).encode("utf-8")
    csv_content = b"ncm,aliquota_interna,observacao\n85171300,18%,Smartphone beneficio padrao\n"
    png_stub = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"

    up = client.post(
        "/api/chat/attachments",
        files=[
            ("files", ("politica_interna.md", md_content, "text/markdown")),
            ("files", ("tabela_interna.csv", csv_content, "text/csv")),
            ("files", ("print_erro.png", png_stub, "image/png")),
        ],
    )
    assert up.status_code == 200
    att_ids = [item["id"] for item in up.json()["items"]]
    assert len(att_ids) == 3

    learn_res = client.post(
        "/api/chat",
        json={
            "message": "Aprenda essas regras internas e este print do erro",
            "attachment_ids": att_ids,
        },
    )
    assert learn_res.status_code == 200
    data = learn_res.json()
    assert data["tool_events"][0]["tool"] == "learn_from_attachments"
    assert "3 anexo(s)" in data["reply"]

    # Em outra sessão do mesmo usuário, o agente lembra do conteúdo ensinado
    recall = client.post(
        "/api/chat",
        json={"message": "Qual CFOP usar na remessa em comodato segundo a política interna?"},
    )
    assert recall.status_code == 200
    assert recall.json()["tool_events"][0]["tool"] == "search_learned_knowledge"
    assert "5908" in recall.json()["reply"]


def test_tool_chaining_blocks_external_content_and_private_data(monkeypatch):
    def fake_outcome(_args, _ctx):
        return ToolOutcome(
            ok=True,
            summary="ok",
            data={},
            rich_blocks=[],
            followups=[],
        )

    monkeypatch.setitem(TOOL_HANDLERS, "search_web_fiscal", fake_outcome)
    monkeypatch.setitem(TOOL_HANDLERS, "list_invoices", fake_outcome)
    monkeypatch.setitem(TOOL_HANDLERS, "read_web_page", fake_outcome)

    ctx = ToolContext(
        user_id=1,
        attachment_ids=[],
        external_content_seen=False,
        access_profile="ADMIN",
    )
    external = execute_tool("search_web_fiscal", {"query": "teste"}, ctx)
    assert external.ok is True
    blocked_private = execute_tool("list_invoices", {}, ctx)
    assert blocked_private.ok is False
    assert blocked_private.data["error"] == "UNTRUSTED_TOOL_CHAIN"

    ctx = ToolContext(
        user_id=1,
        attachment_ids=[],
        private_data_seen=False,
        access_profile="ADMIN",
    )
    private = execute_tool("list_invoices", {}, ctx)
    assert private.ok is True
    blocked_external = execute_tool("read_web_page", {"url": "https://example.com"}, ctx)
    assert blocked_external.ok is False
    assert blocked_external.data["error"] == "UNTRUSTED_TOOL_CHAIN"

