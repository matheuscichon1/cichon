"""Base de conhecimento do revisor tributário por Unidade Federativa (UF)."""

from pydantic import BaseModel


class UfTaxRule(BaseModel):
    """Resumo da legislação tributária estadual vigente para entendimento do cliente."""

    uf: str
    state_name: str
    icms_internal_rate: str
    icms_interstate: str
    difal_note: str
    client_explanation: str
    official_portal: str


_RAW_UFS: list[tuple[str, str, str, str]] = [
    ("AC", "Acre", "19%", "https://sefaznet.ac.gov.br"),
    ("AL", "Alagoas", "19% (+1% FECOEP em itens específicos)", "https://www.sefaz.al.gov.br"),
    ("AP", "Amapá", "18%", "https://www.sefaz.ap.gov.br"),
    ("AM", "Amazonas", "20%", "https://www.sefaz.am.gov.br"),
    ("BA", "Bahia", "20,5%", "https://www.sefaz.ba.gov.br"),
    ("CE", "Ceará", "20%", "https://www.sefaz.ce.gov.br"),
    ("DF", "Distrito Federal", "20%", "https://www.receita.fazenda.df.gov.br"),
    ("ES", "Espírito Santo", "17%", "https://sefaz.es.gov.br"),
    ("GO", "Goiás", "19%", "https://www.economia.go.gov.br"),
    ("MA", "Maranhão", "22%", "https://sistemas1.sefaz.ma.gov.br"),
    ("MT", "Mato Grosso", "17%", "https://www5.sefaz.mt.gov.br"),
    ("MS", "Mato Grosso do Sul", "17%", "https://www.sefaz.ms.gov.br"),
    ("MG", "Minas Gerais", "18%", "https://www.fazenda.mg.gov.br"),
    ("PA", "Pará", "19%", "https://www.sefa.pa.gov.br"),
    ("PB", "Paraíba", "20%", "https://www.sefaz.pb.gov.br"),
    ("PR", "Paraná", "19,5%", "https://www.fazenda.pr.gov.br"),
    ("PE", "Pernambuco", "20,5%", "https://www.sefaz.pe.gov.br"),
    ("PI", "Piauí", "21%", "https://portal.sefaz.pi.gov.br"),
    ("RJ", "Rio de Janeiro", "20% (+2% FECP = 22% padrão)", "https://www.fazenda.rj.gov.br"),
    ("RN", "Rio Grande do Norte", "18%", "https://www.set.rn.gov.br"),
    ("RS", "Rio Grande do Sul", "17%", "https://receita.fazenda.rs.gov.br"),
    ("RO", "Rondônia", "19,5%", "https://www.sefin.ro.gov.br"),
    ("RR", "Roraima", "20%", "https://www.sefaz.rr.gov.br"),
    ("SC", "Santa Catarina", "17%", "https://www.sef.sc.gov.br"),
    ("SP", "São Paulo", "18%", "https://portal.fazenda.sp.gov.br"),
    ("SE", "Sergipe", "19%", "https://www.sefaz.se.gov.br"),
    ("TO", "Tocantins", "20%", "https://www.to.gov.br/sefaz"),
]

UF_TAX_RULES: dict[str, UfTaxRule] = {
    uf: UfTaxRule(
        uf=uf,
        state_name=name,
        icms_internal_rate=rate,
        icms_interstate="7% (N/NE/CO/ES a partir de S/SE) ou 12% (demais casos) e 4% (importados).",
        difal_note=(
            f"Em vendas interestaduais para consumidor final não contribuinte em {uf}, "
            f"aplica-se o DIFAL considerando a alíquota interna vigente ({rate})."
        ),
        client_explanation=(
            f"Para operações internas em {name} ({uf}), a alíquota modal de ICMS é {rate}. "
            "Se a nota for de serviço (NFS-e), incide o ISS municipal (2% a 5%, conforme LC 116/2003 e Padrão Nacional)."
        ),
        official_portal=portal,
    )
    for uf, name, rate, portal in _RAW_UFS
}


def get_uf_tax_rule(uf: str) -> UfTaxRule | None:
    """Retorna a regra tributária vigente para a UF informada."""
    return UF_TAX_RULES.get(uf.strip().upper())


def list_uf_tax_rules() -> list[UfTaxRule]:
    """Lista todas as UFs cadastradas em ordem alfabética."""
    return [UF_TAX_RULES[k] for k in sorted(UF_TAX_RULES.keys())]
