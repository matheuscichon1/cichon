from app.agent.orchestrator import SYSTEM_PROMPT
from app.agent.tools import TOOL_DECLARATIONS
from app.agent.web_search import is_tax_consultation_url, search_web_sources


def test_is_tax_consultation_url_filters_wikipedia_news_and_generic_sites() -> None:
    assert is_tax_consultation_url("https://www.gov.br/receitafederal/pt-br")
    assert is_tax_consultation_url("https://www.confaz.fazenda.gov.br/legislacao")
    assert is_tax_consultation_url("https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm")
    assert is_tax_consultation_url("https://www.contabeis.com.br/noticias/reforma-tributaria")
    assert is_tax_consultation_url("https://www.econeteditora.com.br/icms-st")

    assert not is_tax_consultation_url("https://pt.wikipedia.org/wiki/Imposto")
    assert not is_tax_consultation_url("https://news.google.com/rss/articles/123")
    assert not is_tax_consultation_url("https://valor.globo.com/brasil/noticia/icms")
    assert not is_tax_consultation_url("https://www.infomoney.com.br/economia/reforma")
    assert not is_tax_consultation_url("https://agenciabrasil.ebc.com.br/economia/imposto")
    assert not is_tax_consultation_url("https://www.jornalcontabil.com.br/artigo")
    assert not is_tax_consultation_url("https://example.com/blog-geral")


def test_search_web_sources_only_returns_tax_domains(monkeypatch) -> None:
    captured_queries: list[str] = []

    def fake_bing(query: str, limit: int = 5):
        captured_queries.append(query)
        return [
            {
                "title": "IBS e CBS na LC 214/2025",
                "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm",
                "domain": "www.planalto.gov.br",
                "snippet": "Texto oficial da Reforma Tributária sobre IBS e CBS.",
                "official": "Oficial",
                "provider": "Bing Tributário",
                "_bonus": 4,
            },
            {
                "title": "Wikipédia Imposto sobre Bens e Serviços",
                "url": "https://pt.wikipedia.org/wiki/IBS",
                "domain": "pt.wikipedia.org",
                "snippet": "Artigo de enciclopédia sobre IBS e CBS.",
                "official": "Consulta Tributária",
                "provider": "Bing Tributário",
                "_bonus": 2,
            },
            {
                "title": "Notícia sobre IBS e CBS",
                "url": "https://valor.globo.com/economia/ibs-cbs",
                "domain": "valor.globo.com",
                "snippet": "Matéria jornalística sobre IBS e CBS.",
                "official": "Consulta Tributária",
                "provider": "Bing Tributário",
                "_bonus": 2,
            },
        ]

    monkeypatch.setattr("app.agent.web_search._search_tavily", lambda *_a, **_kw: [])
    monkeypatch.setattr("app.agent.web_search._search_serper", lambda *_a, **_kw: [])
    monkeypatch.setattr("app.agent.web_search._search_bing_rss", fake_bing)
    monkeypatch.setattr("app.agent.web_search._search_ddg_html", lambda *_a, **_kw: [])

    results = search_web_sources("IBS CBS LC 214", limit=5)

    domains = [r["domain"] for r in results]
    assert "www.planalto.gov.br" in domains
    assert "dfe-portal.svrs.rs.gov.br" in domains
    assert "pt.wikipedia.org" not in domains
    assert "valor.globo.com" not in domains
    assert captured_queries and "site:gov.br" not in captured_queries[0]

    restricted_results = search_web_sources("IBS CBS LC 214", limit=5, broad=False)
    assert any(r["domain"] == "www.planalto.gov.br" for r in restricted_results)
    assert "site:gov.br" in captured_queries[-1]


def test_prompts_and_tools_exclude_wikipedia_and_news() -> None:
    assert "Wikipédia" not in SYSTEM_PROMPT
    assert "notícias" not in SYSTEM_PROMPT.lower()
    assert "Passo a passo de correção" in SYSTEM_PROMPT

    web_tool = next(t for t in TOOL_DECLARATIONS if t["name"] == "search_web_fiscal")
    desc = web_tool["description"]
    assert "Google News" not in desc
    assert "Wikipedia" not in desc
    assert "consulta tributária" in desc.lower()
