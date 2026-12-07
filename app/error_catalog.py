"""Catálogo de códigos de erro fiscais (SEFAZ e validador interno) em linguagem simples."""

from functools import lru_cache
from typing import Any

from pydantic import BaseModel

from app.data.error_cavok_crossref import enrich_error_entry_with_cavok
from app.data.error_source_importer import load_official_error_entries


class ErrorCatalogEntry(BaseModel):
    """Descrição amigável de um código de erro fiscal."""

    code: str
    title: str
    severity: str
    description: str
    how_to_fix: str
    document_model: str | None = None
    source: str | None = None
    rules: list[dict[str, str]] | None = None
    cavok_crossref: dict[str, Any] | None = None


ERROR_CATALOG: dict[str, ErrorCatalogEntry] = {
    "204": ErrorCatalogEntry(
        code="204",
        title="Duplicidade de NF-e",
        severity="critico",
        description="Já existe uma nota autorizada na SEFAZ com o mesmo número, série e CNPJ.",
        how_to_fix="Incremente o número da nota fiscal ou consulte o protocolo da nota já autorizada antes de reenviar.",
    ),
    "215": ErrorCatalogEntry(
        code="215",
        title="Falha no Schema XML",
        severity="critico",
        description="O arquivo XML não segue a estrutura oficial exigida pela SEFAZ.",
        how_to_fix="Verifique campos obrigatórios vazios, tags fora de ordem ou caracteres especiais inválidos no XML.",
    ),
    "225": ErrorCatalogEntry(
        code="225",
        title="Falha no Schema XML do Lote",
        severity="critico",
        description="O lote de envio contém estrutura XML inválida.",
        how_to_fix="Valide o XML contra o arquivo XSD oficial da versão 4.00 antes de transmitir.",
    ),
    "302": ErrorCatalogEntry(
        code="302",
        title="Uso Denegado (Irregularidade Fiscal do Destinatário)",
        severity="critico",
        description="A SEFAZ bloqueou a operação porque o destinatário possui pendência cadastral.",
        how_to_fix="Confirme a situação cadastral do cliente no SINTEGRA/Receita Federal antes de emitir nova nota.",
    ),
    "539": ErrorCatalogEntry(
        code="539",
        title="Duplicidade de NF-e com diferença na Chave de Acesso",
        severity="critico",
        description="Já existe nota com o mesmo número/série, mas com outra chave de acesso.",
        how_to_fix="Não reutilize numeração já enviada; gere uma nova nota com o próximo número disponível.",
    ),
    "564": ErrorCatalogEntry(
        code="564",
        title="Total do Produto/Serviço difere do somatório dos itens",
        severity="critico",
        description="O valor total informado no grupo de totais não bate com a soma dos itens.",
        how_to_fix="Recalcule o campo vProd total somando o vProd de cada item da nota.",
    ),
    "610": ErrorCatalogEntry(
        code="610",
        title="Total da NF difere do somatório dos valores",
        severity="critico",
        description="O valor final da nota (vNF) não confere com produtos + impostos + frete - descontos.",
        how_to_fix="Revise os valores de vProd, vDesc, vFrete, vSeg, vOutro, vIPI e vST para fechar o vNF.",
    ),
    "693": ErrorCatalogEntry(
        code="693",
        title="Alíquota de ICMS interestadual incompatível",
        severity="critico",
        description="A alíquota informada não corresponde à regra entre a UF de origem e a UF de destino.",
        how_to_fix="Use 4% (importados), 7% ou 12% conforme a origem da mercadoria e os estados envolvidos.",
    ),
    "CHAVE_INVALIDA": ErrorCatalogEntry(
        code="CHAVE_INVALIDA",
        title="Chave de Acesso inválida",
        severity="critico",
        description="A chave de 44 dígitos não passou na verificação do dígito verificador (módulo 11).",
        how_to_fix="Confira se nenhum dígito foi alterado manualmente e regere a chave pelo sistema emissor.",
    ),
    "CNPJ_INVALIDO": ErrorCatalogEntry(
        code="CNPJ_INVALIDO",
        title="CNPJ inválido",
        severity="critico",
        description="O CNPJ do emitente ou destinatário possui dígitos verificadores incorretos.",
        how_to_fix="Corrija o cadastro do CNPJ removendo erros de digitação.",
    ),
    "CFOP_INCOMPATIVEL": ErrorCatalogEntry(
        code="CFOP_INCOMPATIVEL",
        title="CFOP incompatível com a operação",
        severity="critico",
        description="O código CFOP não combina com entrada/saída ou operação interna/interestadual.",
        how_to_fix="Use CFOP iniciado em 5 (interna) ou 6 (interestadual) para saídas, e 1 ou 2 para entradas.",
    ),
    "ICMS_DIVERGENTE": ErrorCatalogEntry(
        code="ICMS_DIVERGENTE",
        title="Cálculo de ICMS divergente",
        severity="critico",
        description="O valor de ICMS informado no item não corresponde à base de cálculo × alíquota.",
        how_to_fix="Recalcule vICMS = vBC × (pICMS / 100) mantendo duas casas decimais.",
    ),
    "VNF_DIVERGENTE": ErrorCatalogEntry(
        code="VNF_DIVERGENTE",
        title="Valor total da nota (vNF) divergente",
        severity="critico",
        description="O total da nota não fecha com a soma dos componentes informados.",
        how_to_fix="Confira vProd, descontos, frete, seguro, outras despesas e impostos somados ao total.",
    ),
    "ISS_DIVERGENTE": ErrorCatalogEntry(
        code="ISS_DIVERGENTE",
        title="Cálculo de ISS divergente na NFS-e",
        severity="critico",
        description="O valor do ISS não confere com a base de cálculo × alíquota informada.",
        how_to_fix="Recalcule ValorIss = BaseCalculo × Alíquota e atualize o ValorLiquidoNfse.",
        document_model="NFS-e/DPS",
    ),
}


