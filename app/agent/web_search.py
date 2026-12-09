"""Motor multi-provedor de busca online e leitura segura de páginas web para o Chat-First."""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import urllib.parse
from typing import Any

import httpx
from lxml import etree, html

_STOPWORDS = {
    "a", "o", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "para", "por", "com", "sem", "sobre",
    "que", "qual", "quais", "como", "onde", "quando", "porque", "por que",
    "e", "ou", "é", "sao", "são", "me", "explique", "pesquise", "busque",
    "procure", "web", "internet", "brasil", "fiscal", "tributario", "tributário",
}

_OFFICIAL_DOMAINS = (
    "gov.br",
    "planalto.gov.br",
    "fazenda",
    "confaz",
    "receita",
    "sefaz",
    "encat",
    "bcb.gov.br",
    "lexml.gov.br",
    "camara.leg.br",
    "senado.leg.br",
    "congressonacional.leg.br",
    "nfse.gov.br",
    "sintegra.gov.br",
)

_TAX_CONSULTATION_DOMAINS = (
    "campos.focusnfe.com.br",
    "focusnfe.com.br",
    "cfc.org.br",
    "fenacon.org.br",
    "contabeis.com.br",
    "econeteditora.com.br",
    "cenofisco.com.br",
    "iob.com.br",
    "lefevre.com.br",
    "systax.com.br",
    "taxpratico.com.br",
    "portaltributario.com.br",
    "spedbrasil.com.br",
    "normaslegais.com.br",
    "tributario.com.br",
    "fiscodata.com.br",
)

_BLOCKED_DOMAINS = (
    "wikipedia.org",
    "wikimedia.org",
    "news.google.com",
    "globo.com",
    "infomoney.com.br",
    "agenciabrasil.ebc.com.br",
    "jornalcontabil.com.br",
    "uol.com.br",
    "folha.uol.com.br",
    "estadao.com.br",
    "cnnbrasil.com.br",
    "bbc.com",
    "bbc.co.uk",
    "r7.com",
    "terra.com.br",
    "ig.com.br",
    "exame.com",
    "forbes.com.br",
    "poder360.com.br",
    "metropoles.com",
    "gazetadopovo.com.br",
    "correiobraziliense.com.br",
    "youtube.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "linkedin.com",
)

_TAX_TAVILY_DOMAINS = [
    "campos.focusnfe.com.br",
    "focusnfe.com.br",
    "gov.br",
    "planalto.gov.br",
    "confaz.fazenda.gov.br",
    "lexml.gov.br",
    "cfc.org.br",
    "fenacon.org.br",
    "contabeis.com.br",
    "econeteditora.com.br",
    "cenofisco.com.br",
    "iob.com.br",
    "lefevre.com.br",
    "systax.com.br",
    "portaltributario.com.br",
    "spedbrasil.com.br",
    "normaslegais.com.br",
]

_TAX_SITE_FILTER = (
    "(site:gov.br OR site:planalto.gov.br OR site:confaz.fazenda.gov.br "
    "OR site:contabeis.com.br OR site:econeteditora.com.br "
    "OR site:cenofisco.com.br OR site:iob.com.br OR site:cfc.org.br)"
)


