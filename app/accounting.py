"""Exportações contábeis e geração de DANFE em PDF."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path
import re
import uuid
import zipfile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.agent.store import load_all_chat_attachments_full
from app.parsers import parse_invoice_xml


EXPORT_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"
EXPORT_DIR.mkdir(parents=True, exist_ok=True)


def _expand_attachment(filename: str, content: bytes) -> list[tuple[str, bytes]]:
    if filename.lower().endswith(".zip"):
        out: list[tuple[str, bytes]] = []
        try:
            with zipfile.ZipFile(BytesIO(content)) as zf:
                for info in zf.infolist():
                    if not info.is_dir() and info.filename.lower().endswith(".xml"):
                        out.append((info.filename, zf.read(info.filename)))
        except zipfile.BadZipFile:
            pass
        return out
    return [(filename, content)]


def _parse_period_xmls(user_id: int) -> list[tuple[str, object]]:
    parsed: list[tuple[str, object]] = []
    for attachment in load_all_chat_attachments_full(user_id):
        for filename, content in _expand_attachment(
            str(attachment["filename"]),
            bytes(attachment["content_bytes"]),
        ):
            try:
                _, invoice = parse_invoice_xml(content, filename=filename)
                if invoice.document_type in {"nfe", "nfse"}:
                    parsed.append((filename, invoice))
            except Exception:
                continue
    return parsed


def _parse_date(value: str) -> datetime | None:
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _money(value: Decimal | float | None) -> float:
    try:
        return float(Decimal(str(value or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


def generate_accounting_package(
    user_id: int,
    data_inicio: str,
    data_fim: str,
    tipo: str = "todos",
) -> dict[str, object]:
    start = _parse_date(data_inicio)
    end = _parse_date(data_fim)
    if start is None or end is None:
        raise ValueError("Informe as datas no formato YYYY-MM-DD.")
    if end < start:
        raise ValueError("A data final não pode ser anterior à data inicial.")

    selected: list[tuple[str, object]] = []
    for filename, invoice in _parse_period_xmls(user_id):
        if not invoice.has_protocol:
            continue
        issue = _parse_date(invoice.issue_date or "")
        if issue is not None and not (start <= issue <= end.replace(hour=23, minute=59, second=59)):
            continue
        if tipo.lower() in {"entrada", "entradas"} and str(invoice.operation_type or "") not in {"0", "entrada"}:
            continue
        if tipo.lower() in {"saida", "saidas", "saídas"} and str(invoice.operation_type or "") not in {"1", "saida"}:
            continue
        selected.append((filename, invoice))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Conciliação Fiscal"
    headers = [
        "Chave de Acesso",
        "Documento",
        "Data de Emissão",
        "Emitente",
        "Destinatário",
        "CFOP",
        "CST/CSOSN",
        "NCM",
        "Valor",
        "ICMS",
        "PIS",
        "COFINS",
    ]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")

    totals: dict[str, dict[str, float]] = {}
    xml_names: list[str] = []
    for filename, invoice in selected:
        xml_names.append(filename)
        for item in invoice.items:
            cfop = item.cfop or "-"
            cst = item.icms_cst or item.icms_csosn or "-"
            key = f"{cfop}|{cst}"
            bucket = totals.setdefault(key, {"valor": 0.0, "icms": 0.0, "pis": 0.0, "cofins": 0.0})
            bucket["valor"] += _money(item.total_value)
            bucket["icms"] += _money(item.icms_value)
            bucket["pis"] += _money(item.pis_value)
            bucket["cofins"] += _money(item.cofins_value)
            sheet.append([
                invoice.access_key or "",
                invoice.number or "",
                invoice.issue_date or "",
                invoice.emitter.name or invoice.emitter.cnpj or "",
                invoice.recipient.name or invoice.recipient.cnpj or "",
                cfop,
                cst,
                item.ncm or "",
                _money(item.total_value),
                _money(item.icms_value),
                _money(item.pis_value),
                _money(item.cofins_value),
            ])

    summary = workbook.create_sheet("Resumo CFOP-CST")
    summary.append(["CFOP", "CST/CSOSN", "Valor", "ICMS", "PIS", "COFINS"])
    for cell in summary[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
    for key, values in sorted(totals.items()):
        cfop, cst = key.split("|", 1)
        summary.append([cfop, cst, values["valor"], values["icms"], values["pis"], values["cofins"]])

    for ws in (sheet, summary):
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    token = uuid.uuid4().hex
    base = EXPORT_DIR / f"user_{user_id}_pacote_contabil_{token}"
    xlsx_path = base.with_suffix(".xlsx")
    zip_path = base.with_suffix(".zip")
    workbook.save(xlsx_path)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(xlsx_path, arcname=xlsx_path.name)
        for filename, invoice in selected:
            for attachment in load_all_chat_attachments_full(user_id):
                for att_name, content in _expand_attachment(
                    str(attachment["filename"]),
                    bytes(attachment["content_bytes"]),
                ):
                    if att_name == filename:
                        zf.writestr(att_name, content)
                        break

    zip_size = zip_path.stat().st_size
    return {
        "title": f"Pacote Contábil {data_inicio} a {data_fim}",
        "file_size": f"{max(1, zip_size // 1024)} KB",
        "download_url": f"/api/accounting/download/{zip_path.name}",
        "xlsx_url": f"/api/accounting/download/{xlsx_path.name}",
        "documents": len(selected),
        "xml_files": len(xml_names),
    }


def find_invoice_xml(user_id: int, access_key: str) -> tuple[str, bytes, object] | None:
    key_digits = re.sub(r"\D", "", access_key)
    if len(key_digits) != 44:
        return None
    for attachment in load_all_chat_attachments_full(user_id):
        for filename, content in _expand_attachment(
            str(attachment["filename"]),
            bytes(attachment["content_bytes"]),
        ):
            try:
                _, invoice = parse_invoice_xml(content, filename=filename)
            except Exception:
                continue
            if re.sub(r"\D", "", invoice.access_key or "") == key_digits:
                return filename, content, invoice
    return None


def generate_danfe_pdf(filename: str, invoice: object) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    pdf.setTitle(f"DANFE - NF-e {invoice.number or ''}")
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(40, height - 50, "DANFE - Documento Auxiliar da NF-e")
    pdf.setFont("Helvetica", 10)
    rows = [
        ("Arquivo", filename),
        ("Chave de Acesso", invoice.access_key or "-"),
        ("Número", invoice.number or "-"),
        ("Série", invoice.series or "-"),
        ("Emitente", invoice.emitter.name or invoice.emitter.cnpj or "-"),
        ("Destinatário", invoice.recipient.name or invoice.recipient.cnpj or "-"),
        ("Emissão", invoice.issue_date or "-"),
        ("Valor Total", f"R$ {_money(invoice.totals.v_nf):.2f}".replace(".", ",")),
        ("Protocolo", "Autorizada" if invoice.has_protocol else "Não localizado"),
    ]
    y = height - 90
    for label, value in rows:
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(40, y, f"{label}:")
        pdf.setFont("Helvetica", 9)
        pdf.drawString(130, y, str(value)[:100])
        y -= 18
    y -= 10
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(40, y, "Itens")
    y -= 18
    for item in invoice.items[:30]:
        pdf.setFont("Helvetica", 9)
        text = (
            f"{item.number}  {item.description or item.code or '-'}  "
            f"NCM {item.ncm or '-'}  CFOP {item.cfop or '-'}  "
            f"CSOSN/CST {item.icms_cst or item.icms_csosn or '-'}  "
            f"R$ {_money(item.total_value):.2f}"
        ).replace(".", ",")
        pdf.drawString(40, y, text[:145])
        y -= 14
    pdf.save()
    return buffer.getvalue()
