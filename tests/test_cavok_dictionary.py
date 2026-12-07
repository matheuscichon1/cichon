from fastapi.testclient import TestClient

from app.agent.orchestrator import SYSTEM_PROMPT, _plan_deterministic_tools
from app.agent.tools import ToolContext, execute_tool
from app.data.cavok_dictionary import load_cavok_dictionary, search_cavok_fields
from app.dependencies import require_current_user
from app.main import app
from app.validators.cavok import validate_cavok_values
from scripts.build_cavok_data_dictionary import parse_dictionary


def test_dictionary_seed_covers_all_routes_fields_and_exact_labels():
    catalog = load_cavok_dictionary()
    assert catalog == parse_dictionary()
    assert catalog["module_count"] == 4
    assert catalog["route_count"] == 13
    assert catalog["field_count"] == 1280

    nfe = search_cavok_fields(route="/cvk/contabil/nfe", field_name="icms_valor_total")
    assert nfe["total_matches"] == 1
    assert nfe["matches"][0]["label"] == "ICMS/Total"
    assert nfe["matches"][0]["fiscal_references"] == ["icms_reference"]

    iss = search_cavok_fields(route="/cvk/stock/servico/", field_name="iss_aliquota")
    assert iss["matches"][0]["label"] == "Alíquota ISS(%)"
    assert "iss_municipal_reference" in iss["matches"][0]["fiscal_references"]


def test_cavok_validator_checks_known_formats_and_preserves_decimal_precision():
    valid = validate_cavok_values(
        "/cvk/clientes/cliente/",
        {"cnpj": "11.222.333/0001-81", "uf": "SP"},
    )
    assert valid["valid"] is True
    assert "icms_reference" in valid["fiscal_references"]

    invalid = validate_cavok_values(
        "/cvk/clientes/cliente/",
        {"cnpj": "00000000000000", "uf": "XX", "campo_inexistente": "x"},
    )
    assert invalid["valid"] is False
    assert {error["code"] for error in invalid["errors"]} == {
        "CPF_OR_CNPJ",
        "UF_CODE",
        "UNKNOWN_FIELD",
    }

    rate = validate_cavok_values(
        "/cvk/stock/servico/",
        {"iss_aliquota": 2.5},
    )
    assert rate["valid"] is False
    assert rate["errors"][0]["code"] == "PERCENTAGE_DECIMAL"

    ambiguous = validate_cavok_values(
        "/cvk/contabil/tabela2/",
        {"st": "99"},
    )
    assert ambiguous["errors"][0]["code"] == "AMBIGUOUS_FIELD_CONTEXT"


def test_cavok_api_is_authenticated_and_returns_dictionary_validation():
    client = TestClient(app)
    assert client.get("/api/cavok/dictionary?field=iss_aliquota").status_code == 401

    app.dependency_overrides[require_current_user] = lambda: 1
    try:
        result = client.get(
            "/api/cavok/dictionary",
            params={"route": "/cvk/stock/servico/", "field": "iss_aliquota"},
        )
        assert result.status_code == 200
        assert result.json()["matches"][0]["label"] == "Alíquota ISS(%)"

        validation = client.post(
            "/api/cavok/dictionary/validate",
            json={
                "route": "/cvk/stock/servico/",
                "values": {"iss_aliquota": "5.00"},
            },
        )
        assert validation.status_code == 200
        assert validation.json()["valid"] is True
    finally:
        app.dependency_overrides.clear()


def test_chat_routes_cavok_dictionary_questions_to_local_metadata():
    plan, _ = _plan_deterministic_tools(
        "Qual é o rótulo CAVOK do campo iss_aliquota?", [], [], user_id=1
    )
    assert plan == [
        ("lookup_cavok_dictionary", {"limit": 30, "field_name": "iss_aliquota"})
    ]
    answer = execute_tool(
        "lookup_cavok_dictionary",
        {"field_name": "iss_aliquota"},
        ToolContext(user_id=1, attachment_ids=[], access_profile="ADMIN"),
    )
    assert answer.ok is True
    assert "Alíquota ISS(%)" in answer.summary
    assert "pendente_legislacao_local" in answer.summary
    assert "não infira" in SYSTEM_PROMPT.lower()
