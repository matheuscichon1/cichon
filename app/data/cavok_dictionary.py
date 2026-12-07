"""Machine-readable CAVOK field metadata and links to local fiscal references."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


SEED_PATH = Path(__file__).with_name("cavok_data_dictionary.json")


@lru_cache(maxsize=1)
def load_cavok_dictionary() -> dict[str, Any]:
    with SEED_PATH.open(encoding="utf-8") as stream:
        catalog = json.load(stream)
    if catalog.get("schema_version") != 1 or not isinstance(catalog.get("routes"), list):
        raise ValueError(f"Invalid CAVOK dictionary seed: {SEED_PATH}")
    return catalog


def search_cavok_fields(
    *,
    route: str | None = None,
    module: str | None = None,
    field_name: str | None = None,
    query: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    catalog = load_cavok_dictionary()
    normalized_route = route.strip().rstrip("/") + "/" if route and route.strip() else None
    normalized_module = module.strip().casefold() if module else None
    normalized_field = field_name.strip().casefold() if field_name else None
    normalized_query = query.strip().casefold() if query else None
    matches: list[dict[str, Any]] = []

    has_field_filter = bool(normalized_route or normalized_module or normalized_field or normalized_query)
    if has_field_filter:
        for route_entry in catalog["routes"]:
            if normalized_route and route_entry["path"] != normalized_route:
                continue
            if normalized_module and route_entry["module"].casefold() != normalized_module:
                continue
            for table in route_entry["tables"]:
                for field in table["fields"]:
                    if normalized_field and field["name"].casefold() != normalized_field:
                        continue
                    haystack = " ".join(
                        (
                            route_entry["module"],
                            route_entry["menu"],
                            route_entry["path"],
                            table["name"],
                            field["name"],
                            field["label"],
                        )
                    ).casefold()
                    if normalized_query and normalized_query not in haystack:
                        continue
                    matches.append(
                        {
                            "module": route_entry["module"],
                            "menu": route_entry["menu"],
                            "route": route_entry["path"],
                            "table": table["name"],
                            **field,
                        }
                    )

    bounded_limit = max(1, min(limit, 500))
    return {
        "source_document": catalog["source_document"],
        "module_count": catalog["module_count"],
        "route_count": catalog["route_count"],
        "field_count": catalog["field_count"],
        "routes": [
            {"module": item["module"], "menu": item["menu"], "path": item["path"]}
            for item in catalog["routes"]
            if (not normalized_route or item["path"] == normalized_route)
            and (not normalized_module or item["module"].casefold() == normalized_module)
        ],
        "total_matches": len(matches),
        "truncated": len(matches) > bounded_limit,
        "matches": matches[:bounded_limit],
    }


def summarize_linked_fiscal_references(references: list[str]) -> dict[str, dict[str, Any]]:
    """Return coverage statuses, not guessed tax values, for linked local datasets."""
    summaries: dict[str, dict[str, Any]] = {}
    if "icms_reference" in references:
        from app.data.fiscal_references import get_icms_reference

        reference = get_icms_reference()
        pending = sum(
            1 for row in reference["uf_rates"]
            if row.get("status") == "pendente_legislacao_local" or not row.get("internal_rate_pct")
        )
        summaries["icms_reference"] = {
            "status": "pendente_legislacao_local" if pending else "dados_locais_carregados",
            "federal_interstate_rule_count": len(reference["federal_interstate_rules"]),
            "uf_rates_pending": pending,
        }
    if "mva_reference" in references:
        from app.data.fiscal_references import get_mva_reference

        reference = get_mva_reference()
        summaries["mva_reference"] = {
            "status": reference["status"],
            "active_record_count": len(reference["records"]),
        }
    if "iss_municipal_reference" in references:
        from app.data.fiscal_references import get_iss_reference

        reference = get_iss_reference()
        summaries["iss_municipal_reference"] = {
            "status": reference["status"],
            "active_record_count": len(reference["records"]),
            "minimum_rate_pct": reference["federal_fallback"]["minimum_rate_pct"],
            "maximum_rate_pct": reference["federal_fallback"]["maximum_rate_pct"],
            "service_catalog_coverage": reference["service_catalog_coverage"],
        }
    return summaries
