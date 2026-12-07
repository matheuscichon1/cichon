"""Validadores fiscais, cadastrais e matemáticos para NF-e (55) e NFC-e (65)."""

from decimal import Decimal
import re

from app.models import InvoiceItem, ParsedInvoice, PartyInfo, ValidationIssue
from app.validators.common import (
    UF_IBGE_CODES,
    VALID_ICMS_CSOSN,
    VALID_ICMS_CST,
    VALID_IPI_CST,
    VALID_ORIG,
    VALID_PIS_COFINS_CST,
    VALID_UFS,
    calculate_nfe_key_dv,
    digits_only,
    format_money,
    is_valid_cnpj,
    is_valid_cpf,
    quantize_money,
    values_differ,
)

ZERO = Decimal("0.00")


def validate_nfe(invoice: ParsedInvoice) -> list[ValidationIssue]:
    """Executa o conjunto completo de validações de NF-e e NFC-e."""
    issues: list[ValidationIssue] = []
    issues.extend(_validate_identification_and_key(invoice))
    issues.extend(_validate_party(invoice.emitter, role="emitente", location="infNFe/emit", required=True))
    issues.extend(
        _validate_party(
            invoice.recipient,
            role="destinatário",
            location="infNFe/dest",
            required=(invoice.document_type == "nfe" and invoice.model != "65"),
        )
    )
    for item in invoice.items:
        issues.extend(_validate_item(item, invoice))
    issues.extend(_validate_totals(invoice))
    return issues


def _validate_identification_and_key(invoice: ParsedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if invoice.environment == "2":
        issues.append(
            ValidationIssue(
                code="NFE_AMBIENTE_HOMOLOGACAO",
                severity="info",
                category="identificacao",
                message="Nota emitida em ambiente de homologação (tpAmb = 2), sem validade jurídica.",
                location="infNFe/ide/tpAmb",
                expected="1 (Produção) para documentos com validade fiscal",
                actual="2 (Homologação)",
                suggestion="Altere <tpAmb> para 1 antes de transmitir em ambiente de produção.",
            )
        )

    if not invoice.number:
        issues.append(
            ValidationIssue(
                code="NFE_NUMERO_AUSENTE",
                severity="critico",
                category="identificacao",
                message="Número da nota fiscal (<nNF>) não informado.",
                location="infNFe/ide/nNF",
                suggestion="Informe o número da nota em <ide><nNF>.",
            )
        )

    key = invoice.access_key
    if not key:
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_AUSENTE",
                severity="critico",
                category="identificacao",
                message="Chave de acesso da NF-e não encontrada (atributo Id em <infNFe> ou <chNFe>).",
                location="infNFe[@Id]",
                suggestion="Inclua Id=\"NFe<44_digitos>\" no elemento <infNFe>.",
            )
        )
        return issues

    if not re.fullmatch(r"\d{44}", key):
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_FORMATO_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"Chave de acesso inválida: esperado 44 dígitos numéricos, encontrado '{key}' ({len(key)} caracteres).",
                location="infNFe[@Id]",
                expected="44 dígitos numéricos",
                actual=key,
                suggestion="Corrija a chave de acesso para exatamente 44 dígitos numéricos.",
            )
        )
        return issues

    expected_dv = calculate_nfe_key_dv(key[:43])
    if key[43] != expected_dv:
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DV_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"Dígito verificador da chave de acesso inválido: esperado '{expected_dv}', encontrado '{key[43]}'.",
                location="infNFe[@Id]",
                expected=expected_dv,
                actual=key[43],
                suggestion="Recalcule o dígito verificador (módulo 11) da chave de acesso.",
            )
        )

    # Consistência entre os segmentos da chave e os campos de <ide>/<emit>
    c_uf = key[0:2]
    if c_uf not in UF_IBGE_CODES:
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_UF_INVALIDA",
                severity="critico",
                category="identificacao",
                message=f"Código de UF '{c_uf}' na chave de acesso não corresponde a uma UF válida do IBGE.",
                location="infNFe[@Id]",
                actual=c_uf,
            )
        )
    elif invoice.emitter.uf and UF_IBGE_CODES[c_uf] != invoice.emitter.uf.upper():
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DIVERGE_UF",
                severity="critico",
                category="identificacao",
                message=(
                    f"UF da chave de acesso ({UF_IBGE_CODES[c_uf]}) diverge da UF do emitente "
                    f"({invoice.emitter.uf})."
                ),
                location="infNFe[@Id]",
                expected=UF_IBGE_CODES[c_uf],
                actual=invoice.emitter.uf,
            )
        )

    emit_cnpj = digits_only(invoice.emitter.cnpj)
    if emit_cnpj and key[6:20] != emit_cnpj.zfill(14):
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DIVERGE_CNPJ",
                severity="critico",
                category="identificacao",
                message="CNPJ embutido na chave de acesso diverge do CNPJ do emitente (<emit><CNPJ>).",
                location="infNFe[@Id]",
                expected=emit_cnpj.zfill(14),
                actual=key[6:20],
                suggestion="Verifique se a chave de acesso pertence realmente a este emitente.",
            )
        )

    if invoice.model and key[20:22] != invoice.model.zfill(2):
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DIVERGE_MODELO",
                severity="critico",
                category="identificacao",
                message=f"Modelo na chave ({key[20:22]}) diverge de <ide><mod> ({invoice.model}).",
                location="infNFe/ide/mod",
                expected=key[20:22],
                actual=invoice.model,
            )
        )

    if invoice.series and key[22:25] != invoice.series.zfill(3):
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DIVERGE_SERIE",
                severity="critico",
                category="identificacao",
                message=f"Série na chave ({key[22:25]}) diverge de <ide><serie> ({invoice.series}).",
                location="infNFe/ide/serie",
                expected=key[22:25],
                actual=invoice.series.zfill(3),
            )
        )

    if invoice.number and key[25:34] != invoice.number.zfill(9):
        issues.append(
            ValidationIssue(
                code="NFE_CHAVE_DIVERGE_NUMERO",
                severity="critico",
                category="identificacao",
                message=f"Número na chave ({key[25:34]}) diverge de <ide><nNF> ({invoice.number}).",
                location="infNFe/ide/nNF",
                expected=key[25:34],
                actual=invoice.number.zfill(9),
            )
        )

    return issues


