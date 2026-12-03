"""Motor de orquestração da revisão automática de XMLs fiscais."""

from lxml import etree

from app.models import (
    BatchReviewReport,
    InvoiceSummary,
    ParsedInvoice,
    ReviewReport,
    ReviewStatus,
    ValidationIssue,
)
from app.parsers import parse_invoice_xml
from app.validators.common import format_money
from app.validators.nfe_rules import validate_nfe
from app.validators.nfse_rules import validate_nfse
from app.validators.structure import validate_structure, validate_xsd


def _determine_status(counts: dict[str, int]) -> ReviewStatus:
    if counts["critico"] > 0:
        return "reprovada"
    if counts["alerta"] > 0:
        return "aprovada_com_alertas"
    return "aprovada"


def _build_summary(invoice: ParsedInvoice) -> InvoiceSummary:
    emitter_doc = invoice.emitter.cnpj or invoice.emitter.cpf
    recipient_doc = invoice.recipient.cnpj or invoice.recipient.cpf
    return InvoiceSummary(
        document_type=invoice.document_type,
        number=invoice.number,
        series=invoice.series,
        access_key=invoice.access_key,
        issue_date=invoice.issue_date,
        emitter_name=invoice.emitter.name,
        emitter_document=emitter_doc,
        recipient_name=invoice.recipient.name,
        recipient_document=recipient_doc,
        items_count=len(invoice.items) if invoice.document_type not in ("nfse", "nfse_nacional") else (1 if invoice.nfse_service else 0),
        total_value=format_money(invoice.totals.v_nf),
        has_protocol=invoice.has_protocol,
    )


def review_invoice_xml(
    xml_bytes: bytes,
    filename: str = "nota.xml",
    xsd_bytes: bytes | None = None,
) -> ReviewReport:
    """Executa o fluxo completo de parse + validações e retorna o relatório da nota."""
    try:
        root, invoice = parse_invoice_xml(xml_bytes, filename=filename)
    except etree.XMLSyntaxError as exc:
        issue = ValidationIssue(
            code="XML_SINTAXE_INVALIDA",
            severity="critico",
            category="estrutura",
            message=f"XML malformado ou inválido: {exc}",
            location="documento",
            suggestion="Verifique se o arquivo é um XML válido e não está truncado ou corrompido.",
        )
        return ReviewReport(
            filename=filename,
            document_type="desconhecido",
            status="reprovada",
            summary=InvoiceSummary(document_type="desconhecido"),
            counts={"critico": 1, "alerta": 0, "info": 0},
            issues=[issue],
        )

    issues: list[ValidationIssue] = []
    issues.extend(validate_structure(root, invoice))

    if xsd_bytes is not None:
        issues.extend(validate_xsd(root, xsd_bytes))

    if invoice.document_type == "nfe":
        issues.extend(validate_nfe(invoice))
    elif invoice.document_type in ("nfse", "nfse_nacional"):
        issues.extend(validate_nfse(invoice))

    counts = {
        "critico": sum(1 for i in issues if i.severity == "critico"),
        "alerta": sum(1 for i in issues if i.severity == "alerta"),
        "info": sum(1 for i in issues if i.severity == "info"),
    }

    return ReviewReport(
        filename=filename,
        document_type=invoice.document_type,
        status=_determine_status(counts),
        summary=_build_summary(invoice),
        counts=counts,
        issues=issues,
    )


def review_batch(
    files: list[tuple[str, bytes]],
    xsd_bytes: bytes | None = None,
) -> BatchReviewReport:
    """Revisa múltiplos arquivos XML e consolida os resultados."""
    reports = [
        review_invoice_xml(xml_bytes=content, filename=name, xsd_bytes=xsd_bytes)
        for name, content in files
    ]
    return BatchReviewReport(
        total_files=len(reports),
        approved_count=sum(1 for r in reports if r.status == "aprovada"),
        warning_count=sum(1 for r in reports if r.status == "aprovada_com_alertas"),
        rejected_count=sum(1 for r in reports if r.status == "reprovada"),
        total_issues=sum(len(r.issues) for r in reports),
        reports=reports,
    )
