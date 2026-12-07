#!/usr/bin/env python3
"""Build the machine-readable CAVOK field catalog from the repository dictionary."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "dicionarios" / "dicionario_dados_cavok.txt"
OUTPUT = ROOT / "app" / "data" / "cavok_data_dictionary.json"
FIELD_RE = re.compile(r"^([^=]+?)\s*=\s*(.*)$")


def _validation_profile(name: str, label: str, table: str) -> str | None:
    lowered_name = name.lower()
    lowered_label = label.lower()
    lowered_table = table.lower()
    if lowered_name == "st":
        if "pis" in lowered_table or "cofins" in lowered_table:
            return "pis_cofins_cst"
        if "ipi" in lowered_table:
            return "ipi_cst"
        if "icms" in lowered_table:
            return "icms_cst_or_csosn"
    if lowered_name == "classificacao_tributaria" and "ibs cbs" in lowered_table:
        return "cclasstrib_6_digits"
    if lowered_name in {"ncm", "ncm_m2m"}:
        return "ncm_8_digits"
    if "cest" in lowered_name:
        return "cest_7_digits"
    if "cfop" in lowered_name:
        return "cfop_4_digits"
    if lowered_name == "chave" or lowered_name.startswith("chave_cte"):
        return "nfe_access_key_44"
    if lowered_name == "cnpj" and "cnpj/cpf" in lowered_label:
        return "cpf_or_cnpj"
    if "cnpj" in lowered_name:
        return "cnpj_14_digits"
    if lowered_name == "cpf" or lowered_name.startswith("cpf_"):
        return "cpf_11_digits"
    if lowered_name == "uf" or lowered_name.endswith("_uf") or lowered_name.startswith("uf_"):
        return "uf_code"
    if lowered_name in {"municipio_ibge", "codigo_municipio", "ibs_cbs_codigo_municipio_incidencia"}:
        return "ibge_municipality_7_digits"
    if "cnae" in lowered_name:
        return "cnae_7_digits"
    if lowered_name == "item_lista_servico":
        return "lc116_service_item"
    if lowered_name.startswith("ibs_cbs_classificacao_tributaria"):
        return "cclasstrib_6_digits"
    if lowered_name.startswith("ibs_cbs_situacao_tributaria"):
        return "ibs_cbs_cst_3_digits"
    if "situacao_tributaria_pis_cofins" in lowered_name:
        return "pis_cofins_cst"
    if "icms_situacao_tributaria" in lowered_name:
        return "icms_cst_or_csosn"
    if any(token in lowered_name for token in ("aliquota", "percentual", "porcentagem", "reducao", "taxa_")):
        if "%" in label or "percentual" in lowered_name or lowered_name.startswith("perc_") or "reducao" in lowered_name:
            return "percentage_decimal"
        return "decimal_rate"
    if (
        lowered_name.startswith(("valor_", "base_calculo", "custo_", "desconto_", "valor"))
        or "(r$)" in lowered_label
    ):
        return "decimal_amount"
    return None


def _fiscal_references(name: str, table: str) -> list[str]:
    lowered = name.lower()
    lowered_table = table.lower()
    references: list[str] = []
    if "icms" in lowered or "icms" in lowered_table or lowered in {"aliquota_interestadual", "aliquota_interna"}:
        references.append("icms_reference")
    if (
        "cest" in lowered or "_st" in lowered or lowered.endswith("_retido_st")
        or "icms st" in lowered_table
    ):
        references.append("mva_reference")
    if any(token in lowered for token in ("iss", "item_lista_servico", "codigo_tributacao_nacional_iss")):
        references.extend(("iss_municipal_reference", "lc116_service_catalog"))
    if (
        any(token in lowered for token in ("ibs", "cbs", "cclasstrib", "cindop"))
        or lowered.startswith("is_")
        or "ibs cbs" in lowered_table
        or lowered_table == "relacionada - is"
    ):
        references.append("reforma_reference")
    if "cfop" in lowered:
        references.append("cfop_table")
    if "ncm" in lowered:
        references.append("ncm_table")
    if "pis" in lowered or "cofins" in lowered or "pis" in lowered_table or "cofins" in lowered_table:
        references.append("pis_cofins_cst")
    if "ipi" in lowered or "ipi" in lowered_table:
        references.append("ipi_cst")
    if "nbs" in lowered:
        references.append("nbs_catalog")
    return list(dict.fromkeys(references))


def parse_dictionary(path: Path = SOURCE) -> dict[str, Any]:
    """Parse routes, tables, exact field identifiers and labels without inferring absent fields."""
    routes: list[dict[str, Any]] = []
    module: str | None = None
    menu: str | None = None
    current: dict[str, Any] | None = None
    current_table: dict[str, Any] | None = None

    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("MÓDULO:"):
            module = line.split(":", 1)[1].strip()
            continue
        if line.startswith("Menu:"):
            menu = line.split(":", 1)[1].strip()
            continue
        if line.startswith("Rota:"):
            route = line.split(":", 1)[1].strip()
            if not module or not menu or not route.startswith("/cvk/"):
                raise ValueError(f"Invalid route metadata on source line {line_number}")
            current = {"module": module, "menu": menu, "path": route, "tables": []}
            current_table = {"name": "Tabela Principal", "fields": [], "notes": []}
            current["tables"].append(current_table)
            routes.append(current)
            continue
        if current is None:
            continue
        if line.startswith("[") and line.endswith("]"):
            current_table = {"name": line[1:-1], "fields": [], "notes": []}
            current["tables"].append(current_table)
            continue
        if line.startswith("* Obs:"):
            assert current_table is not None
            current_table["notes"].append({"text": line[1:].strip(), "source_line": line_number})
            continue
        match = FIELD_RE.match(line)
        if match:
            assert current_table is not None
            name, label = match.group(1).strip(), match.group(2).strip()
            if not name or not label:
                raise ValueError(f"Empty field name or label on source line {line_number}")
            current_table["fields"].append(
                {
                    "name": name,
                    "label": label,
                    "source_line": line_number,
                    "validation_profile": _validation_profile(name, label, current_table["name"]),
                    "fiscal_references": _fiscal_references(name, current_table["name"]),
                }
            )

    if not routes:
        raise ValueError(f"No CAVOK routes found in {path}")
    route_paths = [route["path"] for route in routes]
    if len(route_paths) != len(set(route_paths)):
        raise ValueError("Duplicate CAVOK route in source dictionary")
    field_count = sum(len(table["fields"]) for route in routes for table in route["tables"])
    return {
        "schema_version": 1,
        "source_document": str(path.relative_to(ROOT)),
        "field_types_note": (
            "The source dictionary documents field names and labels, not database types or mandatory status. "
            "Validation profiles are limited to explicit, recognizable fiscal formats."
        ),
        "module_count": len({route["module"] for route in routes}),
        "route_count": len(routes),
        "field_count": field_count,
        "routes": routes,
    }


def main() -> None:
    catalog = parse_dictionary()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(OUTPUT.relative_to(ROOT)),
                "modules": catalog["module_count"],
                "routes": catalog["route_count"],
                "fields": catalog["field_count"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
