"""Detecção automática do tipo de documento fiscal a partir da árvore XML."""

from lxml import etree

from app.models import DocumentType
from app.parsers.xml_utils import find_descendant, find_text, local_name

NFSE_NACIONAL_MARKERS = {
    "NFSe",
    "infNFSe",
    "DPS",
    "infDPS",
}

NFSE_MARKERS = {
    "CompNfse",
    "Nfse",
    "InfNfse",
    "InfDeclaracaoPrestacaoServico",
    "DeclaracaoPrestacaoServico",
    "GerarNfseEnvio",
    "EnviarLoteRpsEnvio",
    "NFES",
    "notafiscal_lote",
    "notafiscal",
}


def detect_document_type(root: etree._Element) -> DocumentType:
    """Identifica se o XML é NF-e (mod 55), NFS-e (ABRASF) ou NFS-e Padrão Nacional."""
    root_name = local_name(root)
    ns_values = " ".join(root.nsmap.values()) if hasattr(root, "nsmap") and root.nsmap else ""

    if root_name in {"nfeProc", "NFe"} or find_descendant(root, "infNFe") is not None:
        ide = find_descendant(root, "ide")
        model = find_text(ide, "mod")
        if model == "65":
            return "desconhecido"
        return "nfe"

    if (
        "sped.fazenda.gov.br/nfse" in ns_values
        or root_name in NFSE_NACIONAL_MARKERS
        or any(find_descendant(root, marker) is not None for marker in NFSE_NACIONAL_MARKERS)
    ):
        return "nfse_nacional"

    if root_name in NFSE_MARKERS or any(
        find_descendant(root, marker) is not None for marker in NFSE_MARKERS
    ):
        return "nfse"

    return "desconhecido"
