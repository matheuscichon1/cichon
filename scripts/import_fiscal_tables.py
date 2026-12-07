#!/usr/bin/env python3
"""Validate and idempotently import cited fiscal CSV/JSON/XML records into app/data."""

from __future__ import annotations

import argparse
import csv
from datetime import date
import json
import os
from pathlib import Path
import re
import tempfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "app" / "data"
DEFAULT_OUTPUTS = {
    "icms-uf": DATA_DIR / "icms_reference.json",
    "mva": DATA_DIR / "mva_reference.json",
    "iss": DATA_DIR / "iss_municipal_reference.json",
}
UF_CODES = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}
SERVICE_CODE_RE = re.compile(r"^\d{1,2}\.\d{2}$")
CENT = Decimal("0.01")


class ImportValidationError(ValueError):
    """Input row is missing required legal evidence or has invalid fiscal values."""


def _decimal(value: Any, field: str, *, minimum: Decimal, maximum: Decimal) -> str:
    if value is None or str(value).strip() == "":
        raise ImportValidationError(f"{field} is required")
    try:
        parsed = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ImportValidationError(f"{field} must be a decimal number") from exc
    if not parsed.is_finite() or parsed < minimum or parsed > maximum:
        raise ImportValidationError(f"{field} must be between {minimum} and {maximum}")
    return format(parsed.quantize(CENT, rounding=ROUND_HALF_UP), "f")


def _optional_decimal(value: Any, field: str, *, minimum: Decimal, maximum: Decimal) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    return _decimal(value, field, minimum=minimum, maximum=maximum)


def _date(value: Any, field: str, *, optional: bool = False) -> str | None:
    text = str(value or "").strip()
    if not text and optional:
        return None
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise ImportValidationError(f"{field} must use YYYY-MM-DD format") from exc
    return text


def _source(value: Any) -> str:
    source = str(value or "").strip()
    if not source:
        raise ImportValidationError("source must cite the official law, decree, convention, or protocol")
    return source


def validate_record(dataset: str, row: dict[str, Any]) -> dict[str, Any]:
    """Validate a source row and normalize it without binary floating-point values."""
    source = _source(row.get("source"))
    starts = _date(row.get("effective_from"), "effective_from")
    ends = _date(row.get("effective_to"), "effective_to", optional=True)
    if ends and starts and ends < starts:
        raise ImportValidationError("effective_to cannot be earlier than effective_from")

    if dataset == "icms-uf":
        uf = str(row.get("uf") or "").strip().upper()
        if uf not in UF_CODES:
            raise ImportValidationError(f"uf must be a Brazilian state code: {uf!r}")
        return {
            "uf": uf,
            "internal_rate_pct": _decimal(
                row.get("internal_rate_pct"), "internal_rate_pct",
                minimum=Decimal("0"), maximum=Decimal("100"),
            ),
            "fcp_rate_pct": _optional_decimal(
                row.get("fcp_rate_pct"), "fcp_rate_pct",
                minimum=Decimal("0"), maximum=Decimal("100"),
            ),
            "effective_from": starts,
            "effective_to": ends,
            "source": source,
            "status": "importado_pendente_conferencia",
        }

    if dataset == "mva":
        ncm = re.sub(r"\D", "", str(row.get("ncm") or ""))
        cest = re.sub(r"\D", "", str(row.get("cest") or ""))
        origin_uf = str(row.get("origin_uf") or "").strip().upper()
        destination_uf = str(row.get("destination_uf") or "").strip().upper()
        if len(ncm) != 8:
            raise ImportValidationError("ncm must contain exactly 8 digits")
        if cest and len(cest) != 7:
            raise ImportValidationError("cest must be empty or contain exactly 7 digits")
        if origin_uf not in UF_CODES or destination_uf not in UF_CODES:
            raise ImportValidationError("origin_uf and destination_uf must be Brazilian state codes")
        return {
            "ncm": ncm,
            "cest": cest or None,
            "origin_uf": origin_uf,
            "destination_uf": destination_uf,
            "mva_original_pct": _decimal(
                row.get("mva_original_pct"), "mva_original_pct",
                minimum=Decimal("0"), maximum=Decimal("1000"),
            ),
            "mva_adjusted_pct": _decimal(
                row.get("mva_adjusted_pct"), "mva_adjusted_pct",
                minimum=Decimal("0"), maximum=Decimal("1000"),
            ),
            "effective_from": starts,
            "effective_to": ends,
            "source": source,
            "status": "importado_pendente_conferencia",
        }

    if dataset == "iss":
        municipality_code = re.sub(r"\D", "", str(row.get("municipality_code") or ""))
        service_code = str(row.get("service_code") or "").strip()
        withholding = str(row.get("withholding") or "").strip().lower()
        if len(municipality_code) != 7:
            raise ImportValidationError("municipality_code must contain 7 IBGE digits")
        if not SERVICE_CODE_RE.fullmatch(service_code):
            raise ImportValidationError("service_code must be a LC 116 item such as 01.01")
        if withholding not in {"sim", "nao", "condicional"}:
            raise ImportValidationError("withholding must be sim, nao, or condicional")
        return {
            "municipality_code": municipality_code,
            "service_code": service_code,
            "rate_pct": _decimal(
                row.get("rate_pct"), "rate_pct",
                minimum=Decimal("2"), maximum=Decimal("5"),
            ),
            "withholding": withholding,
            "effective_from": starts,
            "effective_to": ends,
            "source": source,
            "status": "importado_pendente_conferencia",
        }

    raise ImportValidationError(f"unsupported dataset: {dataset}")