def _normalize_document_model(document_model: str | None) -> str | None:
    normalized = (document_model or "").strip().upper().replace(" ", "")
    aliases = {
        "NFE": "NF-E",
        "MODELO55": "NF-E",
        "NFCE": "NFC-E",
        "MODELO65": "NFC-E",
        "NFSE": "NFS-E/DPS",
        "DPS": "NFS-E/DPS",
        "NFS-E": "NFS-E/DPS",
        "NFS-E/DPS": "NFS-E/DPS",
        "CTE": "CT-E",
        "CT-E": "CT-E",
        "CTEOS": "CT-E OS",
        "CTE-OS": "CT-E OS",
        "CT-EOS": "CT-E OS",
        "MODELO67": "CT-E OS",
        "NFE/NFCE": "NF-E/NFC-E",
        "NF-E/NFC-E": "NF-E/NFC-E",
    }
    return aliases.get(normalized, normalized or None)


@lru_cache(maxsize=1)
def _imported_error_entries() -> tuple[ErrorCatalogEntry, ...]:
    return tuple(
        ErrorCatalogEntry(**entry)
        for entry in load_official_error_entries().values()
    )


def _entry_matches_model(entry: ErrorCatalogEntry, document_model: str | None) -> bool:
    if document_model is None:
        return True
    entry_model = _normalize_document_model(entry.document_model)
    if entry_model is None:
        return document_model == "NF-E"
    if entry_model == "NF-E/NFC-E":
        return document_model in {"NF-E", "NFC-E"}
    return entry_model == document_model


def _enrich_static_entry(
    entry: ErrorCatalogEntry,
    imported_entries: tuple[ErrorCatalogEntry, ...],
) -> ErrorCatalogEntry:
    matches = [
        imported
        for imported in imported_entries
        if imported.code.upper() == entry.code.upper()
        and _entry_matches_model(imported, "NF-E")
    ]
    if not matches:
        if entry.cavok_crossref is None:
            enriched = enrich_error_entry_with_cavok(entry.model_dump())
            return entry.model_copy(update={"cavok_crossref": enriched["cavok_crossref"]})
        return entry
    descriptions = [entry.description]
    fixes = [entry.how_to_fix]
    sources = [entry.source] if entry.source else []
    rules = list(entry.rules or [])
    cavok_crossref = entry.cavok_crossref
    for imported in matches:
        if imported.description and imported.description not in descriptions:
            descriptions.append(imported.description)
        if imported.how_to_fix and imported.how_to_fix not in fixes:
            fixes.append(imported.how_to_fix)
        if imported.source and imported.source not in sources:
            sources.append(imported.source)
        for rule in imported.rules or []:
            if rule not in rules:
                rules.append(rule)
        if cavok_crossref is None and imported.cavok_crossref is not None:
            cavok_crossref = imported.cavok_crossref
    return entry.model_copy(
        update={
            "description": "\n".join(descriptions),
            "how_to_fix": "\n".join(fixes),
            "document_model": entry.document_model or "NF-e",
            "source": "; ".join(sources) or None,
            "rules": rules or None,
            "cavok_crossref": cavok_crossref,
        }
    )


