#!/usr/bin/env python3
"""Generate cross-referenced spreadsheets (XLSX + CSV) linking fiscal error sources to dicionario_dados_cavok.txt."""

from __future__ import annotations

import collections
import csv
from pathlib import Path
import sys
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data.cavok_dictionary import load_cavok_dictionary
from app.data.error_cavok_crossref import crossref_error_to_cavok
from app.data.error_source_importer import (
    CTE_OS_RULES_CSV,
    NFE_CSV,
    NFE_RULES_CSV,
    NFSE_XLSX,
    parse_detailed_rule_csv,
    parse_nfe_rejections,
    parse_nfse_rules,
)

OUT_XLSX = ROOT / "docs" / "dicionarios" / "cruzamento_erros_cavok.xlsx"
OUT_CSV = ROOT / "docs" / "dicionarios" / "cruzamento_erros_cavok.csv"

CROSSREF_COLUMNS = [
    "Fonte planilha",
    "Documento",
    "Codigo erro",
    "Resumo / Mensagem",
    "Identificador regra",
    "Categoria",
    "Campos / XML da planilha",
    "Ponto de verificacao planilha",
    "Cobertura dicionario TXT",
    "Rotas CAVOK (TXT)",
    "Menus CAVOK (TXT)",
    "Tabelas CAVOK (TXT)",
    "Campos CAVOK (campo = rotulo)",
    "Lacunas no dicionario TXT",
    "Orientacao de correcao",
]


def _crossref_row(
    *,
    source_name: str,
    document_model: str,
    code: str,
    title: str,
    rule_id: str = "",
    category: str = "",
    fields_to_check: str = "",
    system_location: str = "",
    business_rule: str = "",
    xml_path: str = "",
    xml_field: str = "",
    correction: str = "",
) -> dict[str, str]:
    xref = crossref_error_to_cavok(
        document_model=document_model,
        title=title,
        category=category,
        business_rule=business_rule,
        fields_to_check=fields_to_check,
        system_location=system_location,
        xml_path=xml_path,
        xml_field=xml_field,
    )
    return {
        "Fonte planilha": source_name,
        "Documento": document_model,
        "Codigo erro": code,
        "Resumo / Mensagem": title,
        "Identificador regra": rule_id,
        "Categoria": category,
        "Campos / XML da planilha": fields_to_check,
        "Ponto de verificacao planilha": system_location,
        "Cobertura dicionario TXT": xref["coverage"],
        "Rotas CAVOK (TXT)": "; ".join(xref["routes"]),
        "Menus CAVOK (TXT)": "; ".join(xref["menus"]),
        "Tabelas CAVOK (TXT)": "; ".join(xref["tables"]),
        "Campos CAVOK (campo = rotulo)": " | ".join(xref["formatted_fields"]),
        "Lacunas no dicionario TXT": " | ".join(xref["gap_notes"]),
        "Orientacao de correcao": correction,
    }


def _collect_rows() -> dict[str, list[dict[str, str]]]:
    nfe_rows = []
    for entry in parse_detailed_rule_csv(NFE_RULES_CSV):
        rule = entry["rules"][0]
        nfe_rows.append(
            _crossref_row(
                source_name=NFE_RULES_CSV.name,
                document_model=entry["document_model"],
                code=entry["code"],
                title=entry["title"],
                rule_id=rule.get("rule_id", ""),
                category=rule.get("category", ""),
                fields_to_check=rule.get("fields_to_check", ""),
                system_location=rule.get("system_location", ""),
                business_rule=rule.get("business_rule", ""),
                correction=rule.get("correction", entry["how_to_fix"]),
            )
        )

    cte_rows = []
    for entry in parse_detailed_rule_csv(CTE_OS_RULES_CSV):
        rule = entry["rules"][0]
        cte_rows.append(
            _crossref_row(
                source_name=CTE_OS_RULES_CSV.name,
                document_model=entry["document_model"],
                code=entry["code"],
                title=entry["title"],
                rule_id=rule.get("rule_id", ""),
                category=rule.get("category", ""),
                fields_to_check=rule.get("fields_to_check", ""),
                system_location=rule.get("system_location", ""),
                business_rule=rule.get("business_rule", ""),
                correction=rule.get("correction", entry["how_to_fix"]),
            )
        )

    nfse_rows = []
    for entry in parse_nfse_rules(NFSE_XLSX):
        for rule in entry.get("rules") or [{}]:
            nfse_rows.append(
                _crossref_row(
                    source_name=f"{NFSE_XLSX.name} ({rule.get('source_file', entry['source'])})",
                    document_model=entry["document_model"],
                    code=entry["code"],
                    title=entry["title"],
                    fields_to_check=rule.get("fields_to_check", ""),
                    business_rule=rule.get("business_rule", entry["description"]),
                    xml_path=rule.get("xml_path", ""),
                    xml_field=rule.get("xml_field", ""),
                    correction=entry["how_to_fix"],
                )
            )

    rej_rows = []
    for entry in parse_nfe_rejections(NFE_CSV):
        rule = (entry.get("rules") or [{}])[0]
        rej_rows.append(
            _crossref_row(
                source_name=NFE_CSV.name,
                document_model=entry["document_model"],
                code=entry["code"],
                title=entry["title"],
                business_rule=rule.get("business_rule", ""),
                correction=entry["how_to_fix"],
            )
        )

    return {
        "NF-e (Regras)": nfe_rows,
        "CT-e OS": cte_rows,
        "NFS-e DPS": nfse_rows,
        "Rejeicoes NF-e NFC-e": rej_rows,
    }


