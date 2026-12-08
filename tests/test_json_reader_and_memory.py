import json

from app.agent.json_reader import analyze_fiscal_json, extract_inline_json
from app.agent.orchestrator import _auto_populate_knowledge, _build_user_system_prompt, _plan_deterministic_tools
from app.agent.store import search_learned_documents
from app.agent.web_search import is_tax_consultation_url, search_web_sources


def test_inline_json_reader_parses_focus_nfse_payload() -> None:
    payload = {
        "cnpj_prestador": "13048875000296",
        "cnpj_tomador": "03003930000197",
        "razao_social_tomador": "CEARA TAXI AEREO LTDA",
        "codigo_nbs": "123011400",
        "codigo_tributacao_nacional_iss": "042101",
        "ibs_cbs_classificacao_tributaria": "200029",
        "ibs_cbs_situacao_tributaria": "200",
        "situacao_tributaria_pis_cofins": "01",
        "valor_servico": "1100.00",
    }
    raw_message = f"Segue payload para análise:\n{json.dumps(payload)}"
    extracted = extract_inline_json(raw_message)
    assert extracted == payload

    analysis = analyze_fiscal_json(extracted)
    assert analysis["model"] == "NFS-e/DPS"
    assert analysis["doc_url"] == "https://campos.focusnfe.com.br/nfse_nacional/EmissaoDPSXml.html"
    assert "CEARA TAXI AEREO LTDA" in analysis["summary"]
    assert len(analysis["rich_blocks"]) >= 2

    planned, _ = _plan_deterministic_tools(raw_message, [], [])
    assert planned == [("read_fiscal_json", {"json_text": raw_message})]


def test_auto_populate_knowledge_reproduces_across_conversations() -> None:
    user_id = 987654
    payload = {
        "cnpj_prestador": "13048875000296",
        "razao_social_tomador": "CEARA TAXI AEREO LTDA",
        "valor_servico": "1100.00",
        "codigo_tributacao_nacional_iss": "042101",
    }
    _auto_populate_knowledge(user_id, json.dumps(payload))

    docs = search_learned_documents(user_id, query="CEARA TAXI AEREO", limit=3)
    assert docs
    prompt = _build_user_system_prompt(user_id)
    assert "CEARA TAXI AEREO LTDA" in prompt


def test_focus_nfe_docs_are_allowed_and_returned_by_web_search(monkeypatch) -> None:
    assert is_tax_consultation_url("https://campos.focusnfe.com.br/nfe/NotaFiscalXML.html")
    assert is_tax_consultation_url("https://campos.focusnfe.com.br/nfse_nacional/EmissaoDPSXml.html")
    assert is_tax_consultation_url("https://campos.focusnfe.com.br/cte_cteos/ConhecimentoTransporteXML.html")

    monkeypatch.setattr("app.agent.web_search._search_tavily", lambda *_a, **_kw: [])
    monkeypatch.setattr("app.agent.web_search._search_serper", lambda *_a, **_kw: [])
    monkeypatch.setattr("app.agent.web_search._search_bing_rss", lambda *_a, **_kw: [])
    monkeypatch.setattr("app.agent.web_search._search_ddg_html", lambda *_a, **_kw: [])

    results = search_web_sources("campos focus nfe nfse dps xml", limit=5)
    urls = {r["url"] for r in results}
    assert "https://campos.focusnfe.com.br/nfse_nacional/EmissaoDPSXml.html" in urls
    assert "https://campos.focusnfe.com.br/nfe/NotaFiscalXML.html" in urls
