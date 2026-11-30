"""Validadores fiscais, cadastrais e matemáticos para NFS-e."""

from decimal import Decimal

from app.models import ParsedInvoice, ValidationIssue
from app.validators.common import (
    format_money,
    is_valid_cnpj,
    is_valid_cpf,
    quantize_money,
    values_differ,
)

ZERO = Decimal("0.00")


def validate_nfse(invoice: ParsedInvoice) -> list[ValidationIssue]:
    """Executa validações de identificação, serviço, ISS e valor líquido da NFS-e."""
    issues: list[ValidationIssue] = []

    if invoice.emitter.cnpj and not is_valid_cnpj(invoice.emitter.cnpj):
        issues.append(
            ValidationIssue(
                code="NFSE_CNPJ_PRESTADOR_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"CNPJ do prestador inválido: '{invoice.emitter.cnpj}'.",
                location="Prestador/Cnpj",
                actual=invoice.emitter.cnpj,
            )
        )
    elif invoice.emitter.cpf and not is_valid_cpf(invoice.emitter.cpf):
        issues.append(
            ValidationIssue(
                code="NFSE_CPF_PRESTADOR_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"CPF do prestador inválido: '{invoice.emitter.cpf}'.",
                location="Prestador/Cpf",
                actual=invoice.emitter.cpf,
            )
        )

    if invoice.recipient.cnpj and not is_valid_cnpj(invoice.recipient.cnpj):
        issues.append(
            ValidationIssue(
                code="NFSE_CNPJ_TOMADOR_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"CNPJ do tomador inválido: '{invoice.recipient.cnpj}'.",
                location="Tomador/Cnpj",
                actual=invoice.recipient.cnpj,
            )
        )
    elif invoice.recipient.cpf and not is_valid_cpf(invoice.recipient.cpf):
        issues.append(
            ValidationIssue(
                code="NFSE_CPF_TOMADOR_INVALIDO",
                severity="critico",
                category="identificacao",
                message=f"CPF do tomador inválido: '{invoice.recipient.cpf}'.",
                location="Tomador/Cpf",
                actual=invoice.recipient.cpf,
            )
        )

    srv = invoice.nfse_service
    if srv is None:
        return issues

    if not srv.discriminacao:
        issues.append(
            ValidationIssue(
                code="NFSE_DISCRIMINACAO_AUSENTE",
                severity="alerta",
                category="fiscal",
                message="Discriminação do serviço não informada.",
                location="Servico/Discriminacao",
                suggestion="Descreva o serviço prestado no campo <Discriminacao>.",
            )
        )

    if not srv.item_lista_servico:
        issues.append(
            ValidationIssue(
                code="NFSE_ITEM_SERVICO_AUSENTE",
                severity="alerta",
                category="fiscal",
                message="Código do item da lista de serviços (LC 116/2003 ou cTribNac) não informado.",
                location="Servico/ItemListaServico",
            )
        )

    if srv.valor_servicos is None or srv.valor_servicos <= ZERO:
        issues.append(
            ValidationIssue(
                code="NFSE_VALOR_SERVICOS_INVALIDO",
                severity="critico",
                category="calculo",
                message="Valor dos serviços (<ValorServicos>) ausente ou menor/igual a zero.",
                location="Servico/Valores/ValorServicos",
            )
        )
        return issues

    base_calculo = srv.base_calculo
    if base_calculo is None:
        base_calculo = srv.valor_servicos - srv.valor_deducoes - srv.desconto_incondicionado

    if base_calculo > ZERO and srv.aliquota is not None and srv.aliquota > ZERO:
        # Alguns municípios informam 0.05 (5%) e outros 5.00 (5%)
        factor = srv.aliquota if srv.aliquota < Decimal("1") else (srv.aliquota / Decimal("100"))
        expected_iss = quantize_money(base_calculo * factor)
        if srv.valor_iss > ZERO and values_differ(srv.valor_iss, expected_iss):
            issues.append(
                ValidationIssue(
                    code="NFSE_CALC_ISS_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Valor do ISS ({format_money(srv.valor_iss)}) diverge de Base de Cálculo × Alíquota "
                        f"({format_money(expected_iss)})."
                    ),
                    location="Servico/Valores/ValorIss",
                    expected=format_money(expected_iss),
                    actual=format_money(srv.valor_iss),
                    suggestion="Verifique se a alíquota e as deduções da base de cálculo estão corretas.",
                )
            )

    if srv.valor_liquido is not None:
        iss_descontado = srv.valor_iss_retido
        if iss_descontado == ZERO and srv.iss_retido in {"1", "2"} and srv.iss_retido == "1":
            iss_descontado = srv.valor_iss

        expected_liquido = quantize_money(
            srv.valor_servicos
            - srv.valor_pis
            - srv.valor_cofins
            - srv.valor_inss
            - srv.valor_ir
            - srv.valor_csll
            - srv.outras_retencoes
            - iss_descontado
            - srv.desconto_incondicionado
            - srv.desconto_condicionado
        )
        if values_differ(srv.valor_liquido, expected_liquido):
            issues.append(
                ValidationIssue(
                    code="NFSE_VALOR_LIQUIDO_DIVERGENTE",
                    severity="critico",
                    category="calculo",
                    message=(
                        f"Valor líquido da NFS-e ({format_money(srv.valor_liquido)}) diverge do cálculo "
                        f"esperado ({format_money(expected_liquido)})."
                    ),
                    location="Servico/Valores/ValorLiquidoNfse",
                    expected=format_money(expected_liquido),
                    actual=format_money(srv.valor_liquido),
                    suggestion="Confira retenções federais, ISS retido e descontos aplicados ao valor dos serviços.",
                )
            )

    return issues
