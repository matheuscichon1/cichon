"""Assimilador automático de UF, CFOP, NCM, alíquotas, cBenef e benefícios fiscais."""

from decimal import Decimal, InvalidOperation
from typing import Any

from app.models import BatchReviewReport, InvoiceSummary, ReviewReport, ValidationIssue
from app.tax_legislation import get_uf_tax_rule


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def assimilate_erp_nfe_json(payload: dict[str, Any], filename: str = "nota.json") -> BatchReviewReport:
    """Analisa um JSON de NF-e (formato ERP/FocusNFe) usando o assimilador automático."""
    uf_emit = str(payload.get("uf_emitente") or "").strip().upper()
    uf_dest = str(payload.get("uf_destinatario") or "").strip().upper()
    items = payload.get("items") or []
    issues: list[ValidationIssue] = []
    issue_date = str(payload.get("data_emissao") or payload.get("issue_date") or "")
    is_2026_transition = not issue_date or issue_date.startswith("2026")

    interstate = bool(uf_emit and uf_dest and uf_emit != uf_dest)
    uf_dest_rule = get_uf_tax_rule(uf_dest) if uf_dest else None

    for idx, item in enumerate(items, start=1):
        cfop = str(item.get("cfop") or "").strip()
        ncm = str(item.get("codigo_ncm") or "").strip()
        cst = str(item.get("icms_situacao_tributaria") or "").strip()
        cbenef = str(item.get("cbenef") or item.get("codigo_beneficio_fiscal") or "").strip()
        aliq = _to_decimal(item.get("icms_aliquota"))
        deson = _to_decimal(item.get("icms_valor_desonerado")) or Decimal("0")

        if cfop:
            if interstate and not cfop.startswith("6"):
                issues.append(
                    ValidationIssue(
                        code="CFOP_INTERESTADUAL",
                        severity="critico",
                        category="fiscal",
                        message=f"Item {idx}: CFOP {cfop} incompatível com operação interestadual ({uf_emit} -> {uf_dest}).",
                        location=f"items[{idx - 1}].cfop",
                        suggestion="Em operações interestaduais de saída, utilize CFOP iniciado por 6 (ex: 6102, 6108, 6656).",
                        expected="6xxx",
                        actual=cfop,
                    )
                )
            elif uf_emit and uf_dest and not interstate and not cfop.startswith("5"):
                issues.append(
                    ValidationIssue(
                        code="CFOP_INTERNO",
                        severity="critico",
                        category="fiscal",
                        message=f"Item {idx}: CFOP {cfop} incompatível com operação interna ({uf_emit} -> {uf_dest}).",
                        location=f"items[{idx - 1}].cfop",
                        suggestion="Em operações internas de saída, utilize CFOP iniciado por 5.",
                        expected="5xxx",
                        actual=cfop,
                    )
                )

        if ncm and (len(ncm) != 8 or not ncm.isdigit()):
            issues.append(
                ValidationIssue(
                    code="NCM_FORMATO",
                    severity="alerta",
                    category="fiscal",
                    message=f"Item {idx}: NCM '{ncm}' fora do padrão de 8 dígitos.",
                    location=f"items[{idx - 1}].codigo_ncm",
                    suggestion="Informe o código NCM completo com 8 dígitos numéricos.",
                    expected="8 dígitos",
                    actual=ncm,
                )
            )

        if interstate and aliq is not None and aliq not in {Decimal("4"), Decimal("7"), Decimal("12")}:
            issues.append(
                ValidationIssue(
                    code="ALIQUOTA_INTERESTADUAL",
                    severity="alerta",
                    category="fiscal",
                    message=f"Item {idx}: alíquota ICMS {aliq}% incomum para operação interestadual.",
                    location=f"items[{idx - 1}].icms_aliquota",
                    suggestion="Verifique se a alíquota interestadual correta é 4% (importado), 7% ou 12%.",
                    expected="4%, 7% ou 12%",
                    actual=f"{aliq}%",
                )
            )

        if (cst in {"20", "30", "40", "41", "50", "51", "70", "90"} or deson > 0) and not cbenef:
            issues.append(
                ValidationIssue(
                    code="CBENEF_AUSENTE",
                    severity="info",
                    category="fiscal",
                    message=f"Item {idx}: CST {cst or '-'} sem código de benefício fiscal (cBenef).",
                    location=f"items[{idx - 1}].cbenef",
                    suggestion="Se a UF exigir cBenef para este CST/benefício, preencha o campo cBenef conforme tabela estadual.",
                )
            )

        cbs_aliq = _to_decimal(item.get("cbs_aliquota"))
        ibs_uf_aliq = _to_decimal(item.get("ibs_uf_aliquota"))
        ibs_cst = str(item.get("ibs_cbs_situacao_tributaria") or "").strip()
        if not ibs_cst and is_2026_transition:
            issues.append(
                ValidationIssue(
                    code="REFORMA_IBSCBS_AUSENTE",
                    severity="info",
                    category="fiscal",
                    message=f"Item {idx}: grupo IBS/CBS da Reforma Tributária não preenchido.",
                    location=f"items[{idx - 1}].ibs_cbs_situacao_tributaria",
                    suggestion="Para 2026 (NT 2024.002/2025.001), informe CST IBS/CBS, cClassTrib, CBS 0,9% e IBS 0,1%.",
                )
            )
        elif is_2026_transition and cbs_aliq != Decimal("0.9000") and cbs_aliq != Decimal("0.9"):
            issues.append(
                ValidationIssue(
                    code="REFORMA_CBS_ALIQUOTA",
                    severity="alerta",
                    category="fiscal",
                    message=f"Item {idx}: alíquota CBS ({cbs_aliq}%) diferente da alíquota de transição 2026 (0,9%).",
                    location=f"items[{idx - 1}].cbs_aliquota",
                    suggestion="Verifique se há redução de alíquota prevista no cClassTrib ou ajuste para 0,9%.",
                    expected="0.9%",
                    actual=f"{cbs_aliq}%",
                )
            )
        elif is_2026_transition and ibs_uf_aliq is not None and ibs_uf_aliq != Decimal("0.1000") and ibs_uf_aliq != Decimal("0.1"):
            issues.append(
                ValidationIssue(
                    code="REFORMA_IBS_ALIQUOTA",
                    severity="alerta",
                    category="fiscal",
                    message=f"Item {idx}: alíquota IBS UF ({ibs_uf_aliq}%) diferente da alíquota de transição 2026 (0,1%).",
                    location=f"items[{idx - 1}].ibs_uf_aliquota",
                    suggestion="Confirme o percentual de IBS estadual na tabela da Reforma Tributária.",
                    expected="0.1%",
                    actual=f"{ibs_uf_aliq}%",
                )
            )

    if uf_dest_rule:
        issues.append(
            ValidationIssue(
                code="LEGISLACAO_UF_DESTINO",
                severity="info",
                category="fiscal",
                message=f"Legislação {uf_dest_rule.state_name} ({uf_dest_rule.uf}): ICMS interno {uf_dest_rule.icms_internal_rate}.",
                location="uf_destinatario",
                suggestion=uf_dest_rule.client_explanation,
            )
        )

    counts = {
        "critico": sum(1 for i in issues if i.severity == "critico"),
        "alerta": sum(1 for i in issues if i.severity == "alerta"),
        "info": sum(1 for i in issues if i.severity == "info"),
    }
    status = "reprovada" if counts["critico"] > 0 else ("aprovada_com_alertas" if counts["alerta"] > 0 else "aprovada")

    report = ReviewReport(
        filename=filename,
        document_type="nfe",
        status=status,
        summary=InvoiceSummary(
            document_type="nfe",
            number=str(payload.get("numero") or payload.get("numero_nf") or "-"),
            emitter_name=payload.get("nome_emitente"),
            emitter_document=payload.get("cnpj_emitente"),
            recipient_name=payload.get("nome_destinatario"),
            recipient_document=payload.get("cnpj_destinatario"),
            items_count=len(items),
            total_value=str(payload.get("valor_total") or "-"),
            has_protocol=False,
        ),
        counts=counts,
        issues=issues,
    )

    return BatchReviewReport(
        total_files=1,
        approved_count=1 if status == "aprovada" else 0,
        warning_count=1 if status == "aprovada_com_alertas" else 0,
        rejected_count=1 if status == "reprovada" else 0,
        total_issues=len(issues),
        reports=[report],
    )