def _write_table_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list[Any]]) -> None:
    ws = wb.create_sheet(title=title)
    ws.append(headers)
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{ws.cell(row=max(1, ws.max_row), column=len(headers)).coordinate}"
    for col_idx, header in enumerate(headers, 1):
        width = min(65, max(16, len(header) + 4))
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width


def export_crossref() -> dict[str, Any]:
    datasets = _collect_rows()
    all_rows = [row for rows in datasets.values() for row in rows]
    dictionary = load_cavok_dictionary()

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CROSSREF_COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(all_rows)

    wb = Workbook()
    resumo = wb.active
    resumo.title = "Resumo"
    resumo.append(["Cruzamento: Erros das Planilhas x Dicionário de Dados CAVOK (TXT)"])
    resumo["A1"].font = Font(size=14, bold=True)
    resumo.append(["Dicionário fonte", dictionary["source_document"]])
    resumo.append(["Módulos / Rotas / Campos no TXT", f"{dictionary['module_count']} módulos / {dictionary['route_count']} rotas / {dictionary['field_count']} campos"])
    resumo.append(["Total de registros cruzados", len(all_rows)])
    resumo.append([])
    resumo.append(["Planilha / Aba", "Registros", "Mapeado exato", "Mapeado parcial ou técnico", "Sem rota no TXT", "Sem cobertura no TXT"])

    route_counts: collections.Counter[str] = collections.Counter()
    gap_counts: collections.Counter[tuple[str, str]] = collections.Counter()

    for tab_name, rows in datasets.items():
        cov = collections.Counter(r["Cobertura dicionario TXT"] for r in rows)
        resumo.append([
            tab_name,
            len(rows),
            cov.get("mapeado_exato", 0),
            cov.get("mapeado_parcial_ou_tecnico", 0),
            cov.get("sem_rota_no_txt", 0),
            cov.get("sem_cobertura_no_txt", 0),
        ])
        for row in rows:
            for route in [part.strip() for part in row["Rotas CAVOK (TXT)"].split(";") if part.strip()]:
                route_counts[route] += 1
            for gap in [part.strip() for part in row["Lacunas no dicionario TXT"].split(" | ") if part.strip()]:
                gap_counts[(row["Documento"], gap)] += 1

    resumo.append([])
    resumo.append(["Rotas CAVOK referenciadas", "Ocorrências em regras"])
    for route, count in route_counts.most_common():
        resumo.append([route, count])
    resumo.column_dimensions["A"].width = 48
    resumo.column_dimensions["B"].width = 24
    for col in ("C", "D", "E", "F"):
        resumo.column_dimensions[col].width = 24

    for tab_name, rows in datasets.items():
        _write_table_sheet(
            wb,
            tab_name,
            CROSSREF_COLUMNS,
            [[row[col] for col in CROSSREF_COLUMNS] for row in rows],
        )

    gap_rows = [
        [doc, gap, cnt]
        for (doc, gap), cnt in gap_counts.most_common()
    ]
    _write_table_sheet(
        wb,
        "Lacunas TXT",
        ["Documento", "Lacuna identificada em dicionario_dados_cavok.txt", "Regras impactadas"],
        gap_rows,
    )

    wb.save(OUT_XLSX)
    return {
        "xlsx": str(OUT_XLSX),
        "csv": str(OUT_CSV),
        "total_rows": len(all_rows),
        "tabs": {k: len(v) for k, v in datasets.items()},
        "routes": dict(route_counts),
        "gaps": len(gap_rows),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(export_crossref(), ensure_ascii=False, indent=2))
