"""Modelos de dados normalizados e de relatório de revisão fiscal."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critico", "alerta", "info"]
DocumentType = Literal["nfe", "nfse", "nfse_nacional", "desconhecido"]
ReviewStatus = Literal["aprovada", "aprovada_com_alertas", "reprovada"]
IssueCategory = Literal["estrutura", "schema", "identificacao", "fiscal", "calculo"]


class ValidationIssue(BaseModel):
    """Representa uma inconsistência, erro ou alerta encontrado na nota."""

    code: str
    severity: Severity
    category: IssueCategory
    message: str
    location: str
    suggestion: str | None = None
    expected: str | None = None
    actual: str | None = None


class PartyInfo(BaseModel):
    """Dados resumidos de emitente/prestador ou destinatário/tomador."""

    cnpj: str | None = None
    cpf: str | None = None
    name: str | None = None
    uf: str | None = None
    ie: str | None = None
    im: str | None = None
    crt: str | None = None


class InvoiceItem(BaseModel):
    """Item normalizado de NF-e ou NFC-e."""

    number: int
    code: str | None = None
    description: str | None = None
    ncm: str | None = None
    cfop: str | None = None
    cest: str | None = None
    unit: str | None = None
    quantity: Decimal | None = None
    unit_value: Decimal | None = None
    total_value: Decimal | None = None
    discount: Decimal = Decimal("0.00")
    freight: Decimal = Decimal("0.00")
    insurance: Decimal = Decimal("0.00")
    other_expenses: Decimal = Decimal("0.00")
    icms_orig: str | None = None
    icms_cst: str | None = None
    icms_csosn: str | None = None
    cst_ibscbs: str | None = None
    c_class_trib: str | None = None
    icms_bc: Decimal = Decimal("0.00")
    icms_rate: Decimal | None = None
    icms_value: Decimal = Decimal("0.00")
    icms_st_value: Decimal = Decimal("0.00")
    icms_st_bc: Decimal = Decimal("0.00")
    icms_st_rate: Decimal | None = None
    icms_deson_value: Decimal = Decimal("0.00")
    ipi_cst: str | None = None
    ipi_value: Decimal = Decimal("0.00")
    ii_value: Decimal = Decimal("0.00")
    pis_cst: str | None = None
    pis_value: Decimal = Decimal("0.00")
    cofins_cst: str | None = None
    cofins_value: Decimal = Decimal("0.00")


class NfseService(BaseModel):
    """Valores e códigos fiscais de uma NFS-e."""

    item_lista_servico: str | None = None
    codigo_cnae: str | None = None
    codigo_tributacao_municipio: str | None = None
    discriminacao: str | None = None
    valor_servicos: Decimal | None = None
    valor_deducoes: Decimal = Decimal("0.00")
    desconto_incondicionado: Decimal = Decimal("0.00")
    desconto_condicionado: Decimal = Decimal("0.00")
    valor_pis: Decimal = Decimal("0.00")
    valor_cofins: Decimal = Decimal("0.00")
    valor_inss: Decimal = Decimal("0.00")
    valor_ir: Decimal = Decimal("0.00")
    valor_csll: Decimal = Decimal("0.00")
    outras_retencoes: Decimal = Decimal("0.00")
    iss_retido: str | None = None
    valor_iss: Decimal = Decimal("0.00")
    valor_iss_retido: Decimal = Decimal("0.00")
    aliquota: Decimal | None = None
    base_calculo: Decimal | None = None
    valor_liquido: Decimal | None = None


class TaxTotals(BaseModel):
    """Totalizadores informados no XML da nota."""

    v_bc: Decimal = Decimal("0.00")
    v_icms: Decimal = Decimal("0.00")
    v_icms_deson: Decimal = Decimal("0.00")
    v_st: Decimal = Decimal("0.00")
    v_prod: Decimal = Decimal("0.00")
    v_frete: Decimal = Decimal("0.00")
    v_seg: Decimal = Decimal("0.00")
    v_desc: Decimal = Decimal("0.00")
    v_ii: Decimal = Decimal("0.00")
    v_ipi: Decimal = Decimal("0.00")
    v_pis: Decimal = Decimal("0.00")
    v_cofins: Decimal = Decimal("0.00")
    v_outro: Decimal = Decimal("0.00")
    v_nf: Decimal = Decimal("0.00")
    v_tot_trib: Decimal = Decimal("0.00")
    v_fcpst: Decimal = Decimal("0.00")
    v_ipi_devol: Decimal = Decimal("0.00")


class ParsedInvoice(BaseModel):
    """Representação normalizada de um XML de nota fiscal."""

    document_type: DocumentType
    filename: str
    access_key: str | None = None
    number: str | None = None
    series: str | None = None
    model: str | None = None
    issue_date: str | None = None
    operation_type: str | None = None
    destination_id: str | None = None
    final_consumer: str | None = None
    environment: str | None = None
    emitter: PartyInfo = Field(default_factory=PartyInfo)
    recipient: PartyInfo = Field(default_factory=PartyInfo)
    items: list[InvoiceItem] = Field(default_factory=list)
    totals: TaxTotals = Field(default_factory=TaxTotals)
    nfse_service: NfseService | None = None
    has_protocol: bool = False
    protocol_status: str | None = None
    namespaces: list[str] = Field(default_factory=list)


class InvoiceSummary(BaseModel):
    """Resumo executivo da nota analisada para exibição e exportação."""

    document_type: DocumentType
    number: str | None = None
    series: str | None = None
    access_key: str | None = None
    issue_date: str | None = None
    emitter_name: str | None = None
    emitter_document: str | None = None
    recipient_name: str | None = None
    recipient_document: str | None = None
    items_count: int = 0
    total_value: str | None = None
    has_protocol: bool = False


class ReviewReport(BaseModel):
    """Resultado completo da revisão automática de um XML."""

    filename: str
    document_type: DocumentType
    status: ReviewStatus
    summary: InvoiceSummary
    counts: dict[str, int]
    issues: list[ValidationIssue]


class BatchReviewReport(BaseModel):
    """Resultado consolidado de revisão em lote."""

    total_files: int
    approved_count: int
    warning_count: int
    rejected_count: int
    total_issues: int
    reports: list[ReviewReport]
