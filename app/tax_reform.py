"""Base de Notas Técnicas da Reforma Tributária (IBS, CBS e IS)."""

from pydantic import BaseModel


class TaxReformNote(BaseModel):
    """Nota Técnica ou regra vigente da Reforma Tributária."""

    code: str
    title: str
    effective_period: str
    summary: str
    required_fields: list[str]


TAX_REFORM_NOTES: list[TaxReformNote] = [
    TaxReformNote(
        code="NT 2024.002 / NT 2025.001 (NF-e)",
        title="Adequação NF-e para IBS, CBS e Imposto Seletivo (IS)",
        effective_period="Transição 2026 (CBS 0,9% e IBS 0,1%)",
        summary=(
            "Inclui os grupos de tributação IBS/CBS nos itens e totais da NF-e, "
            "com destaque informativo em 2026 sem impacto financeiro imediato no valor total."
        ),
        required_fields=[
            "ibs_cbs_situacao_tributaria",
            "ibs_cbs_classificacao_tributaria",
            "cbs_aliquota",
            "ibs_uf_aliquota",
        ],
    ),
    TaxReformNote(
        code="Padrão Nacional NFS-e (IBS/CBS)",
        title="Grupo IBSCBS na NFS-e Nacional e SIGISS",
        effective_period="2026 em diante",
        summary=(
            "Serviços passam a informar cClassTrib, indOp, CST IBS/CBS, base de cálculo e alíquotas "
            "de CBS (0,9%) e IBS estadual/municipal (0,1% inicial)."
        ),
        required_fields=["c_classtrib", "cst", "bc_ibs_cbs", "aliq_cbs", "aliq_ibs_est"],
    ),
]
