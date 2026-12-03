"""Busca em Diários Oficiais dos Estados (DOE) e Municípios (DOM)."""

from pydantic import BaseModel


class GazetteSource(BaseModel):
    """Fonte oficial de Diário Oficial estadual ou municipal."""

    uf: str
    scope: str
    name: str
    portal_url: str
    summary: str


GAZETTE_SOURCES: list[GazetteSource] = [
    GazetteSource(
        uf="SP",
        scope="estadual",
        name="Diário Oficial do Estado de São Paulo (DOSP)",
        portal_url="https://www.doe.sp.gov.br",
        summary="Publicações da SEFAZ-SP, portarias CAT/SRE, decretos de ICMS e benefícios fiscais.",
    ),
    GazetteSource(
        uf="GO",
        scope="estadual",
        name="Diário Oficial do Estado de Goiás (DOE-GO)",
        portal_url="https://diariooficial.abc.go.gov.br",
        summary="Atos da Secretaria da Economia de Goiás, RCTE-GO e regimes especiais.",
    ),
    GazetteSource(
        uf="PR",
        scope="estadual",
        name="Diário Oficial do Paraná (DIOE-PR)",
        portal_url="https://www.documentos.dioe.pr.gov.br",
        summary="Decretos do RICMS-PR, normas de procedimento fiscal e pautas.",
    ),
    GazetteSource(
        uf="SC",
        scope="estadual",
        name="Diário Oficial de Santa Catarina (DOE-SC)",
        portal_url="https://portal.doe.sea.sc.gov.br",
        summary="Atos da SEF-SC, TTDs e atualizações do RICMS-SC.",
    ),
    GazetteSource(
        uf="MG",
        scope="estadual",
        name="Diário Oficial de Minas Gerais (IOF-MG)",
        portal_url="https://www.jornalminasgerais.mg.gov.br",
        summary="Resoluções SEF-MG, substituição tributária e benefícios.",
    ),
    GazetteSource(
        uf="RJ",
        scope="estadual",
        name="Diário Oficial do Rio de Janeiro (DOERJ)",
        portal_url="https://www.ioerj.com.br",
        summary="Resoluções SEFAZ-RJ, FECP e normas complementares.",
    ),
    GazetteSource(
        uf="RS",
        scope="estadual",
        name="Diário Oficial do Rio Grande do Sul (DOE-RS)",
        portal_url="https://www.diariooficial.rs.gov.br",
        summary="Instruções normativas da Receita Estadual-RS e RICMS-RS.",
    ),
    GazetteSource(
        uf="BA",
        scope="estadual",
        name="Diário Oficial da Bahia (DOE-BA)",
        portal_url="https://dool.egba.ba.gov.br",
        summary="Publicações SEFAZ-BA, decretos de ICMS e substituição tributária.",
    ),
    GazetteSource(
        uf="BR",
        scope="municipal",
        name="Querido Diário (Diários Oficiais Municipais)",
        portal_url="https://queridodiario.ok.org.br",
        summary="Busca unificada em Diários Oficiais de municípios brasileiros (ISS, NFS-e, alíquotas locais).",
    ),
]


def search_gazettes(uf: str = "", query: str = "") -> list[GazetteSource]:
    """Filtra fontes de diários oficiais por UF e palavra-chave."""
    uf_norm = uf.strip().upper()
    q_norm = query.strip().lower()
    results: list[GazetteSource] = []
    for item in GAZETTE_SOURCES:
        if uf_norm and item.uf not in (uf_norm, "BR"):
            continue
        if q_norm and q_norm not in item.name.lower() and q_norm not in item.summary.lower() and q_norm not in item.uf.lower():
            continue
        results.append(item)
    return results
