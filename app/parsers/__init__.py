"""Ponto de entrada dos parsers de XML fiscais."""

from lxml import etree

from app.models import ParsedInvoice
from app.parsers.detector import detect_document_type
from app.parsers.nfe import parse_nfe_xml
from app.parsers.nfse import parse_nfse_xml
from app.parsers.xml_utils import collect_namespaces, parse_xml_bytes


def parse_invoice_xml(xml_bytes: bytes, filename: str) -> tuple[etree._Element, ParsedInvoice]:
    """Faz o parse seguro de um XML e retorna a árvore bruta junto ao modelo normalizado."""
    root = parse_xml_bytes(xml_bytes)
    doc_type = detect_document_type(root)

    if doc_type == "nfe":
        return root, parse_nfe_xml(root, filename, doc_type)
    if doc_type in ("nfse", "nfse_nacional"):
        parsed = parse_nfse_xml(root, filename)
        parsed.document_type = doc_type
        return root, parsed

    return root, ParsedInvoice(
        document_type="desconhecido",
        filename=filename,
        namespaces=collect_namespaces(root),
    )
