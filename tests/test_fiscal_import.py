import json

import pytest

from scripts.import_fiscal_tables import ImportValidationError, import_records


@pytest.mark.parametrize(("rate", "expected"), [("2", "2.00"), ("5.00", "5.00")])
def test_iss_import_accepts_only_statutory_boundaries_and_is_idempotent(tmp_path, rate, expected):
    source = tmp_path / "iss.csv"
    output = tmp_path / "iss.json"
    source.write_text(
        "municipality_code,service_code,rate_pct,withholding,effective_from,effective_to,source\n"
        f'3550308,01.01,{rate},condicional,2026-01-01,,"Lei Municipal 1/2026, art. 10"\n',
        encoding="utf-8",
    )

    first = import_records("iss", source, output)
    second = import_records("iss", source, output)
    record = json.loads(output.read_text(encoding="utf-8"))["records"][0]

    assert first == {"read": 1, "inserted": 1, "updated": 0, "unchanged": 0}
    assert second == {"read": 1, "inserted": 0, "updated": 0, "unchanged": 1}
    assert record["rate_pct"] == expected
    assert record["status"] == "importado_pendente_conferencia"


def test_import_rejects_bad_iss_rate_without_writing(tmp_path):
    source = tmp_path / "iss.json"
    output = tmp_path / "seed.json"
    source.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "municipality_code": "3550308",
                        "service_code": "01.01",
                        "rate_pct": "5.01",
                        "withholding": "sim",
                        "effective_from": "2026-01-01",
                        "source": "Lei Municipal 1/2026",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ImportValidationError, match="between 2 and 5"):
        import_records("iss", source, output)
    assert not output.exists()


@pytest.mark.parametrize("rate", ["1.99", "5.01"])
def test_iss_import_rejects_rates_outside_federal_range(tmp_path, rate):
    source = tmp_path / "iss.csv"
    source.write_text(
        "municipality_code,service_code,rate_pct,withholding,effective_from,effective_to,source\n"
        f'3550308,01.01,{rate},sim,2026-01-01,,"Lei Municipal 1/2026"\n',
        encoding="utf-8",
    )
    with pytest.raises(ImportValidationError, match="between 2 and 5"):
        import_records("iss", source, tmp_path / "seed.json")


def test_import_rejects_missing_legal_source_and_invalid_product_codes(tmp_path):
    source = tmp_path / "mva.json"
    output = tmp_path / "output.json"
    source.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "ncm": "2203",
                        "cest": "123",
                        "origin_uf": "SP",
                        "destination_uf": "RJ",
                        "mva_original_pct": "40",
                        "mva_adjusted_pct": "60",
                        "effective_from": "2026-01-01",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ImportValidationError, match="source must cite"):
        import_records("mva", source, output)
    assert not output.exists()

    invalid_product_source = tmp_path / "invalid_product.json"
    invalid_product_source.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "ncm": "2203",
                        "cest": "123",
                        "origin_uf": "SP",
                        "destination_uf": "RJ",
                        "mva_original_pct": "40",
                        "mva_adjusted_pct": "60",
                        "effective_from": "2026-01-01",
                        "source": "Convênio ICMS 1/2026",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ImportValidationError, match="ncm must contain exactly 8 digits"):
        import_records("mva", invalid_product_source, output)
    assert not output.exists()


def test_icms_import_replaces_pending_uf_placeholder_and_preserves_federal_rules(tmp_path):
    source = tmp_path / "icms.csv"
    output = tmp_path / "icms_reference.json"
    source.write_text(
        "uf,internal_rate_pct,fcp_rate_pct,effective_from,effective_to,source\n"
        'SP,18,2,2026-01-01,,"Lei Estadual 1/2026, art. 1"\n',
        encoding="utf-8",
    )
    output.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "federal_interstate_rules": [{"id": "senate-rule"}],
                "uf_rates": [
                    {
                        "uf": "SP",
                        "internal_rate_pct": None,
                        "fcp_rate_pct": None,
                        "effective_from": None,
                        "effective_to": None,
                        "source": None,
                        "status": "pendente_legislacao_local",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = import_records("icms-uf", source, output)
    seed = json.loads(output.read_text(encoding="utf-8"))

    assert result["inserted"] == 1
    assert len(seed["uf_rates"]) == 1
    assert seed["uf_rates"][0]["internal_rate_pct"] == "18.00"
    assert seed["federal_interstate_rules"] == [{"id": "senate-rule"}]
