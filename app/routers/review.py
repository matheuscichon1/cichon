"""Rotas de revisão de XMLs de NF-e, NFC-e e NFS-e."""

import csv
import io
import zipfile
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from lxml import etree

from app.dependencies import require_current_user
from app.models import BatchReviewReport
from app.parsers import parse_invoice_xml
from app.samples import SAMPLES
from app.storage import save_batch_report
from app.validators import review_batch
from app.validators.external_apis import lookup_cep_brasilapi, lookup_cnpj_brasilapi, lookup_municipio_ibge

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB por arquivo

router = APIRouter(prefix="/api/review", tags=["Revisão Fiscal"])


@router.post("", response_model=BatchReviewReport)
async def review_uploaded_xmls(
    files: list[UploadFile] = File(..., description="Um ou mais arquivos XML de NF-e, NFC-e ou NFS-e"),
    xsd: UploadFile | None = File(default=None, description="Arquivo XSD opcional para validação de schema"),
    user_id: int = Depends(require_current_user),
) -> BatchReviewReport:
    """Recebe XMLs via upload multipart e retorna o relatório consolidado de revisão."""
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo XML.")

    xsd_bytes: bytes | None = None
    if xsd is not None and xsd.filename:
        xsd_bytes = await xsd.read()
        if len(xsd_bytes) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo XSD excede o limite de 10 MB.")
        if not xsd_bytes.strip():
            xsd_bytes = None

    loaded_files: list[tuple[str, bytes]] = []
    for upload in files:
        content = await upload.read()
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"O arquivo '{upload.filename or 'sem_nome'}' excede o limite de 10 MB.",
            )
        fname = upload.filename or "nota.xml"
        if fname.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    for info in zf.infolist():
                        if info.is_dir() or not info.filename.lower().endswith(".xml"):
                            continue
                        if info.file_size > MAX_FILE_BYTES:
                            continue
                        loaded_files.append((info.filename, zf.read(info.filename)))
            except zipfile.BadZipFile:
                raise HTTPException(status_code=400, detail=f"Arquivo ZIP inválido: '{fname}'.")
        else:
            loaded_files.append((fname, content))

    if not loaded_files:
        raise HTTPException(status_code=400, detail="Nenhum arquivo XML válido encontrado no envio.")

    report = review_batch(loaded_files, xsd_bytes=xsd_bytes)
    parsed_invoices = {}
    for filename, content in loaded_files:
        try:
            _root, invoice = parse_invoice_xml(content, filename=filename)
            parsed_invoices[filename] = invoice
        except (etree.XMLSyntaxError, ValueError):
            continue
    save_batch_report(user_id, report, parsed_invoices=parsed_invoices)
    return report