def _read_rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ImportValidationError("CSV must have unique column names in its header")
            rows = []
            for row in reader:
                if None in row:
                    raise ImportValidationError("CSV row has more values than the header")
                rows.append(dict(row))
            return rows
    if path.suffix.lower() == ".json":
        with path.open(encoding="utf-8") as stream:
            value = json.load(stream, parse_float=Decimal, parse_int=int)
        if isinstance(value, dict):
            value = value.get("records")
        if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
            raise ImportValidationError("JSON input must be an array of records or an object with a records array")
        return value
    if path.suffix.lower() == ".xml":
        root = ET.parse(path).getroot()
        rows = []
        for element in root:
            row = {child.tag.rsplit("}", 1)[-1]: child.text or "" for child in element}
            if row:
                rows.append(row)
        return rows
    raise ImportValidationError("input must be a CSV, JSON, or XML file")


def _read_target(dataset: str, path: Path) -> dict[str, Any]:
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            target = json.load(stream, parse_float=Decimal, parse_int=int)
        if not isinstance(target, dict) or not isinstance(target.get("records" if dataset != "icms-uf" else "uf_rates"), list):
            raise ImportValidationError(f"invalid target seed schema: {path}")
        return target
    if dataset == "icms-uf":
        return {"schema_version": 1, "federal_interstate_rules": [], "uf_rates": []}
    if dataset == "iss":
        return {
            "schema_version": 1,
            "federal_fallback": {
                "minimum_rate_pct": "2.00",
                "maximum_rate_pct": "5.00",
                "source": "Lei Complementar nº 116/2003, art. 8º-A",
                "status": "faixa_federal_sem_aliquota_municipal",
            },
            "records": [],
            "empty_status": "pendente_legislacao_local",
        }
    return {"schema_version": 1, "records": [], "empty_status": "pendente_legislacao_local"}


def _record_key(dataset: str, row: dict[str, Any]) -> tuple[str, ...]:
    if dataset == "icms-uf":
        return (row["uf"], row["effective_from"])
    if dataset == "mva":
        return (
            row["ncm"], row["cest"] or "", row["origin_uf"], row["destination_uf"],
            row["effective_from"],
        )
    return (row["municipality_code"], row["service_code"], row["effective_from"])


def _upsert(dataset: str, target: dict[str, Any], incoming: dict[str, Any]) -> bool:
    list_key = "uf_rates" if dataset == "icms-uf" else "records"
    records = target[list_key]
    key = _record_key(dataset, incoming)
    for index, existing in enumerate(records):
        if _record_key(dataset, existing) == key:
            changed = existing != incoming
            records[index] = incoming
            return changed
    if dataset == "icms-uf":
        records[:] = [
            item for item in records
            if not (item.get("uf") == incoming["uf"] and item.get("status") == "pendente_legislacao_local")
        ]
    records.append(incoming)
    return True


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temp_name = stream.name
            json.dump(payload, stream, ensure_ascii=False, indent=2, default=_json_default)
            stream.write("\n")
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def _json_default(value: Any) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def import_records(dataset: str, input_path: Path, output_path: Path, *, dry_run: bool = False) -> dict[str, int]:
    """Validate every row, then atomically upsert it into the versioned JSON seed."""
    source_rows = _read_rows(input_path)
    if not source_rows:
        raise ImportValidationError("input has no data rows")
    normalized = [validate_record(dataset, row) for row in source_rows]
    keys = [_record_key(dataset, row) for row in normalized]
    if len(keys) != len(set(keys)):
        raise ImportValidationError("input contains duplicate natural keys")

    target = _read_target(dataset, output_path)
    inserted = updated = unchanged = 0
    list_key = "uf_rates" if dataset == "icms-uf" else "records"
    existing_keys = {_record_key(dataset, row) for row in target[list_key] if row.get("effective_from")}
    for record in normalized:
        key = _record_key(dataset, record)
        existed = key in existing_keys
        changed = _upsert(dataset, target, record)
        if not existed:
            inserted += 1
        elif changed:
            updated += 1
        else:
            unchanged += 1
    if not dry_run:
        _write_json_atomic(output_path, target)
    return {"read": len(normalized), "inserted": inserted, "updated": updated, "unchanged": unchanged}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(DEFAULT_OUTPUTS), required=True)
    parser.add_argument("--input", type=Path, required=True, help="Official CSV/JSON export")
    parser.add_argument("--output", type=Path, help="Target JSON seed (defaults to app/data)")
    parser.add_argument("--dry-run", action="store_true", help="Validate and report without writing")
    args = parser.parse_args()
    output = args.output or DEFAULT_OUTPUTS[args.dataset]
    try:
        result = import_records(args.dataset, args.input, output, dry_run=args.dry_run)
    except (OSError, json.JSONDecodeError, ImportValidationError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps({"dataset": args.dataset, "output": str(output), **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