def _clean_ddg_href(raw_href: str) -> str:
    href = (raw_href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    if "duckduckgo.com/l/?" in href:
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        uddg = qs.get("uddg")
        if uddg and uddg[0]:
            return urllib.parse.unquote(uddg[0])
    return href


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    try:
        txt = html.fromstring(f"<div>{raw}</div>").text_content()
        return " ".join(txt.split())
    except Exception:
        return " ".join(re.sub(r"<[^>]+>", " ", raw).split())


def _extract_keywords(query: str) -> list[str]:
    tokens = re.findall(r"[a-zA-Z0-9À-ÿ]{3,}", (query or "").lower())
    return [t for t in tokens if t not in _STOPWORDS]


def _host_matches_suffix(host: str, suffix: str) -> bool:
    return host == suffix or host.endswith(f".{suffix}")


def _host_matches_official_token(host: str, token: str) -> bool:
    if "." in token:
        return _host_matches_suffix(host, token)
    return token in host.split(".")


def is_tax_consultation_url(url: str) -> bool:
    """Aceita somente URLs oficiais (.gov.br, SEFAZ, Receita, Planalto) ou portais de consulta tributária."""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if any(_host_matches_suffix(host, blocked) for blocked in _BLOCKED_DOMAINS):
        return False
    if any(_host_matches_official_token(host, dom) for dom in _OFFICIAL_DOMAINS):
        return True
    return any(_host_matches_suffix(host, dom) for dom in _TAX_CONSULTATION_DOMAINS)


def _classify_domain(url: str) -> tuple[str, int] | None:
    if not is_tax_consultation_url(url):
        return None
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if any(_host_matches_official_token(host, tag) for tag in _OFFICIAL_DOMAINS):
        return "Oficial", 4
    return "Consulta Tributária", 2


def _classify_domain_broad(url: str) -> tuple[str, int] | None:
    """Classifica qualquer URL http(s) válida não bloqueada, priorizando fontes oficiais e tributárias."""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    if any(_host_matches_suffix(host, blocked) for blocked in _BLOCKED_DOMAINS):
        return None
    if any(_host_matches_official_token(host, tag) for tag in _OFFICIAL_DOMAINS):
        return "Oficial", 4
    if any(_host_matches_suffix(host, dom) for dom in _TAX_CONSULTATION_DOMAINS):
        return "Consulta Tributária", 2
    return "Web", 1


def _relevance_score(query_tokens: list[str], title: str, snippet: str, domain_bonus: int) -> int:
    hay = f"{title} {snippet}".lower()
    if not query_tokens:
        return domain_bonus
    hits = sum(1 for t in query_tokens if t in hay)
    if hits == 0:
        return 0
    return hits * 3 + domain_bonus


def _search_tavily(query: str, limit: int = 5, *, broad: bool = True) -> list[dict[str, Any]]:
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        payload: dict[str, Any] = {
            "api_key": api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": limit * 2,
            "exclude_domains": list(_BLOCKED_DOMAINS),
        }
        if not broad:
            payload["include_domains"] = _TAX_TAVILY_DOMAINS
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                "https://api.tavily.com/search",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        out: list[dict[str, Any]] = []
        classifier = _classify_domain_broad if broad else _classify_domain
        for item in data.get("results") or []:
            href = str(item.get("url") or "")
            classified = classifier(href)
            if classified is None:
                continue
            origin, bonus = classified
            out.append(
                {
                    "title": str(item.get("title") or href),
                    "url": href,
                    "domain": urllib.parse.urlparse(href).netloc.lower(),
                    "snippet": " ".join(str(item.get("content") or "").split())[:260],
                    "official": origin,
                    "provider": "Tavily",
                    "_bonus": bonus + 2,
                }
            )
        return out
    except Exception:
        return []


def _search_serper(query: str, limit: int = 5) -> list[dict[str, Any]]:
    api_key = os.getenv("SERPER_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": query, "gl": "br", "hl": "pt-br", "num": limit},
            )
            resp.raise_for_status()
            data = resp.json()
        out: list[dict[str, Any]] = []
        for item in data.get("organic") or []:
            href = str(item.get("link") or "")
            classified = _classify_domain(href)
            if classified is None:
                continue
            origin, bonus = classified
            out.append(
                {
                    "title": str(item.get("title") or href),
                    "url": href,
                    "domain": urllib.parse.urlparse(href).netloc.lower(),
                    "snippet": " ".join(str(item.get("snippet") or "").split())[:260],
                    "official": origin,
                    "provider": "Google/Serper",
                    "_bonus": bonus + 2,
                }
            )
        return out
    except Exception:
        return []





def _search_bing_rss(query: str, limit: int = 5) -> list[dict[str, Any]]:
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=6.0,
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
        ) as client:
            resp = client.get(
                "https://www.bing.com/search",
                params={"q": query, "format": "rss", "cc": "BR", "setLang": "pt-BR"},
            )
            resp.raise_for_status()
        root = etree.fromstring(resp.content)
        out: list[dict[str, Any]] = []
        for item in root.xpath("//item")[: limit * 3]:
            title = " ".join((item.findtext("title") or "").split())
            link = (item.findtext("link") or "").strip()
            desc = _strip_html(item.findtext("description") or "")
            if not title:
                continue
            classified = _classify_domain(link)
            if classified is None:
                continue
            origin, bonus = classified
            out.append(
                {
                    "title": title,
                    "url": link,
                    "domain": urllib.parse.urlparse(link).netloc.lower(),
                    "snippet": desc[:240],
                    "official": origin,
                    "provider": "Bing Tributário",
                    "_bonus": bonus,
                }
            )
        return out
    except Exception:
        return []





