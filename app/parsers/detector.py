"""Detecção automática do tipo de documento fiscal a partir da árvore XML."""

from lxml import etree

from app.models import DocumentType
from app.parsers.xml_utils import find_descendant, find_text, local_name

NFSE_MARKERS = {
    "CompNfse",
    "Nfse",
    "InfNfse",
    "NFSe",
    "infNFSe",
    "InfDeclaracaoPrestacaoServico",
    "DeclaracaoPrestacaoServico",
    "GerarNfseEnvio",
    "EnviarLoteRpsEnvio",
}


def detect_document_type(root: etree._Element) -> DocumentType:
    """Identifica se o XML é NF-e (mod 55), NFC-e (mod 65) ou NFS-e."""
    root_name = local_name(root)

    if root_name in {"nfeProc", "NFe"} or find_descendant(root, "infNFe") is not None:
        ide = find_descendant(root, "ide")
        model = find_text(ide, "mod")
        if model == "65":
            return "nfce"
        return "nfe"

    if root_name in NFSE_MARKERS or any(
        find_descendant(root, marker) is not None for marker in NFSE_MARKERS
    ):
        return "nfse"

    return "desconhecido"
