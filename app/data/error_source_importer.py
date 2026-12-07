"""Parsers for the user-provided fiscal error references."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
import re
import unicodedata
from typing import Any

from openpyxl import load_workbook


SOURCE_DIR = Path(__file__).parent / "error_sources"
NFE_CSV = SOURCE_DIR / "rejeicoes-nfe.csv"
NFSE_XLSX = SOURCE_DIR / "anexo-i-sefin-adn-dps-nfse-snnfse-v1.01-20260209.xlsx"
NFE_RULES_CSV = SOURCE_DIR / "nfe_erros_x_regras_negocio.csv"
NFE_RULES_XLSX = SOURCE_DIR / "nfe_erros_x_regras_negocio.xlsx"
CTE_OS_RULES_CSV = SOURCE_DIR / "cte_os_erros_x_regras_negocio.csv"
ERROR_CODE_PATTERN = re.compile(r"E\d{4}", re.IGNORECASE)
NUMERIC_ERROR_CODE_PATTERN = re.compile(r"\d{3,4}")


def _normalized(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in text if not unicodedata.combining(char)).upper().strip()


def _csv_document_model(*values: str) -> str:
    text = " ".join(values).upper()
    has_nfce = bool(re.search(r"\bNFC(?:-?E)\b", text))
    has_nfe = bool(re.search(r"\bNF-?E\b", text))
    if has_nfce and not has_nfe:
        return "NFC-e"
    if has_nfe and not has_nfce:
        return "NF-e"
    return "NF-e/NFC-e"


def _document_model(value: Any) -> str:
    text = _normalized(value)
    if "CT-E" in text or "CTE" in text:
        return "CT-e OS" if " OS" in text or "(67)" in text else "CT-e"
    if "NFC-E" in text or "NFCE" in text or "(65)" in text:
        return "NFC-e"
    if "NFS-E" in text or "NFSE" in text or "DPS" in text:
        return "NFS-e/DPS"
    return "NF-e"


def _entry(
    *,
    code: str,
    title: str,
    severity: str,
    description: str,
    how_to_fix: str,
    document_model: str,
    source: str,
    rules: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "title": title,
        "severity": severity,
        "description": description,
        "how_to_fix": how_to_fix,
        "document_model": document_model,
        "source": source,
        "rules": rules or [],
    }


def _merge_entry(current: dict[str, Any], incoming: dict[str, Any]) -> None:
    for field in ("description", "how_to_fix"):
        if incoming[field] and incoming[field] not in current[field]:
            current[field] += f"\n{incoming[field]}"
    sources = current["source"].split("; ")
    if incoming["source"] not in sources:
        current["source"] = f'{current["source"]}; {incoming["source"]}'
    current_rules = current.setdefault("rules", [])
    for rule in incoming.get("rules", []):
        fingerprint = tuple(sorted((key, value) for key, value in rule.items() if key != "source_file"))
        match = next(
            (
                existing
                for existing in current_rules
                if tuple(sorted((key, value) for key, value in existing.items() if key != "source_file"))
                == fingerprint
            ),
            None,
        )
        if match is None:
            current_rules.append(rule)
        else:
            files = [part.strip() for part in match.get("source_file", "").split(";") if part.strip()]
            incoming_file = rule.get("source_file", "")
            if incoming_file and incoming_file not in files:
                match["source_file"] = "; ".join([*files, incoming_file])


def _detailed_rule_entry(row: dict[str, Any], source_file: str) -> dict[str, Any] | None:
    normalized_row = {_normalized(key): str(value or "").strip() for key, value in row.items()}

    def field(name: str) -> str:
        return normalized_row.get(_normalized(name), "")

    code = field("Codigo de erro cStat")
    title = field("Resumo do erro")
    if not NUMERIC_ERROR_CODE_PATTERN.fullmatch(code) or not title:
        return None

    rule = {
        "rule_id": field("Identificador da regra"),
        "category": field("Categoria"),
        "business_rule": field("Regra de negocio / quando ocorre"),
        "fields_to_check": field("Campos e dados a conferir"),
        "system_location": field("Ponto de verificacao no Cavok"),
        "correction": field("Orientacao de correcao"),
        "application": field("Aplicacao da validacao"),
        "validity": field("Vigencia / observacao"),
        "scope": field("Escopo"),
        "official_source": field("Fonte oficial"),
        "source_file": source_file,
    }
    rule = {key: value for key, value in rule.items() if value}
    description_parts = []
    labels = (
        ("Identificador", "rule_id"),
        ("Categoria", "category"),
        ("Regra", "business_rule"),
        ("Campos a conferir", "fields_to_check"),
        ("Aplicação", "application"),
        ("Vigência", "validity"),
        ("Escopo", "scope"),
        ("Fonte oficial", "official_source"),
    )
    for label, key in labels:
        value = rule.get(key)
        if value:
            description_parts.append(f"{label}: {value}")
    correction = rule.get("correction") or "Consulte a regra aplicável e corrija os dados antes de retransmitir."
    effect = _normalized(field("Aplicacao da validacao"))
    severity = "aviso" if "AVISO" in effect or "ALERTA" in effect else "critico"
    return _entry(
        code=code,
        title=title,
        severity=severity,
        description="\n".join(description_parts),
        how_to_fix=correction,
        document_model=_document_model(field("Documento")),
        source=source_file,
        rules=[rule],
    )


def parse_detailed_rule_csv(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig", newline="") as source_file:
        reader = csv.DictReader(source_file, delimiter=";")
        for row in reader:
            entry = _detailed_rule_entry(row, path.name)
            if entry:
                entries.append(entry)
    return entries


def parse_nfe_workbook_rules(path: Path = NFE_RULES_XLSX) -> list[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if "NF-e - Regras" not in workbook.sheetnames:
            return []
        sheet = workbook["NF-e - Regras"]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, ())
        entries: list[dict[str, Any]] = []
        for values in rows:
            row = {
                str(header): values[index] if index < len(values) else None
                for index, header in enumerate(headers)
                if header is not None
            }
            entry = _detailed_rule_entry(row, path.name)
            if entry:
                entries.append(entry)
        return entries
    finally:
        workbook.close()


def parse_nfe_rejections(path: Path = NFE_CSV) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig", newline="") as source_file:
        reader = csv.DictReader(source_file, delimiter=";")
        for row in reader:
            code = str(row.get("Código") or "").strip()
            title = str(row.get("Mensagem") or "").strip()
            effect = str(row.get("Efeito") or "").strip()
            rule = str(row.get("Regras") or "").strip()
            if not code or not title:
                continue
            severity = "aviso" if "AVISO" in _normalized(effect) else "critico"
            description = f"Efeito: {effect or 'não informado'}."
            if rule:
                description += f" Regra oficial: {rule}"
            entries.append(
                _entry(
                    code=code,
                    title=title,
                    severity=severity,
                    description=description,
                    how_to_fix=(
                        f"Revise os dados do documento conforme a regra oficial: {rule}"
                        if rule
                        else "Consulte a regra oficial aplicável e corrija os dados antes de retransmitir."
                    ),
                    document_model=_csv_document_model(title, rule),
                    source=path.name,
                    rules=[
                        {
                            key: value
                            for key, value in {
                                "business_rule": rule,
                                "effect": effect,
                                "source_file": path.name,
                            }.items()
                            if value
                        }
                    ],
                )
            )
    return entries


def _parse_nfse_sheet(sheet: Any) -> list[dict[str, Any]]:
    rows = list(sheet.iter_rows(values_only=True))
    header_index = None
    columns: dict[str, int] = {}
    for row_index, row in enumerate(rows):
        labels = {_normalized(value): index for index, value in enumerate(row) if value is not None}
        code_column = next((index for label, index in labels.items() if "COD. ERRO" in label), None)
        message_column = next((index for label, index in labels.items() if "MSG. ERRO" in label), None)
        if code_column is not None and message_column is not None:
            header_index = row_index
            columns = labels
            columns["__code"] = code_column
            columns["__message"] = message_column
            break
    if header_index is None:
        return []

    xml_path_column = next(
        (
            index
            for row in rows[: header_index + 1]
            for index, value in enumerate(row)
            if "CAMINHO NO XML" in _normalized(value)
        ),
        None,
    )
    xml_field_column = next(
        (
            index
            for row in rows[: header_index + 1]
            for index, value in enumerate(row)
            if _normalized(value) == "CAMPO"
        ),
        None,
    )
    rule_column = next((index for label, index in columns.items() if label.startswith("REGRAS DE NEGOCIO")), None)
    effect_column = next((index for label, index in columns.items() if label == "EFEITO"), None)
    note_column = next((index for label, index in columns.items() if "NOTAS EXPLICATIVAS" in label), None)
    entries: list[dict[str, Any]] = []
    current_xml_path = ""
    current_xml_field = ""
    for row in rows[header_index + 1 :]:
        raw_path = (
            str(row[xml_path_column] or "").strip()
            if xml_path_column is not None and xml_path_column < len(row)
            else ""
        )
        raw_field = (
            str(row[xml_field_column] or "").strip()
            if xml_field_column is not None and xml_field_column < len(row)
            else ""
        )
        if raw_path == "-":
            current_xml_path = ""
            current_xml_field = "" if raw_field in {"", "-"} else raw_field
        elif raw_path:
            current_xml_path = raw_path
            current_xml_field = "" if raw_field in {"", "-"} else raw_field
        elif raw_field and raw_field != "-":
            current_xml_field = raw_field

        code_value = row[columns["__code"]] if columns["__code"] < len(row) else None
        code = str(code_value or "").strip().upper()
        if not ERROR_CODE_PATTERN.fullmatch(code):
            continue
        message_value = row[columns["__message"]] if columns["__message"] < len(row) else None
        title = str(message_value or "").strip()
        if not title:
            continue
        rule_value = row[rule_column] if rule_column is not None and rule_column < len(row) else None
        effect_value = row[effect_column] if effect_column is not None and effect_column < len(row) else None
        note_value = row[note_column] if note_column is not None and note_column < len(row) else None
        rule = str(rule_value or "").strip()
        effect = str(effect_value or "").strip()
        note = str(note_value or "").strip()
        xml_location = (
            f"{current_xml_path}{current_xml_field}"
            if current_xml_path and current_xml_field
            else (current_xml_path or current_xml_field)
        )
        description = f"Regra oficial: {rule}" if rule else title
        if note and note not in {"-", "–"}:
            description += f" Observação: {note}"
        entries.append(
            _entry(
                code=code,
                title=title,
                severity="aviso" if "AVISO" in _normalized(effect) else "critico",
                description=description,
                how_to_fix=(
                    f"Revise os campos da DPS/NFS-e conforme a regra oficial: {rule}"
                    if rule
                    else "Revise os dados da DPS/NFS-e conforme a documentação oficial."
                ),
                document_model="NFS-e/DPS",
                source=f"{sheet.title}",
                rules=[
                    {
                        key: value
                        for key, value in {
                            "business_rule": rule,
                            "fields_to_check": xml_location,
                            "xml_path": current_xml_path,
                            "xml_field": current_xml_field,
                            "effect": effect,
                            "notes": note,
                            "source_file": sheet.title,
                        }.items()
                        if value
                    }
                ],
            )
        )
    return entries


def parse_nfse_rules(path: Path = NFSE_XLSX) -> list[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        entries: dict[str, dict[str, Any]] = {}
        for sheet_name in ("RN_RECEPCAO_DPS", "RN DPS_NFS-e"):
            if sheet_name not in workbook.sheetnames:
                continue
            for entry in _parse_nfse_sheet(workbook[sheet_name]):
                current = entries.get(entry["code"])
                if current is None:
                    entries[entry["code"]] = entry
                    continue
                _merge_entry(current, entry)
        return list(entries.values())
    finally:
        workbook.close()


@lru_cache(maxsize=1)
def load_official_error_entries() -> dict[tuple[str, str], dict[str, Any]]:
    from app.data.error_cavok_crossref import enrich_error_entry_with_cavok

    entries = parse_nfe_rejections()
    entries.extend(parse_nfse_rules())
    entries.extend(parse_detailed_rule_csv(NFE_RULES_CSV))
    entries.extend(parse_nfe_workbook_rules())
    entries.extend(parse_detailed_rule_csv(CTE_OS_RULES_CSV))
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in entries:
        key = (entry["document_model"], entry["code"].upper())
        current = merged.get(key)
        if current is None:
            merged[key] = entry
        else:
            _merge_entry(current, entry)
    for entry in merged.values():
        enrich_error_entry_with_cavok(entry)
    return merged