def _search_ddg_html(query: str, limit: int = 4) -> list[dict[str, Any]]:
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }
    out: list[dict[str, Any]] = []
    try:
        with httpx.Client(follow_redirects=True, timeout=6.0, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
        tree = html.fromstring(resp.text)
        for node in tree.xpath("//div[contains(@class, 'result')]")[: limit * 3]:
            title_el = node.xpath(".//a[contains(@class, 'result__a')]")
            snippet_el = node.xpath(".//*[contains(@class, 'result__snippet')]")
            if not title_el:
                continue
            title = " ".join(title_el[0].text_content().split())
            href = _clean_ddg_href(title_el[0].get("href") or "")
            snippet = " ".join(snippet_el[0].text_content().split()) if snippet_el else ""
            if not title:
                continue
            classified = _classify_domain(href)
            if classified is None:
                continue
            origin, bonus = classified
            out.append(
                {
                    "title": title,
                    "url": href,
                    "domain": urllib.parse.urlparse(href).netloc.lower(),
                    "snippet": snippet[:240],
                    "official": origin,
                    "provider": "DuckDuckGo Tributário",
                    "_bonus": bonus,
                }
            )
    except Exception:
        return []
    return out


def _build_tax_query(query: str, *, fiscal_context: bool) -> tuple[str, str]:
    clean_q = " ".join((query or "").split()).strip()
    tax_q = clean_q
    if fiscal_context and not any(
        k in clean_q.lower()
        for k in ("gov.br", "sefaz", "planalto", "nf-e", "nfe", "nfs-e", "icms", "ibs", "cbs", "brasil", "tribut")
    ):
        tax_q = f"{clean_q} legislação tributária Brasil"
    scoped_q = tax_q if "site:" in tax_q.lower() else f"{tax_q} {_TAX_SITE_FILTER}"
    return tax_q, scoped_q


_FOCUS_DOCS_INDEX = (
    {
        "keywords": ("nfe", "nf-e", "notafiscal", "focus", "xml", "json", "55", "campo", "campos"),
        "title": "Documentação Focus NFe — Campos e XML da NF-e",
        "url": "https://campos.focusnfe.com.br/nfe/NotaFiscalXML.html",
        "snippet": "Referência oficial de campos, grupos XML e validações para emissão de NF-e (modelo 55) na API Focus NFe.",
    },
    {
        "keywords": ("nfse", "nfs-e", "dps", "nacional", "focus", "xml", "json", "iss", "nbs", "ibs", "cbs"),
        "title": "Documentação Focus NFe — Emissão DPS / NFS-e Nacional",
        "url": "https://campos.focusnfe.com.br/nfse_nacional/EmissaoDPSXml.html",
        "snippet": "Referência oficial de campos, DPS, ISS, NBS e IBS/CBS para emissão de NFS-e Nacional na API Focus NFe.",
    },
    {
        "keywords": ("cte", "ct-e", "cteos", "ct-e os", "67", "focus", "xml", "json", "transporte"),
        "title": "Documentação Focus NFe — Conhecimento de Transporte (CT-e / CT-e OS)",
        "url": "https://campos.focusnfe.com.br/cte_cteos/ConhecimentoTransporteXML.html",
        "snippet": "Referência oficial de campos, grupos XML e validações para CT-e e CT-e OS (modelo 67) na API Focus NFe.",
    },
    {
        "keywords": ("reforma", "tributária", "tributaria", "cff", "ibs", "cbs", "cclasstrib", "svrs", "dfe"),
        "title": "Portal DFe SVRS — CFF (Reforma Tributária / IBS e CBS)",
        "url": "https://dfe-portal.svrs.rs.gov.br/CFF",
        "snippet": "Portal oficial da SVRS com documentos, tabelas, notas técnicas e orientações sobre a Reforma Tributária (CFF, IBS, CBS, cClassTrib).",
    },
)


def _match_focus_docs(clean_q: str) -> list[dict[str, Any]]:
    lower = clean_q.lower()
    if not any(k in lower for k in ("focus", "dps", "nfse", "nfs-e", "nfe", "nf-e", "cte", "ct-e", "xml", "json", "campo", "reforma", "cff", "ibs", "cbs", "cclasstrib", "svrs")):
        return []
    out: list[dict[str, Any]] = []
    for doc in _FOCUS_DOCS_INDEX:
        hits = sum(1 for kw in doc["keywords"] if kw in lower)
        if hits >= 2 or "focus" in lower:
            classified = _classify_domain_broad(doc["url"])
            origin = classified[0] if classified else "Consulta Tributária"
            out.append(
                {
                    "title": doc["title"],
                    "url": doc["url"],
                    "domain": urllib.parse.urlparse(doc["url"]).netloc.lower(),
                    "snippet": doc["snippet"],
                    "official": origin,
                    "provider": "Portal DFe SVRS" if origin == "Oficial" else "Focus NFe Docs",
                    "_bonus": 3 + hits,
                }
            )
    return out


def search_web_sources(
    query: str,
    *,
    fiscal_context: bool = True,
    limit: int = 6,
    broad: bool = True,
    enrich_content: bool = True,
) -> list[dict[str, str]]:
    """Pesquisa online ampla (ou restrita se broad=False), priorizando fontes oficiais e tributárias."""
    clean_q = " ".join((query or "").split()).strip()
    if not clean_q:
        return []

    tavily_q, scoped_q = _build_tax_query(clean_q, fiscal_context=fiscal_context)
    primary_q = tavily_q if broad else scoped_q
    keywords = _extract_keywords(clean_q)
    candidates: list[dict[str, Any]] = []

    candidates.extend(_match_focus_docs(clean_q))

    # 1. Provedores via API key
    candidates.extend(_search_tavily(tavily_q, limit=limit, broad=broad))
    candidates.extend(_search_serper(primary_q, limit=limit))

    # 2. Busca estruturada Bing RSS
    candidates.extend(_search_bing_rss(primary_q, limit=limit))
    if not broad and len(candidates) < 2:
        candidates.extend(_search_bing_rss(tavily_q, limit=limit))

    # 3. Fallback DuckDuckGo HTML
    if len(candidates) < 3:
        candidates.extend(_search_ddg_html(primary_q, limit=limit))
    if not broad and len(candidates) < 2:
        candidates.extend(_search_ddg_html(tavily_q, limit=limit))

    dedup: dict[str, dict[str, Any]] = {}
    classifier = _classify_domain_broad if broad else _classify_domain
    for item in candidates:
        url = item["url"]
        classified = classifier(url)
        if classified is None:
            continue
        origin, domain_bonus = classified
        item.setdefault("official", origin)
        rel = _relevance_score(keywords, item["title"], item["snippet"], max(int(item.get("_bonus", 1)), domain_bonus))
        if rel <= 0:
            continue
        item["_score"] = rel
        if url not in dedup or rel > dedup[url]["_score"]:
            dedup[url] = item

    ranked = sorted(dedup.values(), key=lambda r: r["_score"], reverse=True)
    cleaned: list[dict[str, str]] = []
    for idx, item in enumerate(ranked[: max(1, min(limit, 8))]):
        item.pop("_score", None)
        item.pop("_bonus", None)
        entry = {k: str(v) for k, v in item.items()}
        if enrich_content and idx < 3:
            page = fetch_web_page_summary(entry["url"], max_chars=900)
            if page and page.get("summary"):
                entry["content"] = page["summary"]
        cleaned.append(entry)
    return cleaned


def _is_public_hostname(hostname: str) -> bool:
    if not hostname:
        return False
    lower = hostname.lower()
    if lower in {"localhost", "127.0.0.1", "::1"} or lower.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(hostname, None)
    except OSError:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def fetch_web_page_summary(url: str, max_chars: int = 2400) -> dict[str, str] | None:
    """Lê e extrai título e resumo textual de uma URL pública (com proteção anti-SSRF)."""
    clean_url = (url or "").strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in {"http", "https"} or not _is_public_hostname(parsed.hostname or ""):
        return None

    headers = {"User-Agent": "KMMSysFiscalAgent/1.0 (https://antigravity.google)"}
    try:
        with httpx.Client(follow_redirects=False, timeout=8.0, headers=headers) as client:
            resp = client.get(clean_url)
            if resp.status_code in {301, 302, 303, 307, 308}:
                loc = resp.headers.get("location") or ""
                loc_parsed = urllib.parse.urlparse(urllib.parse.urljoin(clean_url, loc))
                if loc_parsed.scheme in {"http", "https"} and _is_public_hostname(loc_parsed.hostname or ""):
                    resp = client.get(loc_parsed.geturl())
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            if "html" not in ctype and "text" not in ctype and "xml" not in ctype:
                return None
            raw_bytes = resp.content[:400_000]
        tree = html.fromstring(raw_bytes)
        for bad in tree.xpath("//script|//style|//noscript|//nav|//footer"):
            bad.drop_tree()
        title = " ".join((tree.findtext(".//title") or clean_url).split())
        paragraphs = [
            " ".join(p.text_content().split())
            for p in tree.xpath("//p|//h1|//h2|//li")
        ]
        useful = [p for p in paragraphs if len(p) >= 35]
        body_text = "\n\n".join(useful)[:max_chars]
        if not body_text:
            body_text = " ".join(tree.text_content().split())[:max_chars]
        origin, _ = _classify_domain(clean_url)
        return {
            "url": clean_url,
            "title": title[:160],
            "official": origin,
            "excerpt": body_text,
        }
    except Exception:
        return None


def fetch_brasilapi_rates() -> list[dict[str, Any]]:
    """Consulta taxas oficiais brasileiras (Selic, CDI, IPCA) na BrasilAPI."""
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get("https://brasilapi.com.br/api/taxas/v1")
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else []
    except Exception:
        return []