def _dedup_entries(entries: list[ErrorCatalogEntry], imported_entries: tuple[ErrorCatalogEntry, ...]) -> list[ErrorCatalogEntry]:
    seen: set[tuple[str | None, str]] = set()
    ordered: list[ErrorCatalogEntry] = []
    for entry in entries:
        resolved = (
            _enrich_static_entry(entry, imported_entries)
            if entry.code.upper() in ERROR_CATALOG and _entry_matches_model(entry, "NF-E")
            else entry
        )
        key = (_normalize_document_model(resolved.document_model), resolved.code.upper())
        if key in seen:
            continue
        seen.add(key)
        ordered.append(resolved)
    return ordered


_MODEL_SORT_ORDER = {
    "NF-E": 0,
    "NFC-E": 1,
    "NF-E/NFC-E": 2,
    "CT-E OS": 3,
    "NFS-E/DPS": 4,
}


def lookup_error_candidates(
    query: str,
    document_model: str | None = None,
    *,
    limit: int = 6,
) -> list[ErrorCatalogEntry]:
    """Retorna todas as entradas candidatas (multi-modelo quando aplicável)."""
    normalized = query.strip().upper()
    if not normalized:
        return []
    normalized_model = _normalize_document_model(document_model)
    imported_entries = _imported_error_entries()

    if normalized_model:
        single = lookup_error_code(query, document_model)
        return [single] if single else []

    exact: list[ErrorCatalogEntry] = []
    curated = ERROR_CATALOG.get(normalized)
    if curated:
        exact.append(curated)
    exact.extend(entry for entry in imported_entries if entry.code.upper() == normalized)
    if exact:
        deduped = _dedup_entries(exact, imported_entries)
        deduped.sort(key=lambda e: (_MODEL_SORT_ORDER.get(_normalize_document_model(e.document_model) or "", 99), e.code))
        return deduped[:limit]

    entries = [*ERROR_CATALOG.values(), *imported_entries]
    partial = [
        entry
        for entry in entries
        if normalized in entry.code.upper() or normalized in entry.title.upper()
    ]
    deduped = _dedup_entries(partial, imported_entries)
    deduped.sort(key=lambda e: (_MODEL_SORT_ORDER.get(_normalize_document_model(e.document_model) or "", 99), e.code))
    return deduped[:limit]


def lookup_error_code(query: str, document_model: str | None = None) -> ErrorCatalogEntry | None:
    """Busca erros considerando o modelo documental quando ele for informado."""
    normalized = query.strip().upper()
    if not normalized:
        return None
    normalized_model = _normalize_document_model(document_model)
    imported_entries = _imported_error_entries()
    curated = ERROR_CATALOG.get(normalized)
    if curated and (not normalized_model or _entry_matches_model(curated, normalized_model)):
        return _enrich_static_entry(curated, imported_entries)

    exact_matches = [entry for entry in imported_entries if entry.code.upper() == normalized]
    if exact_matches:
        if normalized_model:
            exact_matches = [entry for entry in exact_matches if _entry_matches_model(entry, normalized_model)]
            exact_matches.sort(
                key=lambda entry: _normalize_document_model(entry.document_model) != normalized_model
            )
            return exact_matches[0] if exact_matches else None
        models = {_normalize_document_model(entry.document_model) for entry in exact_matches}
        return exact_matches[0] if len(models) == 1 else None

    entries = [*ERROR_CATALOG.values(), *imported_entries]
    matches = []
    for entry in entries:
        if not _entry_matches_model(entry, normalized_model):
            continue
        if normalized in entry.code.upper() or normalized in entry.title.upper():
            matches.append(entry)
    if normalized_model or len({_normalize_document_model(entry.document_model) for entry in matches}) <= 1:
        return matches[0] if matches else None
    return None
