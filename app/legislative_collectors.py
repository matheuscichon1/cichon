"""Coletores oficiais de normas nacionais e estaduais."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
import logging
import re
import time
from typing import Any
from urllib.parse import urljoin

import httpx
from lxml import html

from app.auth.db import get_conn
from app.legal_knowledge import (
    _extract_pdf_text,
    ingerir_legislacao_oficial,
    init_legal_schema,
    revoke_legal_devices,
)

logger = logging.getLogger("cichon.legislation")

CONFAZ_BASE_URL = "https://www.confaz.fazenda.gov.br/legislacao/convenios"
PARANA_LEGISLATION_URL = "https://www.arinternet.pr.gov.br/portalsefa/_l_downloadlegislacao2.asp?eTpDoc=0&eTpPer=5&eTpMod=1"
PARANA_RICMS_PDF = "https://www.sefanet.pr.gov.br/dados/SEFADOCUMENTOS/106201707871.pdf"
UF_CODES = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}
STATE_NAME_CODES = {
    "Acre": "AC", "Alagoas": "AL", "Amapá": "AP", "Amazonas": "AM",
    "Bahia": "BA", "Ceará": "CE", "Distrito Federal": "DF", "Espírito Santo": "ES",
    "Goiás": "GO", "Maranhão": "MA", "Mato Grosso": "MT",
    "Mato Grosso do Sul": "MS", "Minas Gerais": "MG", "Pará": "PA",
    "Paraíba": "PB", "Paraná": "PR", "Pernambuco": "PE", "Piauí": "PI",
    "Rio de Janeiro": "RJ", "Rio Grande do Norte": "RN",
    "Rio Grande do Sul": "RS", "Rondônia": "RO", "Roraima": "RR",
    "Santa Catarina": "SC", "São Paulo": "SP", "Sergipe": "SE", "Tocantins": "TO",
}
_REVOKES_ARTICLES = re.compile(
    r"\b(?:revoga(?:m)?|revogad[oa]s?)\s+"
    r"(?:(?:expressamente|integralmente)\s+)?(?:os?\s+|as?\s+)?"
    r"art(?:igo)?s?\.?\s*(\d+[º°]?(?:\s*(?:,|e|a)\s*\d+[º°]?)*)",
    re.I,
)


@dataclass(frozen=True)
class LegislativeDocument:
    metadata: dict[str, Any]
    content: str | bytes


def _clean_html_text(document: str) -> str:
    tree = html.fromstring(document)
    for node in tree.xpath("//strike|//s|//del|//script|//style"):
        node.drop_tree()
    text = "\n".join(
        line.strip()
        for line in tree.text_content().splitlines()
        if line.strip()
    )
    text = re.sub(r"\([^)]*(?:revogad[oa]|vetad[oa])[^)]*\)", "", text, flags=re.I)
    return text


def _extract_signatories(text: str) -> list[str]:
    if re.search(
        r"\b(?:todas as unidades federadas|todos os Estados e o Distrito Federal|"
        r"todos os estados da federa[cç][aã]o)\b",
        text,
        re.I,
    ):
        return ["ALL"]
    candidate_lines = [
        line for line in text.splitlines()
        if re.search(r"\b(?:Estados?|UFs|unidades federadas|signat[aá]rios)\b", line, re.I)
    ]
    codes = {
        code
        for line in candidate_lines
        for code in re.findall(r"\b[A-Z]{2}\b", line.upper())
        if code in UF_CODES
    }
    for line in candidate_lines:
        for state_name, code in sorted(
            STATE_NAME_CODES.items(), key=lambda item: len(item[0]), reverse=True
        ):
            if state_name == "Mato Grosso" and re.search(r"\bMato Grosso do Sul\b", line, re.I):
                continue
            if re.search(rf"\b{re.escape(state_name)}\b", line, re.I):
                codes.add(code)
    return sorted(codes)


def _published_date(text: str, fallback_year: int) -> str:
    match = re.search(
        r"(?:publicad[oa]|publica[cç][aã]o)[^\d]{0,40}(\d{1,2})[./-](\d{1,2})[./-](\d{4})",
        text,
        re.I,
    )
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            pass
    return date(fallback_year, 1, 1).isoformat()


def coletar_convenios_icms_confaz(
    *,
    current_year: int | None = None,
    client: httpx.Client | None = None,
    fetcher: Any | None = None,
) -> list[LegislativeDocument]:
    """Coleta convênios recentes no índice oficial e extrai ementa e signatárias."""
    year = current_year or date.today().year
    owns_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=20)
    fetch = fetcher or http.get
    documents: list[LegislativeDocument] = []
    seen_urls: set[str] = set()
    try:
        for index_year in (year - 1, year):
            index_url = f"{CONFAZ_BASE_URL}/{index_year}"
            response = fetch(index_url)
            if response is None:
                continue
            response.raise_for_status()
            tree = html.fromstring(response.text)
            links: list[tuple[str, str]] = []
            for anchor in tree.xpath("//a[@href]"):
                label = " ".join(anchor.text_content().split())
                href = urljoin(index_url, str(anchor.get("href") or ""))
                if not re.search(r"(?:CV|Conv[eê]nio\s+ICMS)\s*\d", f"{label} {href}", re.I):
                    continue
                if href in seen_urls:
                    continue
                seen_urls.add(href)
                links.append((label, href))
            links.sort(
                key=lambda item: bool(
                    re.search(r"ICMS-ST|substitui[cç][aã]o tribut[aá]ria|DIFAL|benef[ií]cio", item[0], re.I)
                ),
                reverse=True,
            )
            for label, detail_url in links[:80]:
                detail_response = fetch(detail_url)
                if detail_response is None:
                    continue
                detail_response.raise_for_status()
                content = detail_response.text
                text = _clean_html_text(content)
                number_match = re.search(
                    r"(?:Conv[eê]nio\s+ICMS\s*|CV\s*)(\d{1,4})\s*[/_-]\s*(\d{2,4})",
                    f"{label}\n{text[:3000]}\n{detail_url}",
                    re.I,
                )
                if not number_match:
                    continue
                number, short_year = number_match.groups()
                doc_year = int(short_year)
                if doc_year < 100:
                    doc_year += 2000
                title_text = next(
                    (line for line in text.splitlines() if len(line) > 20),
                    label or f"Convênio ICMS {number}/{doc_year}",
                )
                revoked = bool(re.search(
                    r"\b(?:fica|foi|est[aá])\s+revogad[oa]\s+(?:este\s+)?conv[eê]nio\b",
                    text,
                    re.I,
                ))
                published = _published_date(text, doc_year)
                metadata = {
                    "tipo": "CONVENIO_ICMS",
                    "numero": number.zfill(3),
                    "ano": doc_year,
                    "titulo": title_text[:240],
                    "esfera": "NACIONAL",
                    "data_publicacao": published,
                    "inicio_vigencia": published,
                    "status_vigencia": "REVOGADA" if revoked else "VIGENTE",
                    "url_oficial": detail_url,
                    "ufs_signatarias": _extract_signatories(text),
                    "assunto_tags": _prioritize_convenio_tags(text),
                }
                documents.append(LegislativeDocument(metadata, content))
        legacy_url = f"{CONFAZ_BASE_URL}/2018/CV142_18"
        if legacy_url not in seen_urls:
            response = fetch(legacy_url)
            if response is not None and response.is_success:
                content = response.text
                text = _clean_html_text(content)
                published = _published_date(text, 2018)
                documents.append(
                    LegislativeDocument(
                        {
                            "tipo": "CONVENIO_ICMS",
                            "numero": "142",
                            "ano": 2018,
                            "titulo": "Convênio ICMS 142/2018 — Substituição Tributária",
                            "esfera": "NACIONAL",
                            "data_publicacao": published,
                            "inicio_vigencia": published,
                            "status_vigencia": "REVOGADA"
                            if re.search(r"\b(?:fica|foi|est[aá])\s+revogad[oa]\s+(?:este\s+)?conv[eê]nio\b", text, re.I)
                            else "VIGENTE",
                            "url_oficial": legacy_url,
                            "ufs_signatarias": _extract_signatories(text),
                            "assunto_tags": _prioritize_convenio_tags(text),
                        },
                        content,
                    )
                )
    finally:
        if owns_client:
            http.close()
    return documents


def _prioritize_convenio_tags(text: str) -> list[str]:
    tags: list[str] = []
    for pattern, tag in (
        (r"substitui[cç][aã]o tribut[aá]ria|\bICMS-ST\b", "ICMS-ST"),
        (r"\bDIFAL\b|diferencial de al[ií]quotas", "DIFAL"),
        (r"benef[ií]cio[s]? fiscal", "benefícios fiscais"),
        (r"transi[cç][aã]o tribut[aá]ria|IBS|CBS", "transição tributária"),
    ):
        if re.search(pattern, text, re.I):
            tags.append(tag)
    return tags


def _revoked_ricms_articles(content: str | bytes, metadata: dict[str, Any]) -> list[str]:
    explicit = metadata.get("dispositivos_revogados")
    if explicit:
        return [str(value) for value in explicit]
    if isinstance(content, bytes):
        text = _extract_pdf_text(content) if metadata.get("formato") == "pdf" else content.decode(
            "utf-8", errors="replace"
        )
    else:
        text = content
    revoked: set[str] = set()
    for match in _REVOKES_ARTICLES.finditer(text):
        revoked.update(f"Art. {number}" for number in re.findall(r"\d+", match.group(1)))
    return sorted(revoked)


class RicmsCollectorBase(ABC):
    """Contrato dos coletores estaduais de legislação tributária."""

    def __init__(self, uf: str, *, fetcher: Any | None = None) -> None:
        self.uf = uf.strip().upper()
        if self.uf not in UF_CODES:
            raise ValueError(f"UF inválida: {uf}")
        self._fetcher = fetcher

    @abstractmethod
    def collect(self) -> list[LegislativeDocument]:
        """Retorna documentos oficiais prontos para ingestão."""


class ColetorRicmsPR(RicmsCollectorBase):
    """Coleta o RICMS consolidado e atos recentes da Receita Estadual do Paraná."""

    def collect(self) -> list[LegislativeDocument]:
        documents: list[LegislativeDocument] = []
        ricms_content = self._get(PARANA_RICMS_PDF)
        if ricms_content is not None:
            documents.append(LegislativeDocument(
                {
                    "tipo": "RICMS",
                    "numero": "7871",
                    "ano": 2017,
                    "titulo": "Regulamento do ICMS do Estado do Paraná",
                    "esfera": "ESTADUAL",
                    "uf": "PR",
                    "data_publicacao": "2017-09-29",
                    "inicio_vigencia": "2017-10-01",
                    "status_vigencia": "VIGENTE",
                    "url_oficial": PARANA_RICMS_PDF,
                    "formato": "pdf",
                    "assunto_tags": ["RICMS", "ICMS", "Paraná"],
                },
                ricms_content,
            ))
        index_content = self._get(PARANA_LEGISLATION_URL)
        if index_content is None:
            return documents
        response = index_content
        tree = html.fromstring(response)
        for row in tree.xpath("//tr"):
            cells = [" ".join(cell.text_content().split()) for cell in row.xpath("./th|./td")]
            text = " | ".join(cells)
            anchor = row.xpath(".//a[@href]")
            if not anchor:
                continue
            href = urljoin(PARANA_LEGISLATION_URL, str(anchor[0].get("href") or ""))
            label = " ".join(anchor[0].text_content().split())
            decree = re.search(r"(?:Decreto|Decr\.)\s*(?:Estadual\s*)?(?:n[º°.]?\s*)?([\d.]+)\s*/?\s*(\d{4})?", text, re.I)
            npf = re.search(r"(?:NPF|Norma de Procedimento Fiscal)\s*(?:n[º°.]?\s*)?([\d.]+)\s*/?\s*(\d{4})?", text, re.I)
            if decree:
                kind, match = "DECRETO_ESTADUAL", decree
            elif npf:
                kind, match = "INSTRUCAO_NORMATIVA", npf
            else:
                continue
            number = match.group(1).replace(".", "")
            year_value = int(match.group(2) or date.today().year)
            date_match = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", text)
            published = (
                f"{date_match.group(3)}-{date_match.group(2)}-{date_match.group(1)}"
                if date_match else f"{year_value}-01-01"
            )
            replaces = re.search(r"Substitu[ií]do por\s*:?\s*(.+)", text, re.I)
            content = self._get(href)
            if content is None:
                continue
            documents.append(
                LegislativeDocument(
                    {
                        "tipo": kind,
                        "numero": number,
                        "ano": year_value,
                        "titulo": (label or text or f"{kind} {number}/{year_value}")[:240],
                        "esfera": "ESTADUAL",
                        "uf": "PR",
                        "data_publicacao": published,
                        "inicio_vigencia": published,
                        "status_vigencia": "REVOGADA" if replaces else "VIGENTE",
                        "norma_revogadora": replaces.group(1).strip() if replaces else None,
                        "url_oficial": href,
                        "formato": "pdf" if href.lower().endswith(".pdf") else "html",
                        "assunto_tags": ["RICMS", "ICMS", "Paraná"],
                    },
                    content,
                )
            )
        return documents

    def _get(self, url: str) -> bytes | None:
        if self._fetcher is not None:
            response = self._fetcher(url)
            if response is None:
                return None
        else:
            response = httpx.get(url, timeout=30, follow_redirects=True)
        response.raise_for_status()
        return response.content


RICMS_COLLECTORS: dict[str, type[RicmsCollectorBase]] = {"PR": ColetorRicmsPR}


def active_company_ufs(user_id: int | None = None) -> list[str]:
    """Retorna as UFs atualmente configuradas nos perfis tributários."""
    with get_conn() as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='companies'"
        ).fetchone()
        if not exists:
            return []
        if user_id is None:
            rows = conn.execute(
                "SELECT DISTINCT uf FROM companies WHERE trim(uf) != ''"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT DISTINCT uf FROM companies WHERE user_id = ? AND trim(uf) != ''",
                (user_id,),
            ).fetchall()
    return sorted({str(row["uf"]).upper() for row in rows})


def run_legislative_sync(ufs: list[str] | None = None) -> dict[str, Any]:
    """Executa coleta, ingestão e log por fonte, retornando falhas sem ocultá-las."""
    targets = sorted({str(uf).upper() for uf in (ufs if ufs is not None else active_company_ufs())})
    jobs: list[tuple[str, str | None, Any]] = [
        ("CONFAZ_CONVENIOS", None, coletar_convenios_icms_confaz),
    ]
    for uf in targets:
        collector = RICMS_COLLECTORS.get(uf)
        if collector is not None:
            jobs.append(("RICMS_ESTADUAL", uf, collector(uf).collect))
    results = []
    for source, uf, collect in jobs:
        started = time.time()
        processed = changed = 0
        errors: list[str] = []
        try:
            documents = collect()
            for document in documents:
                try:
                    changed += ingerir_legislacao_oficial(
                        document.metadata, document.content
                    )["dispositivos_indexados"]
                    if document.metadata.get("tipo") == "DECRETO_ESTADUAL" and uf:
                        revoked_articles = _revoked_ricms_articles(
                            document.content, document.metadata
                        )
                        if revoked_articles:
                            decree = str(
                                document.metadata.get("titulo")
                                or f"Decreto Estadual {document.metadata['numero']}/{document.metadata['ano']}"
                            )
                            revoke_legal_devices(
                                uf,
                                revoked_articles,
                                decree,
                                str(document.metadata["inicio_vigencia"]),
                            )
                    processed += 1
                except Exception as exc:
                    errors.append(f"{document.metadata.get('titulo', 'norma')}: {exc}")
            status = "partial" if errors else "success"
        except Exception as exc:
            documents = []
            errors.append(str(exc))
            status = "failed"
        completed = time.time()
        with get_conn() as conn:
            init_legal_schema(conn)
            conn.execute(
                """
                INSERT INTO legislacao_sync_logs
                    (fonte, uf, status, started_at, completed_at, processed_count,
                     changed_count, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source, uf, status, started, completed, processed, changed,
                    "\n".join(errors)[:4000],
                ),
            )
        result = {
            "fonte": source,
            "uf": uf,
            "status": status,
            "processados": processed,
            "dispositivos_atualizados": changed,
            "erros": errors,
        }
        results.append(result)
        if errors:
            logger.warning("Legislative sync %s/%s completed with errors: %s", source, uf, errors)
    return {"results": results}
