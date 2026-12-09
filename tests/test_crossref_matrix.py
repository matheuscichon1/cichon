from app.agent.crossref_matrix import build_crossref_matrix
from app.agent.tools import TOOL_DECLARATIONS, ToolContext, _tool_crossref_fiscal_matrix


def test_build_crossref_matrix_returns_four_axes(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.agent.crossref_matrix.search_web_sources",
        lambda *_a, **_kw: [{"title": "Portal DFe SVRS", "url": "https://dfe-portal.svrs.rs.gov.br/CFF"}],
    )
    matrix = build_crossref_matrix("IBS", include_web=True, limit=3)
    assert matrix["query"] == "IBS"
    assert "dicionario_dados" in matrix
    assert "regras_negocio" in matrix
    assert "regras_sefaz" in matrix
    assert len(matrix["moc_e_web"]) == 1
    assert matrix["totais"]["moc_e_web"] == 1


def test_crossref_fiscal_matrix_tool_registered_and_executes(monkeypatch) -> None:
    assert any(t["name"] == "crossref_fiscal_matrix" for t in TOOL_DECLARATIONS)
    monkeypatch.setattr(
        "app.agent.crossref_matrix.search_web_sources",
        lambda *_a, **_kw: [],
    )
    outcome = _tool_crossref_fiscal_matrix(
        {"query": "vBC", "include_web": False, "limit": 2},
        ToolContext(user_id=1, attachment_ids=[]),
    )
    assert outcome.ok is True
    assert "Cruzamento 4D" in outcome.summary