def _validate_party(
    party: PartyInfo,
    role: str,
    location: str,
    required: bool,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if party.cnpj:
        if not is_valid_cnpj(party.cnpj):
            issues.append(
                ValidationIssue(
                    code=f"CNPJ_{role.upper()}_INVALIDO",
                    severity="critico",
                    category="identificacao",
                    message=f"CNPJ do {role} inválido: '{party.cnpj}'.",
                    location=f"{location}/CNPJ",
                    actual=party.cnpj,
                    suggestion=f"Corrija os dígitos do CNPJ do {role}.",
                )
            )
    elif party.cpf:
        if not is_valid_cpf(party.cpf):
            issues.append(
                ValidationIssue(
                    code=f"CPF_{role.upper()}_INVALIDO",
                    severity="critico",
                    category="identificacao",
                    message=f"CPF do {role} inválido: '{party.cpf}'.",
                    location=f"{location}/CPF",
                    actual=party.cpf,
                    suggestion=f"Corrija os dígitos do CPF do {role}.",
                )
            )
    elif required:
        issues.append(
            ValidationIssue(
                code=f"DOC_{role.upper()}_AUSENTE",
                severity="critico",
                category="identificacao",
                message=f"CNPJ ou CPF do {role} não informado.",
                location=location,
                suggestion=f"Informe <CNPJ> ou <CPF> dentro de <{location.split('/')[-1]}>.",
            )
        )

    if party.uf and party.uf.upper() not in VALID_UFS:
        issues.append(
            ValidationIssue(
                code=f"UF_{role.upper()}_INVALIDA",
                severity="critico",
                category="identificacao",
                message=f"UF do {role} inválida: '{party.uf}'.",
                location=f"{location}/UF",
                actual=party.uf,
            )
        )

    if party.ie:
        ie_digits = digits_only(party.ie)
        if party.ie.upper() != "ISENTO" and (len(ie_digits) < 2 or len(ie_digits) > 14):
            issues.append(
                ValidationIssue(
                    code=f"IE_{role.upper()}_FORMATO_INVALIDO",
                    severity="alerta",
                    category="identificacao",
                    message=f"Inscrição Estadual do {role} parece inválida: '{party.ie}'.",
                    location=f"{location}/IE",
                    actual=party.ie,
                    suggestion="Confira o número da Inscrição Estadual ou use 'ISENTO' quando aplicável.",
                )
            )

    return issues


def _validate_item(item: InvoiceItem, invoice: ParsedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    loc = f"infNFe/det[@nItem='{item.number}']"

    # NCM
    if not item.ncm:
        issues.append(
            ValidationIssue(
                code="ITEM_NCM_AUSENTE",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number} ({item.description or 'sem descrição'}) sem código NCM.",
                location=f"{loc}/prod/NCM",
                suggestion="Informe o código NCM com 8 dígitos (ou '00' quando aplicável a serviço).",
            )
        )
    elif not re.fullmatch(r"(\d{8}|00)", item.ncm):
        issues.append(
            ValidationIssue(
                code="ITEM_NCM_FORMATO_INVALIDO",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: NCM '{item.ncm}' em formato inválido (esperado 8 dígitos numéricos).",
                location=f"{loc}/prod/NCM",
                expected="8 dígitos numéricos",
                actual=item.ncm,
                suggestion="Consulte a tabela TIPI/NCM vigente e informe os 8 dígitos sem pontuação.",
            )
        )
    elif item.ncm == "00000000":
        issues.append(
            ValidationIssue(
                code="ITEM_NCM_GENERICO",
                severity="alerta",
                category="fiscal",
                message=f"Item {item.number} utiliza NCM genérico '00000000'.",
                location=f"{loc}/prod/NCM",
                suggestion="Verifique se há um NCM específico aplicável ao produto.",
            )
        )

    # CEST
    if item.cest and not re.fullmatch(r"\d{7}", item.cest):
        issues.append(
            ValidationIssue(
                code="ITEM_CEST_FORMATO_INVALIDO",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CEST '{item.cest}' inválido (esperado 7 dígitos numéricos).",
                location=f"{loc}/prod/CEST",
                expected="7 dígitos numéricos",
                actual=item.cest,
            )
        )

    # CFOP
    issues.extend(_validate_item_cfop(item, invoice, loc))

    # ICMS / CRT / CST / CSOSN
    issues.extend(_validate_item_icms(item, invoice, loc))

    # PIS / COFINS / IPI CSTs
    for tax_name, cst, valid_set in (
        ("PIS", item.pis_cst, VALID_PIS_COFINS_CST),
        ("COFINS", item.cofins_cst, VALID_PIS_COFINS_CST),
        ("IPI", item.ipi_cst, VALID_IPI_CST),
    ):
        if cst is not None and cst not in valid_set:
            issues.append(
                ValidationIssue(
                    code=f"ITEM_{tax_name}_CST_INVALIDO",
                    severity="critico",
                    category="fiscal",
                    message=f"Item {item.number}: CST de {tax_name} '{cst}' não é válido.",
                    location=f"{loc}/imposto/{tax_name}/CST",
                    actual=cst,
                )
            )

    # Cálculos do produto: qCom * vUnCom == vProd
    if item.quantity is None or item.quantity <= ZERO:
        issues.append(
            ValidationIssue(
                code="ITEM_QUANTIDADE_INVALIDA",
                severity="critico",
                category="calculo",
                message=f"Item {item.number}: quantidade comercial (<qCom>) ausente ou menor/igual a zero.",
                location=f"{loc}/prod/qCom",
            )
        )
    if item.unit_value is None or item.unit_value < ZERO:
        issues.append(
            ValidationIssue(
                code="ITEM_VALOR_UNIT_INVALIDO",
                severity="critico",
                category="calculo",
                message=f"Item {item.number}: valor unitário (<vUnCom>) ausente ou negativo.",
                location=f"{loc}/prod/vUnCom",
            )
        )
    if item.total_value is None or item.total_value < ZERO:
        issues.append(
            ValidationIssue(
                code="ITEM_VPROD_INVALIDO",
                severity="critico",
                category="calculo",
                message=f"Item {item.number}: valor total do produto (<vProd>) ausente ou negativo.",
                location=f"{loc}/prod/vProd",
            )
        )
    elif item.quantity is not None and item.unit_value is not None:
        expected_vprod = quantize_money(item.quantity * item.unit_value)
        if values_differ(item.total_value, expected_vprod):
            issues.append(
                ValidationIssue(
                    code="ITEM_CALC_VPROD_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Item {item.number}: vProd ({format_money(item.total_value)}) diverge de "
                        f"qCom × vUnCom ({format_money(expected_vprod)})."
                    ),
                    location=f"{loc}/prod/vProd",
                    expected=format_money(expected_vprod),
                    actual=format_money(item.total_value),
                    suggestion="Recalcule vProd = qCom × vUnCom com arredondamento para 2 casas.",
                )
            )

    # Cálculo ICMS item: vBC * (pICMS / 100) == vICMS
    if item.icms_bc > ZERO and item.icms_rate is not None:
        expected_icms = quantize_money(item.icms_bc * (item.icms_rate / Decimal("100")))
        if values_differ(item.icms_value, expected_icms):
            issues.append(
                ValidationIssue(
                    code="ITEM_CALC_ICMS_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Item {item.number}: vICMS ({format_money(item.icms_value)}) diverge de "
                        f"vBC × pICMS ({format_money(expected_icms)})."
                    ),
                    location=f"{loc}/imposto/ICMS/vICMS",
                    expected=format_money(expected_icms),
                    actual=format_money(item.icms_value),
                    suggestion="Confira a base de cálculo, alíquota e eventual redução de base do ICMS.",
                )
            )

    if (
        item.icms_st_bc > ZERO
        and item.icms_st_rate is not None
        and item.icms_cst in {"10", "70", "90"}
    ):
        expected_st = quantize_money(item.icms_st_bc * (item.icms_st_rate / Decimal("100")))
        if values_differ(item.icms_st_value, expected_st):
            issues.append(
                ValidationIssue(
                    code="ITEM_CALC_ICMS_ST_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Item {item.number}: vICMSST ({format_money(item.icms_st_value)}) diverge de "
                        f"vBCST × pICMSST ({format_money(expected_st)})."
                    ),
                    location=f"{loc}/imposto/ICMS/vICMSST",
                    expected=format_money(expected_st),
                    actual=format_money(item.icms_st_value),
                    suggestion="Confira MVA, ajuste, base de substituição tributária e alíquota de ST.",
                )
            )

    return issues