@router.post("/sample/{sample_id}", response_model=BatchReviewReport)
def review_sample(
    sample_id: str,
    user_id: int = Depends(require_current_user),
) -> BatchReviewReport:
    """Executa a revisão usando um dos XMLs de exemplo embutidos."""
    if sample_id == "todos":
        batch = [(name, xml.encode("utf-8")) for name, xml in SAMPLES.values()]
        report = review_batch(batch)
        parsed_invoices = {
            filename: parse_invoice_xml(content, filename)[1]
            for filename, content in batch
        }
        save_batch_report(user_id, report, parsed_invoices=parsed_invoices)
        return report

    aliases = {"nfe": "nfe_erros", "nfse": "nfse_erros"}
    sample_id = aliases.get(sample_id, sample_id)
    sample = SAMPLES.get(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Exemplo não encontrado.")

    filename, xml = sample
    report = review_batch([(filename, xml.encode("utf-8"))])
    parsed_invoice = parse_invoice_xml(xml.encode("utf-8"), filename)[1]
    save_batch_report(user_id, report, parsed_invoices={filename: parsed_invoice})
    return report


@router.post("/export-csv")
def export_review_csv(
    report: BatchReviewReport,
    _user_id: int = Depends(require_current_user),
) -> Response:
    """Exporta o relatório consolidado de revisão em formato CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Arquivo", "Tipo", "Status", "Código", "Severidade", "Categoria", "Localização", "Mensagem", "Sugestão"])
    for doc in report.reports:
        if not doc.issues:
            writer.writerow([doc.filename, doc.document_type, doc.status, "", "", "", "", "Sem inconsistências", ""])
        else:
            for issue in doc.issues:
                writer.writerow([
                    doc.filename,
                    doc.document_type,
                    doc.status,
                    issue.code,
                    issue.severity,
                    issue.category,
                    issue.location or "",
                    issue.message,
                    issue.suggestion or "",
                ])
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="relatorio_revisao_fiscal.csv"'},
    )


@router.post("/tax-audit")
async def tax_audit_xml(
    file: UploadFile = File(..., description="XML de NF-e, NFC-e ou NFS-e para auditoria tributária"),
    _user_id: int = Depends(require_current_user),
):
    """Revisor Tributário: analisa carga tributária efetiva, impostos por item e alertas fiscais."""
    content = await file.read()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo excede o limite de 10 MB.")

    invoice = parse_invoice_xml(content, filename=file.filename or "nota.xml")
    total_nf = invoice.totals.v_nf or Decimal("0")
    icms = invoice.totals.v_icms or Decimal("0")
    ipi = invoice.totals.v_ipi or Decimal("0")
    pis = invoice.totals.v_pis or Decimal("0")
    cofins = invoice.totals.v_cofins or Decimal("0")
    iss = invoice.nfse_service.valor_iss if invoice.nfse_service else Decimal("0")
    total_tributos = (icms + ipi + pis + cofins + iss).quantize(Decimal("0.01"))
    carga_efetiva = ((total_tributos / total_nf) * Decimal("100")).quantize(Decimal("0.01")) if total_nf > 0 else Decimal("0.00")

    items_audit = []
    for item in invoice.items:
        v_prod = item.total_value or Decimal("0")
        item_taxes = (
            item.icms_value + item.ipi_value + item.pis_value + item.cofins_value
        ).quantize(Decimal("0.01"))
        alerts = []
        if not item.ncm or len(item.ncm.strip()) != 8:
            alerts.append("NCM ausente ou diferente de 8 dígitos")
        if not item.cfop or len(item.cfop.strip()) != 4:
            alerts.append("CFOP ausente ou inválido")
        icms_code = item.icms_cst or item.icms_csosn or ""
        if v_prod > 0 and item_taxes == 0 and icms_code not in ("40", "41", "50", "60", "102", "103", "300", "400", "500"):
            alerts.append("Item sem destaque de tributos para CST/CSOSN informado")

        items_audit.append({
            "number": item.number,
            "description": item.description,
            "ncm": item.ncm,
            "cfop": item.cfop,
            "cst_csosn": icms_code,
            "v_prod": float(v_prod),
            "tributos_item": float(item_taxes),
            "alerts": alerts,
        })

    return {
        "filename": invoice.filename,
        "document_type": invoice.document_type,
        "emitter": invoice.emitter.name if invoice.emitter else None,
        "total_nf": float(total_nf),
        "total_tributos": float(total_tributos),
        "carga_tributaria_efetiva_pct": float(carga_efetiva),
        "impostos": {
            "icms": float(icms),
            "ipi": float(ipi),
            "pis": float(pis),
            "cofins": float(cofins),
            "iss": float(iss),
        },
        "items_count": len(items_audit),
        "items": items_audit,
    }


@router.get("/validate-cnpj/{cnpj}")
def validate_cnpj_online(cnpj: str, _user_id: int = Depends(require_current_user)):
    """Consulta situação cadastral de CNPJ na BrasilAPI."""
    data = lookup_cnpj_brasilapi(cnpj)
    if data is None:
        raise HTTPException(status_code=404, detail="CNPJ não encontrado ou serviço indisponível.")
    return data


@router.get("/validate-municipio/{cmun}")
def validate_municipio_online(cmun: str, _user_id: int = Depends(require_current_user)):
    """Valida código de município (7 dígitos) na API oficial do IBGE."""
    data = lookup_municipio_ibge(cmun)
    if data is None:
        raise HTTPException(status_code=404, detail="Município não encontrado no IBGE.")
    return data


@router.get("/validate-cep/{cep}")
def validate_cep_online(cep: str, _user_id: int = Depends(require_current_user)):
    """Consulta endereço, cidade e UF de um CEP na BrasilAPI v2."""
    data = lookup_cep_brasilapi(cep)
    if data is None:
        raise HTTPException(status_code=404, detail="CEP não encontrado ou serviço indisponível.")
    return data


@router.post("/export-print")
def export_review_printable(
    report: BatchReviewReport,
    _user_id: int = Depends(require_current_user),
) -> Response:
    """Gera espelho HTML imprimível (Salvar como PDF) do relatório de revisão fiscal."""
    rows_html = []
    for doc in report.reports:
        issues_html = "".join(
            f"<li><strong>[{i.severity.upper()}] {i.code}</strong> ({i.location or '-'}): {i.message}"
            + (f"<br><em>Sugestão: {i.suggestion}</em>" if i.suggestion else "")
            + "</li>"
            for i in doc.issues
        ) or "<li>Nenhuma inconsistência encontrada.</li>"
        rows_html.append(
            f"<section style='margin-bottom:20px;border:1px solid #cbd5e1;padding:12px;border-radius:8px;'>"
            f"<h3>{doc.filename} — {doc.document_type.upper()} ({doc.status.upper()})</h3>"
            f"<ul>{issues_html}</ul></section>"
        )
    html_doc = (
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>"
        "<title>Espelho de Revisão Fiscal</title>"
        "<style>body{font-family:sans-serif;padding:24px;color:#0f172a;}</style></head>"
        f"<body><h1>Espelho de Revisão Fiscal</h1><p>Arquivos: {report.total_files} | "
        f"Aprovadas: {report.approved_count} | Rejeitadas: {report.rejected_count}</p>"
        f"{''.join(rows_html)}</body></html>"
    )
    return Response(content=html_doc, media_type="text/html; charset=utf-8")
