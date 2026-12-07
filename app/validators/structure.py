"""Validadores estruturais de árvore XML e validação opcional contra schema XSD."""

from lxml import etree

from app.models import ParsedInvoice, ValidationIssue
from app.parsers.xml_utils import (
    find_all_descendants,
    find_descendant,
    find_direct_child,
    parse_xml_bytes,
)


def validate_xsd(root: etree._Element, xsd_bytes: bytes) -> list[ValidationIssue]:
    """Valida um XML contra um arquivo de schema XSD fornecido pelo usuário."""
    issues: list[ValidationIssue] = []
    try:
        xsd_doc = parse_xml_bytes(xsd_bytes)
        schema = etree.XMLSchema(xsd_doc)
    except (etree.XMLSyntaxError, etree.XMLSchemaParseError) as exc:
        issues.append(
            ValidationIssue(
                code="XSD_INVALIDO",
                severity="critico",
                category="schema",
                message=f"Não foi possível compilar o schema XSD informado: {exc}",
                location="schema.xsd",
                suggestion="Verifique se o XSD enviado é válido e contém todos os arquivos importados/incluídos.",
            )
        )
        return issues

    if not schema.validate(root):
        for error in schema.error_log:
            issues.append(
                ValidationIssue(
                    code="XSD_VIOLATION",
                    severity="critico",
                    category="schema",
                    message=error.message,
                    location=f"linha {error.line}, coluna {error.column}",
                    suggestion="Ajuste a tag ou tipo de dado conforme a especificação oficial do layout XSD.",
                )
            )
    return issues


def validate_structure(root: etree._Element, invoice: ParsedInvoice) -> list[ValidationIssue]:
    """Valida presença dos blocos estruturais obrigatórios conforme o tipo de documento."""
    issues: list[ValidationIssue] = []

    if invoice.document_type == "desconhecido":
        issues.append(
            ValidationIssue(
                code="DOCUMENTO_NAO_RECONHECIDO",
                severity="critico",
                category="estrutura",
                message="O XML não corresponde a um layout reconhecido de NF-e ou NFS-e.",
                location=root.tag,
                suggestion="Envie um XML de NF-e (nfeProc/NFe) ou NFS-e (ABRASF/Nacional/SIGISS).",
            )
        )
        return issues

    if invoice.document_type == "nfe":
        issues.extend(_validate_nfe_structure(root, invoice))
    elif invoice.document_type in ("nfse", "nfse_nacional"):
        issues.extend(_validate_nfse_structure(root, invoice))

    return issues


def _validate_nfe_structure(root: etree._Element, invoice: ParsedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    inf_nfe = find_descendant(root, "infNFe")

    if inf_nfe is None:
        issues.append(
            ValidationIssue(
                code="NFE_SEM_INFNFE",
                severity="critico",
                category="estrutura",
                message="Bloco obrigatório <infNFe> não encontrado.",
                location="/",
                suggestion="Verifique se o XML pertence a uma NF-e válida.",
            )
        )
        return issues

    if not inf_nfe.attrib.get("versao"):
        issues.append(
            ValidationIssue(
                code="NFE_SEM_VERSAO",
                severity="alerta",
                category="estrutura",
                message="Atributo 'versao' ausente em <infNFe> (esperado ex.: 4.00).",
                location="infNFe",
                suggestion="Informe o atributo versao=\"4.00\" na tag <infNFe>.",
            )
        )

    required_children = [
        ("ide", "Identificação da NF-e (<ide>)"),
        ("emit", "Dados do emitente (<emit>)"),
        ("total", "Totalizadores (<total>)"),
    ]
    if invoice.document_type == "nfe" and invoice.model != "65":
        required_children.append(("dest", "Dados do destinatário (<dest>)"))

    for tag, label in required_children:
        if find_direct_child(inf_nfe, tag) is None:
            issues.append(
                ValidationIssue(
                    code=f"NFE_FALTA_{tag.upper()}",
                    severity="critico",
                    category="estrutura",
                    message=f"Bloco obrigatório ausente: {label}.",
                    location=f"infNFe/{tag}",
                    suggestion=f"Inclua a tag <{tag}> dentro de <infNFe>.",
                )
            )

    total_node = find_direct_child(inf_nfe, "total")
    if total_node is not None and find_direct_child(total_node, "ICMSTot") is None:
        issues.append(
            ValidationIssue(
                code="NFE_FALTA_ICMSTOT",
                severity="critico",
                category="estrutura",
                message="Bloco obrigatório <ICMSTot> ausente dentro de <total>.",
                location="infNFe/total/ICMSTot",
                suggestion="Adicione os totalizadores em <total><ICMSTot>.",
            )
        )

    if not find_all_descendants(inf_nfe, "det"):
        issues.append(
            ValidationIssue(
                code="NFE_SEM_ITENS",
                severity="critico",
                category="estrutura",
                message="Nenhum item (<det>) encontrado na nota fiscal.",
                location="infNFe/det",
                suggestion="Uma NF-e deve conter ao menos um elemento <det>.",
            )
        )

    if not invoice.has_protocol:
        issues.append(
            ValidationIssue(
                code="NFE_SEM_PROTOCOLO",
                severity="alerta",
                category="estrutura",
                message="XML sem protocolo de autorização (<protNFe>) — aparenta ser XML pré-autorização ou não processado.",
                location="nfeProc/protNFe",
                suggestion="Para documento autorizado pela SEFAZ, utilize o XML completo (nfeProc com protNFe).",
            )
        )
    elif invoice.protocol_status and invoice.protocol_status != "100":
        issues.append(
            ValidationIssue(
                code="NFE_PROTOCOLO_NAO_AUTORIZADO",
                severity="alerta",
                category="estrutura",
                message=f"Status do protocolo SEFAZ (cStat) é '{invoice.protocol_status}', diferente de '100' (Autorizado).",
                location="protNFe/infProt/cStat",
                expected="100",
                actual=invoice.protocol_status,
                suggestion="Confira se a nota foi cancelada, denegada ou rejeitada na SEFAZ.",
            )
        )

    return issues


def _validate_nfse_structure(root: etree._Element, invoice: ParsedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if not invoice.emitter.cnpj and not invoice.emitter.cpf:
        issues.append(
            ValidationIssue(
                code="NFSE_PRESTADOR_SEM_DOC",
                severity="critico",
                category="estrutura",
                message="CNPJ/CPF do prestador de serviços não encontrado no XML da NFS-e.",
                location="Prestador",
                suggestion="Verifique os dados de identificação do prestador no XML.",
            )
        )

    if invoice.nfse_service is None:
        issues.append(
            ValidationIssue(
                code="NFSE_SEM_SERVICO",
                severity="critico",
                category="estrutura",
                message="Bloco de dados do serviço e valores não encontrado na NFS-e.",
                location="Servico",
                suggestion="Inclua os dados do serviço prestado e seus valores.",
            )
        )

    if not invoice.number:
        issues.append(
            ValidationIssue(
                code="NFSE_SEM_NUMERO",
                severity="alerta",
                category="identificacao",
                message="Número da NFS-e não identificado (pode se tratar de um RPS ainda não convertido).",
                location="InfNfse/Numero",
                suggestion="Confirme se o arquivo é uma NFS-e emitida ou um lote de RPS.",
            )
        )

    return issues