def _validate_item_cfop(
    item: InvoiceItem,
    invoice: ParsedInvoice,
    loc: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    cfop = item.cfop

    if not cfop:
        issues.append(
            ValidationIssue(
                code="ITEM_CFOP_AUSENTE",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CFOP não informado.",
                location=f"{loc}/prod/CFOP",
                suggestion="Informe um CFOP válido de 4 dígitos.",
            )
        )
        return issues

    if not re.fullmatch(r"[123567]\d{3}", cfop):
        issues.append(
            ValidationIssue(
                code="ITEM_CFOP_FORMATO_INVALIDO",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CFOP '{cfop}' inválido (deve ter 4 dígitos iniciando com 1, 2, 3, 5, 6 ou 7).",
                location=f"{loc}/prod/CFOP",
                actual=cfop,
            )
        )
        return issues

    prefix = cfop[0]

    # Coerência com tipo de operação: 0=Entrada (1,2,3) / 1=Saída (5,6,7)
    if invoice.operation_type == "0" and prefix not in {"1", "2", "3"}:
        issues.append(
            ValidationIssue(
                code="ITEM_CFOP_INCOMPATIVEL_TPNF",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CFOP '{cfop}' de saída usado em nota de entrada (tpNF = 0).",
                location=f"{loc}/prod/CFOP",
                expected="CFOP iniciando com 1, 2 ou 3",
                actual=cfop,
            )
        )
    elif invoice.operation_type == "1" and prefix not in {"5", "6", "7"}:
        issues.append(
            ValidationIssue(
                code="ITEM_CFOP_INCOMPATIVEL_TPNF",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CFOP '{cfop}' de entrada usado em nota de saída (tpNF = 1).",
                location=f"{loc}/prod/CFOP",
                expected="CFOP iniciando com 5, 6 ou 7",
                actual=cfop,
            )
        )

    # Coerência com idDest: 1=Interna (1/5), 2=Interestadual (2/6), 3=Exterior (3/7)
    dest_prefixes = {"1": {"1", "5"}, "2": {"2", "6"}, "3": {"3", "7"}}
    if invoice.destination_id in dest_prefixes and prefix not in dest_prefixes[invoice.destination_id]:
        issues.append(
            ValidationIssue(
                code="ITEM_CFOP_INCOMPATIVEL_IDDEST",
                severity="critico",
                category="fiscal",
                message=(
                    f"Item {item.number}: CFOP '{cfop}' incompatível com identificador de destino "
                    f"(idDest = {invoice.destination_id})."
                ),
                location=f"{loc}/prod/CFOP",
                actual=cfop,
                suggestion="Alinhe o primeiro dígito do CFOP com o destino da operação (1/5 interna, 2/6 interestadual, 3/7 exterior).",
            )
        )

    # Coerência com UF emitente vs UF destinatário
    emit_uf = invoice.emitter.uf.upper() if invoice.emitter.uf else None
    dest_uf = invoice.recipient.uf.upper() if invoice.recipient.uf else None
    if emit_uf and dest_uf:
        if dest_uf == "EX" and prefix not in {"3", "7"}:
            issues.append(
                ValidationIssue(
                    code="ITEM_CFOP_EXTERIOR_DIVERGENTE",
                    severity="critico",
                    category="fiscal",
                    message=f"Item {item.number}: operação com exterior (UF=EX) exige CFOP iniciado em 3 ou 7 (encontrado '{cfop}').",
                    location=f"{loc}/prod/CFOP",
                    actual=cfop,
                )
            )
        elif emit_uf == dest_uf and dest_uf != "EX" and prefix not in {"1", "5"}:
            issues.append(
                ValidationIssue(
                    code="ITEM_CFOP_INTERNA_DIVERGENTE",
                    severity="alerta",
                    category="fiscal",
                    message=(
                        f"Item {item.number}: emitente e destinatário estão na mesma UF ({emit_uf}), "
                        f"mas o CFOP '{cfop}' indica operação interestadual/exterior."
                    ),
                    location=f"{loc}/prod/CFOP",
                    actual=cfop,
                    suggestion="Confirme se a operação é presencial/interna (CFOP 1xxx/5xxx) ou exceção específica.",
                )
            )
        elif emit_uf != dest_uf and dest_uf != "EX" and prefix not in {"2", "6"}:
            issues.append(
                ValidationIssue(
                    code="ITEM_CFOP_INTERESTADUAL_DIVERGENTE",
                    severity="critico",
                    category="fiscal",
                    message=(
                        f"Item {item.number}: emitente ({emit_uf}) e destinatário ({dest_uf}) são de UFs diferentes, "
                        f"mas o CFOP '{cfop}' não é interestadual (2xxx/6xxx)."
                    ),
                    location=f"{loc}/prod/CFOP",
                    actual=cfop,
                )
            )

    return issues


def _validate_item_icms(
    item: InvoiceItem,
    invoice: ParsedInvoice,
    loc: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if item.icms_orig is not None and item.icms_orig not in VALID_ORIG:
        issues.append(
            ValidationIssue(
                code="ITEM_ICMS_ORIGEM_INVALIDA",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: origem da mercadoria ('{item.icms_orig}') deve estar entre 0 e 8.",
                location=f"{loc}/imposto/ICMS/orig",
                actual=item.icms_orig,
            )
        )

    if item.icms_cst is None and item.icms_csosn is None:
        issues.append(
            ValidationIssue(
                code="ITEM_ICMS_CST_AUSENTE",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: grupo de ICMS sem CST nem CSOSN informado.",
                location=f"{loc}/imposto/ICMS",
            )
        )
        return issues

    if item.icms_cst is not None and item.icms_cst not in VALID_ICMS_CST:
        issues.append(
            ValidationIssue(
                code="ITEM_ICMS_CST_INVALIDO",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CST de ICMS '{item.icms_cst}' inválido.",
                location=f"{loc}/imposto/ICMS/CST",
                actual=item.icms_cst,
            )
        )

    if item.icms_csosn is not None and item.icms_csosn not in VALID_ICMS_CSOSN:
        issues.append(
            ValidationIssue(
                code="ITEM_ICMS_CSOSN_INVALIDO",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: CSOSN '{item.icms_csosn}' inválido.",
                location=f"{loc}/imposto/ICMS/CSOSN",
                actual=item.icms_csosn,
            )
        )

    crt = invoice.emitter.crt
    if crt == "1" and item.icms_cst is not None and item.icms_csosn is None:
        issues.append(
            ValidationIssue(
                code="ITEM_CRT_SIMPLES_COM_CST",
                severity="alerta",
                category="fiscal",
                message=f"Item {item.number}: emitente no Simples Nacional (CRT=1) usando CST '{item.icms_cst}' em vez de CSOSN.",
                location=f"{loc}/imposto/ICMS",
                suggestion="Para Simples Nacional (CRT=1), utilize CSOSN (ex.: 102, 101, 500, 900).",
            )
        )
    elif crt == "3" and item.icms_csosn is not None and item.icms_cst is None:
        issues.append(
            ValidationIssue(
                code="ITEM_CRT_NORMAL_COM_CSOSN",
                severity="critico",
                category="fiscal",
                message=f"Item {item.number}: emitente no Regime Normal (CRT=3) usando CSOSN '{item.icms_csosn}' em vez de CST.",
                location=f"{loc}/imposto/ICMS",
                suggestion="Para Regime Normal (CRT=3), utilize CST de ICMS (ex.: 00, 10, 20, 40, 60).",
            )
        )

    return issues


def _validate_totals(invoice: ParsedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not invoice.items:
        return issues

    totals = invoice.totals
    sum_checks = [
        ("vProd", totals.v_prod, sum((i.total_value or ZERO) for i in invoice.items)),
        ("vDesc", totals.v_desc, sum(i.discount for i in invoice.items)),
        ("vFrete", totals.v_frete, sum(i.freight for i in invoice.items)),
        ("vSeg", totals.v_seg, sum(i.insurance for i in invoice.items)),
        ("vOutro", totals.v_outro, sum(i.other_expenses for i in invoice.items)),
        ("vICMS", totals.v_icms, sum(i.icms_value for i in invoice.items)),
        ("vIPI", totals.v_ipi, sum(i.ipi_value for i in invoice.items)),
        ("vPIS", totals.v_pis, sum(i.pis_value for i in invoice.items)),
        ("vCOFINS", totals.v_cofins, sum(i.cofins_value for i in invoice.items)),
    ]

    for field_name, reported, summed in sum_checks:
        reported_q = quantize_money(reported)
        summed_q = quantize_money(summed)
        if values_differ(reported_q, summed_q):
            issues.append(
                ValidationIssue(
                    code=f"TOTAL_{field_name.upper()}_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Totalizador <{field_name}> ({format_money(reported_q)}) diverge do somatório "
                        f"dos itens ({format_money(summed_q)})."
                    ),
                    location=f"infNFe/total/ICMSTot/{field_name}",
                    expected=format_money(summed_q),
                    actual=format_money(reported_q),
                    suggestion=f"Recalcule ICMSTot/{field_name} como a soma exata dos itens.",
                )
            )

    expected_vnf = quantize_money(
        totals.v_prod
        - totals.v_desc
        - totals.v_icms_deson
        + totals.v_st
        + totals.v_fcpst
        + totals.v_frete
        + totals.v_seg
        + totals.v_outro
        + totals.v_ii
        + totals.v_ipi
        + totals.v_ipi_devol
    )
    reported_vnf = quantize_money(totals.v_nf)
    if values_differ(reported_vnf, expected_vnf):
        issues.append(
            ValidationIssue(
                code="TOTAL_VNF_DIVERGENTE",
                severity="critico",
                category="calculo",
                message=(
                    f"Valor total da NF-e (<vNF> = {format_money(reported_vnf)}) diverge da composição "
                    f"dos totalizadores ({format_money(expected_vnf)})."
                ),
                location="infNFe/total/ICMSTot/vNF",
                expected=format_money(expected_vnf),
                actual=format_money(reported_vnf),
                suggestion=(
                    "Confira a fórmula: vNF = vProd - vDesc - vICMSDeson + vST + "
                    "vFCPST + vFrete + vSeg + vOutro + vII + vIPI + vIPIDevol."
                ),
            )
        )

    return issues
