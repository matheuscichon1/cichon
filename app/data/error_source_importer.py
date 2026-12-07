"""Parsers for the user-provided official NF-e and NFS-e error references."""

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
ERROR_CODE_PATTERN = re.compile(r"E\d{4}", re.IGNORECASE)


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


def _entry(
    *,
    code: str,
    title: str,
    severity: str,
    description: str,
    how_to_fix: str,
    document_model: str,
    source: str,
) -> dict[str, str]:
    return {
        "code": code,
        "title": title,
        "severity": severity,
        "description": description,
        "how_to_fix": how_to_fix,
        "document_model": document_model,
        "source": source,
    }


def parse_nfe_rejections(path: Path = NFE_CSV) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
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
                    source="rejeicoes-nfe.csv",
                )
            )
    return entries


def _parse_nfse_sheet(sheet: Any) -> list[dict[str, str]]:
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

    rule_column = next((index for label, index in columns.items() if label.startswith("REGRAS DE NEGOCIO")), None)
    effect_column = next((index for label, index in columns.items() if label == "EFEITO"), None)
    note_column = next((index for label, index in columns.items() if "NOTAS EXPLICATIVAS" in label), None)
    entries: list[dict[str, str]] = []
    for row in rows[header_index + 1 :]:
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
            )
        )
    return entries


def parse_nfse_rules(path: Path = NFSE_XLSX) -> list[dict[str, str]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        entries: dict[str, dict[str, str]] = {}
        for sheet_name in ("RN_RECEPCAO_DPS", "RN DPS_NFS-e"):
            if sheet_name not in workbook.sheetnames:
                continue
            for entry in _parse_nfse_sheet(workbook[sheet_name]):
                current = entries.get(entry["code"])
                if current is None:
                    entries[entry["code"]] = entry
                    continue
                sources = current["source"].split("; ")
                if entry["source"] not in sources:
                    current["source"] = f'{current["source"]}; {entry["source"]}'
                if entry["description"] not in current["description"]:
                    current["description"] += f'\n{entry["description"]}'
                if entry["how_to_fix"] not in current["how_to_fix"]:
                    current["how_to_fix"] += f'\n{entry["how_to_fix"]}'
        return list(entries.values())
    finally:
        workbook.close()


@lru_cache(maxsize=1)
def load_official_error_entries() -> dict[tuple[str, str], dict[str, str]]:
    entries = parse_nfe_rejections()
    entries.extend(parse_nfse_rules())
    return {
        (entry["document_model"], entry["code"].upper()): entry
        for entry in entries
    }
