"""Utilitários seguros de leitura e navegação de XML sem dependência rígida de namespace."""

from decimal import Decimal, InvalidOperation
from typing import Iterable

from lxml import etree

SAFE_XML_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    dtd_validation=False,
    load_dtd=False,
    recover=False,
    huge_tree=False,
)


def parse_xml_bytes(xml_bytes: bytes) -> etree._Element:
    """Faz o parse seguro de bytes XML, lançando XMLSyntaxError em caso de falha."""
    return etree.fromstring(xml_bytes, parser=SAFE_XML_PARSER)


def local_name(element: etree._Element) -> str:
    """Retorna o nome local da tag XML sem o prefixo de namespace."""
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def find_direct_child(parent: etree._Element | None, name: str) -> etree._Element | None:
    """Busca o primeiro filho direto cujo nome local corresponda a `name`."""
    if parent is None:
        return None
    for child in parent:
        if isinstance(child.tag, str) and local_name(child) == name:
            return child
    return None


def find_descendant(root: etree._Element | None, *names: str) -> etree._Element | None:
    """Busca o primeiro descendente em profundidade que corresponda a qualquer um dos nomes."""
    if root is None:
        return None
    target = set(names)
    for elem in root.iter():
        if isinstance(elem.tag, str) and local_name(elem) in target:
            return elem
    return None


def find_all_descendants(root: etree._Element | None, name: str) -> list[etree._Element]:
    """Lista todos os descendentes cujo nome local seja igual a `name`."""
    if root is None:
        return []
    return [
        elem
        for elem in root.iter()
        if isinstance(elem.tag, str) and local_name(elem) == name
    ]


def find_path(root: etree._Element | None, path: Iterable[str]) -> etree._Element | None:
    """Navega por uma sequência de filhos diretos ignorando namespaces."""
    current = root
    for segment in path:
        current = find_direct_child(current, segment)
        if current is None:
            return None
    return current


def element_text(element: etree._Element | None) -> str | None:
    """Retorna o texto limpo de um elemento ou None se vazio."""
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value if value else None


def find_text(root: etree._Element | None, *names: str) -> str | None:
    """Retorna o texto do primeiro descendente encontrado entre os nomes informados."""
    for name in names:
        found = find_descendant(root, name)
        text = element_text(found)
        if text is not None:
            return text
    return None


def parse_decimal(raw: str | None, default: Decimal | None = None) -> Decimal | None:
    """Converte uma string numérica XML (ou moeda BR como 'R$ 1.234,56') em Decimal."""
    if raw is None:
        return default
    cleaned = raw.strip().replace("R$", "").replace(" ", "")
    if not cleaned:
        return default
    if "," in cleaned and "." in cleaned:
        # Formato brasileiro: 242.401,42 -> 242401.42
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return default


def find_decimal(
    root: etree._Element | None,
    *names: str,
    default: Decimal | None = None,
) -> Decimal | None:
    """Busca o texto do primeiro descendente válido e converte para Decimal."""
    raw = find_text(root, *names)
    return parse_decimal(raw, default=default)


def collect_namespaces(root: etree._Element) -> list[str]:
    """Coleta os namespaces declarados na raiz do documento."""
    return sorted({ns for ns in root.nsmap.values() if ns})
