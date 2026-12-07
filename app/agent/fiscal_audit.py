"""Auditoria determinística da classificação e apuração IBS/CBS/IS em XML de NF-e."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from lxml import etree

from app.agent.schemas import ToolResponse
from app.agent.historical_anomalies import (
    detectar_anomalias_historicas,
    resumo_anomalias_historicas,
)
from app.parsers import parse_invoice_xml
from app.storage import get_rtc_classification, init_app_db

CENT = Decimal("0.01")
TOLERANCE = Decimal("0.01")
RATE_TOLERANCE = Decimal("0.0001")


def _name(element: etree._Element) -> str:
    return etree.QName(element).localname


def _children(node: etree._Element, name: str) -> list[etree._Element]:
    return [child for child in node if isinstance(child.tag, str) and _name(child) == name]


def _descendants(node: etree._Element, name: str) -> list[etree._Element]:
    return [
        child
        for child in node.iter()
        if child is not node and isinstance(child.tag, str) and _name(child) == name
    ]


def _first(node: etree._Element | None, name: str) -> etree._Element | None:
    if node is None:
        return None
    if _name(node) == name:
        return node
    found = _descendants(node, name)
    return found[0] if found else None


def _text(node: etree._Element | None, name: str) -> str:
    element = _first(node, name)
    return (element.text or "").strip() if element is not None else ""


def _decimal(value: str | None) -> Decimal | None:
    if value is None or value.strip() == "":
        return None
    try:
        return Decimal(value.strip().replace(",", "."))
    except InvalidOperation:
        return None


def _value(node: etree._Element | None, name: str) -> Decimal | None:
    return _decimal(_text(node, name))


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _item_node(item: etree._Element) -> etree._Element | None:
    return next(iter(_children(item, "imposto")), None)


def _add_finding(
    findings: list[dict[str, Any]],
    item_number: str,
    tag: str,
    found: str,
    expected: str,
    *,
    critical: bool = True,
) -> None:
    findings.append(
        {
            "item": item_number,
            "tag": tag,
            "encontrado": found or "(ausente)",
            "esperado": expected,
            "severidade": (
                {"label": "Rejeição SEFAZ", "variant": "danger"}
                if critical
                else {"label": "Alerta", "variant": "warning"}
            ),
        }
    )


def _first_direct_or_descendant(node: etree._Element, names: tuple[str, ...]) -> etree._Element | None:
    for name in names:
        found = _first(node, name)
        if found is not None:
            return found
    return None


def _tax_base_by_item(item: etree._Element) -> tuple[Decimal | None, Decimal]:
    product = next(iter(_children(item, "prod")), None)
    product_value = _value(product, "vProd") or Decimal("0")
    residuals: dict[str, Decimal] = {}
    for tag in ("vFrete", "vSeg", "vOutro", "vDesc"):
        element = _first_direct_or_descendant(item, (tag,))
        if element is not None and any(
            _name(ancestor) == "imposto" for ancestor in element.iterancestors()
        ):
            element = None
        residuals[tag] = _decimal(element.text if element is not None else None) or Decimal("0")
    expected = product_value + residuals["vFrete"] + residuals["vSeg"] + residuals["vOutro"] - residuals["vDesc"]
    ibscbs = _first(_item_node(item), "IBSCBS")
    group = _first(ibscbs, "gIBSCBS")
    found = _value(group, "vBC")
    return found, _money(expected)


def _validate_reduced_rates(
    item_number: str,
    ibscbs: etree._Element,
    findings: list[dict[str, Any]],
) -> None:
    for group in ibscbs.iter():
        if not isinstance(group.tag, str) or _name(group) != "gRed":
            continue
        p_aliq = _value(group, "pAliq")
        p_red = _value(group, "pRedAliq")
        p_eff = _value(group, "pAliqEfet")
        if p_aliq is None or p_red is None or p_eff is None:
            _add_finding(
                findings,
                item_number,
                "IBSCBS/gRed/pAliqEfet",
                p_eff.to_eng_string() if p_eff is not None else "",
                "Informar pAliq, pRedAliq e pAliqEfet no grupo gRed.",
            )
            continue
        expected = p_aliq * (Decimal("1") - p_red / Decimal("100"))
        if abs(p_eff - expected) > RATE_TOLERANCE:
            _add_finding(
                findings,
                item_number,
                "IBSCBS/gRed/pAliqEfet",
                p_eff.to_eng_string(),
                f"{expected.quantize(Decimal('0.0001'))} (= {p_aliq} × (1 − {p_red}/100))",
            )


def _validate_tax_value(
    item_number: str,
    base: Decimal | None,
    tax_group: etree._Element | None,
    base_tag: str,
    rate_tags: tuple[str, ...],
    value_tag: str,
    findings: list[dict[str, Any]],
    path: str,
) -> Decimal:
    actual_element = _first(tax_group, value_tag)
    actual = _decimal(actual_element.text if actual_element is not None else None) or Decimal("0")
    if tax_group is None:
        return actual
    rate_element = _first_direct_or_descendant(tax_group, rate_tags)
    rate = _decimal(rate_element.text if rate_element is not None else None)
    if rate is None:
        _add_finding(
            findings,
            item_number,
            path.rsplit("/", 1)[0] + "/" + " or ".join(rate_tags),
            "",
            "Informar alíquota aplicável para validar o valor do tributo.",
        )
        return actual
    effective_base = base if base is not None else _value(tax_group, base_tag)
    if effective_base is None:
        return actual
    difference = _value(_first(tax_group, "gDif"), "vDif") or Decimal("0")
    devolved = _value(_first(tax_group, "gDevTrib"), "vDevTrib") or Decimal("0")
    expected = _money(effective_base * rate / Decimal("100") - difference - devolved)
    if actual_element is None or abs(actual - expected) > TOLERANCE:
        _add_finding(
            findings,
            item_number,
            path,
            actual.to_eng_string(),
            expected.to_eng_string(),
        )
    return actual


def _validate_item(
    item: etree._Element,
    findings: list[dict[str, Any]],
    fallback_item_number: int,
    require_rtc: bool,
    test_year_2026: bool,
) -> dict[str, Decimal]:
    item_number = item.get("nItem") or str(fallback_item_number)
    item_tax = _item_node(item)
    ibscbs = _first(item_tax, "IBSCBS")
    mono = _first(ibscbs, "gIBSCBSMono")
    if mono is None:
        mono = _first(item_tax, "IBSCBSMono")
    totals = {"vBC": Decimal("0"), "vIBS": Decimal("0"), "vCBS": Decimal("0"), "vIS": Decimal("0")}

    if ibscbs is None:
        if require_rtc and mono is None:
            _add_finding(findings, item_number, "imposto/IBSCBS", "Ausente", "Informar os grupos IBS/CBS aplicáveis à NF-e emitida a partir de 2026.")
        return totals

    g_ibscbs = _first(ibscbs, "gIBSCBS")
    if g_ibscbs is not None and mono is not None:
        _add_finding(
            findings,
            item_number,
            "imposto/IBSCBS + imposto/IBSCBSMono",
            "Ambos os grupos presentes",
            "Informar somente IBSCBS ou IBSCBSMono no item.",
        )
    cst = _text(ibscbs, "CST")
    c_class_trib = _text(ibscbs, "cClassTrib")
    classification = get_rtc_classification(cst, c_class_trib) if cst and c_class_trib else None
    if len(cst) != 3 or len(c_class_trib) != 6 or classification is None:
        _add_finding(
            findings,
            item_number,
            "imposto/IBSCBS/CST + cClassTrib",
            f"CST={cst or '(ausente)'}, cClassTrib={c_class_trib or '(ausente)'}",
            "Combinação CST × cClassTrib cadastrada em rtc_classificacao_tributaria.",
        )

    if g_ibscbs is None and mono is None:
        _add_finding(findings, item_number, "IBSCBS/gIBSCBS", "Ausente", "Informar grupo tributário IBS/CBS aplicável ao item.")
        return totals

    g_uf = _first(g_ibscbs, "gIBSUF")
    g_mun = _first(g_ibscbs, "gIBSMun")
    g_cbs = _first(g_ibscbs, "gCBS")
    base, expected_base = _tax_base_by_item(item)
    totals["vBC"] = base or Decimal("0")
    if g_ibscbs is not None and base is None:
        _add_finding(findings, item_number, "IBSCBS/gIBSCBS/vBC", "Ausente", expected_base.to_eng_string())
    elif base is not None and abs(base - expected_base) > TOLERANCE:
        _add_finding(
            findings,
            item_number,
            "IBSCBS/gIBSCBS/vBC",
            base.to_eng_string(),
            expected_base.to_eng_string(),
        )

    if classification:
        if classification["exige_reducao"] and _first(ibscbs, "gRed") is None:
            _add_finding(findings, item_number, "IBSCBS/gRed", "Ausente", "Grupo gRed obrigatório para este cClassTrib.")
        if classification["exige_diferimento"] and _first(ibscbs, "gDif") is None:
            _add_finding(findings, item_number, "IBSCBS/gDif", "Ausente", "Grupo gDif obrigatório para este cClassTrib.")
        if classification["tributado_integralmente"] and test_year_2026:
            p_cbs = _value(g_cbs, "pCBS")
            p_uf = _value(g_uf, "pIBSUF")
            p_mun = _value(g_mun, "pIBSMun")
            if p_cbs is None:
                _add_finding(findings, item_number, "IBSCBS/gIBSCBS/gCBS/pCBS", "", "Informar alíquota CBS de 0.90% no ano-teste de 2026.", critical=False)
            elif abs(p_cbs - Decimal("0.90")) > RATE_TOLERANCE:
                _add_finding(findings, item_number, "IBSCBS/gIBSCBS/gCBS/pCBS", p_cbs.to_eng_string(), "0.90% no ano-teste de 2026.", critical=False)
            if p_uf is None or p_mun is None:
                _add_finding(
                    findings,
                    item_number,
                    "IBSCBS/gIBSCBS/gIBSUF/pIBSUF + gIBSMun/pIBSMun",
                    "",
                    "Informar pIBSUF e pIBSMun, cuja soma deve ser 0.10% em 2026.",
                    critical=False,
                )
            elif abs(p_uf + p_mun - Decimal("0.10")) > RATE_TOLERANCE:
                _add_finding(
                    findings,
                    item_number,
                    "IBSCBS/gIBSCBS/gIBSUF/pIBSUF + gIBSMun/pIBSMun",
                    f"{p_uf} + {p_mun}",
                    "Soma das alíquotas IBS estadual e municipal igual a 0.10% em 2026.",
                    critical=False,
                )
        exempt_classification = (
            classification["permite_valor_zero"] and cst in {"400", "410"}
        )
        if exempt_classification:
            for path, group, tag in (
                ("IBSCBS/gIBSCBS/vBC", g_ibscbs, "vBC"),
                ("IBSCBS/gIBSCBS/gIBSUF/vIBSUF", g_uf, "vIBSUF"),
                ("IBSCBS/gIBSCBS/gIBSMun/vIBSMun", g_mun, "vIBSMun"),
                ("IBSCBS/gIBSCBS/gCBS/vCBS", g_cbs, "vCBS"),
            ):
                value = _value(group, tag)
                if value is not None:
                    totals[tag] = value
                    if value > 0:
                        _add_finding(findings, item_number, path, value.to_eng_string(), "Zero para CST de isenção/imunidade/não incidência.")
            value_ibs = _value(g_ibscbs, "vIBS")
            if value_ibs is not None and value_ibs > 0:
                _add_finding(
                    findings,
                    item_number,
                    "IBSCBS/gIBSCBS/vIBS",
                    value_ibs.to_eng_string(),
                    "Zero para CST de isenção/imunidade/não incidência.",
                )

    exempt_classification = bool(
        classification
        and classification["permite_valor_zero"]
        and cst in {"400", "410"}
    )
    if not exempt_classification and mono is None:
        for path, group in (
            ("IBSCBS/gIBSCBS/gIBSUF", g_uf),
            ("IBSCBS/gIBSCBS/gIBSMun", g_mun),
            ("IBSCBS/gIBSCBS/gCBS", g_cbs),
        ):
            if group is None:
                _add_finding(findings, item_number, path, "Ausente", "Grupo tributário obrigatório para a operação.")
    if not exempt_classification and mono is None:
        _validate_reduced_rates(item_number, ibscbs, findings)
        v_uf = _validate_tax_value(
            item_number, base, g_uf, "vBC", ("pAliqEfet", "pIBSUF"), "vIBSUF", findings,
            "IBSCBS/gIBSCBS/gIBSUF/vIBSUF",
        )
        v_mun = _validate_tax_value(
            item_number, base, g_mun, "vBC", ("pAliqEfet", "pIBSMun"), "vIBSMun", findings,
            "IBSCBS/gIBSCBS/gIBSMun/vIBSMun",
        )
        v_cbs = _validate_tax_value(
            item_number, base, g_cbs, "vBC", ("pAliqEfet", "pCBS"), "vCBS", findings,
            "IBSCBS/gIBSCBS/gCBS/vCBS",
        )
        computed_ibs = v_uf + v_mun
        declared_ibs = _value(g_ibscbs, "vIBS")
        if declared_ibs is None:
            _add_finding(findings, item_number, "IBSCBS/gIBSCBS/vIBS", "Ausente", _money(computed_ibs).to_eng_string())
        elif abs(declared_ibs - computed_ibs) > TOLERANCE:
            _add_finding(findings, item_number, "IBSCBS/gIBSCBS/vIBS", declared_ibs.to_eng_string(), _money(computed_ibs).to_eng_string())
        totals["vIBS"] = declared_ibs if declared_ibs is not None else computed_ibs
        totals["vCBS"] = v_cbs

    is_group = _first(_item_node(item), "IS")
    if is_group is not None:
        is_value = _value(is_group, "vIS") or Decimal("0")
        base_is = _value(is_group, "vBCIS")
        rate_is = _value(is_group, "pIS")
        quantity = _value(is_group, "qTrib")
        specific_rate = _value(is_group, "pISEspec")
        if base_is is not None and rate_is is not None:
            expected_is = _money(base_is * rate_is / Decimal("100"))
        elif quantity is not None and specific_rate is not None:
            expected_is = _money(quantity * specific_rate)
        else:
            expected_is = None
        if expected_is is None:
            _add_finding(findings, item_number, "imposto/IS", "Base/alíquota não identificada", "Informar vBCIS+pIS ou qTrib+pISEspec.")
        elif abs(is_value - expected_is) > TOLERANCE:
            _add_finding(findings, item_number, "imposto/IS/vIS", is_value.to_eng_string(), expected_is.to_eng_string())
        totals["vIS"] = is_value

    return totals


def _validate_totals(
    root: etree._Element,
    items: list[dict[str, Decimal]],
    findings: list[dict[str, Any]],
    *,
    require_rtc: bool,
    has_is_items: bool,
) -> None:
    total_node = _first(root, "total")
    ibscbs_total = _first(total_node, "IBSCBSTot")
    is_total = _first(total_node, "ISTot")
    values = {
        "vBCIBSCBS": sum((item["vBC"] for item in items), Decimal("0")),
        "vIBS": sum((item["vIBS"] for item in items), Decimal("0")),
        "vCBS": sum((item["vCBS"] for item in items), Decimal("0")),
        "vIS": sum((item["vIS"] for item in items), Decimal("0")),
    }
    paths = {
        "vBCIBSCBS": ("IBSCBSTot", "vBCIBSCBS"),
        "vIBS": ("IBSCBSTot", "gIBS", "vIBS"),
        "vCBS": ("IBSCBSTot", "gCBS", "vCBS"),
        "vIS": ("ISTot", "vIS"),
    }
    if ibscbs_total is None and (
        (require_rtc and bool(items))
        or any(values["vBC"] or values["vIBS"] or values["vCBS"] for values in items)
    ):
        _add_finding(findings, "TOTAL", "total/IBSCBSTot", "Ausente", "Informar totalizadores IBS/CBS correspondentes aos itens.")
    if is_total is None and (has_is_items or any(values["vIS"] for values in items)):
        _add_finding(findings, "TOTAL", "total/ISTot", "Ausente", "Informar totalizador do Imposto Seletivo.")
    for key, path in paths.items():
        node = ibscbs_total if path[0] == "IBSCBSTot" else is_total
        for part in path[1:]:
            node = _first(node, part)
        if node is None:
            continue
        actual = _decimal(node.text)
        if actual is not None and abs(actual - _money(values[key])) > TOLERANCE:
            _add_finding(
                findings,
                "TOTAL",
                "/".join(("total", *path)),
                actual.to_eng_string(),
                _money(values[key]).to_eng_string(),
            )


def audit_invoice_xml(
    xml_content: bytes | str,
    *,
    empresa_id: int | None = None,
) -> dict[str, Any]:
    """Audita XML NF-e e retorna somente llm_context e ui_blocks."""
    init_app_db()
    try:
        if isinstance(xml_content, str) and not xml_content.lstrip().startswith("<"):
            path = Path(xml_content)
            content = path.read_bytes() if path.is_file() else xml_content.encode("utf-8")
        else:
            content = xml_content.encode("utf-8") if isinstance(xml_content, str) else xml_content
        parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False, huge_tree=False)
        root = etree.fromstring(content, parser=parser)
    except (etree.XMLSyntaxError, ValueError, TypeError) as exc:
        findings: list[dict[str, Any]] = []
        _add_finding(findings, "TOTAL", "XML", str(exc), "Documento XML bem-formado.")
        return build_audit_response(findings, 0)

    det_nodes = [node for node in root.iter() if isinstance(node.tag, str) and _name(node) == "det"]
    ide = _first(root, "ide")
    issue_date = _text(ide, "dhEmi") or _text(ide, "dEmi")
    require_rtc = issue_date[:4].isdigit() and int(issue_date[:4]) >= 2026
    test_year_2026 = issue_date.startswith("2026")
    findings: list[dict[str, Any]] = []
    item_totals = [
        _validate_item(node, findings, index, require_rtc, test_year_2026)
        for index, node in enumerate(det_nodes, start=1)
    ]
    has_is_items = any(_first(_item_node(item), "IS") is not None for item in det_nodes)
    _validate_totals(
        root,
        item_totals,
        findings,
        require_rtc=require_rtc,
        has_is_items=has_is_items,
    )
    historical_anomalies: list[dict[str, Any]] = []
    if empresa_id is not None:
        try:
            _root, invoice = parse_invoice_xml(content, filename="auditoria.xml")
        except (etree.XMLSyntaxError, ValueError):
            invoice = None
        if invoice is not None and invoice.document_type == "nfe":
            historical_anomalies = detectar_anomalias_historicas(
                invoice,
                empresa_id=empresa_id,
            )
    return build_audit_response(
        findings,
        len(det_nodes),
        historical_anomalies=historical_anomalies,
    )


def build_audit_response(
    findings: list[dict[str, Any]],
    item_count: int,
    *,
    historical_anomalies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    historical_anomalies = historical_anomalies or []
    critical_count = sum(
        1 for finding in findings if finding["severidade"]["variant"] == "danger"
    )
    warning_count = len(findings) - critical_count
    critical_count += sum(
        1
        for finding in historical_anomalies
        if finding["severidade"]["variant"] == "danger"
    )
    warning_count += sum(
        1
        for finding in historical_anomalies
        if finding["severidade"]["variant"] != "danger"
    )
    if critical_count:
        severity = "critical"
        title = "Inconsistências fiscais encontradas"
        description = (
            f"{item_count} item(ns) auditado(s), {critical_count} inconsistência(s) crítica(s) "
            f"e {warning_count} alerta(s); revise antes da emissão."
        )
    elif warning_count:
        severity = "warning"
        title = "Auditoria fiscal com alertas"
        description = f"{item_count} item(ns) auditado(s), sem falhas críticas e com {warning_count} alerta(s)."
    else:
        severity = "info"
        title = "XML conforme"
        description = "XML em conformidade com as regras de IBS/CBS/IS da NT 2026.008."

    resumo = (
        f"{item_count} item(ns) auditado(s), {critical_count} erro(s) crítico(s) "
        f"e {warning_count} alerta(s)."
    )
    alert_block = {
        "type": "alert_banner",
        "severity": severity,
        "title": title,
        "description": description,
    }
    ui_blocks: list[dict[str, Any]] = [alert_block]
    if findings:
        ui_blocks.append(
            {
                "type": "table",
                "title": "Apontamentos da auditoria IBS/CBS/IS",
                "columns": [
                    {"key": "item", "label": "Item", "format": "monospace"},
                    {"key": "tag", "label": "Tag XML", "format": "monospace"},
                    {"key": "encontrado", "label": "Encontrado", "format": "text"},
                    {"key": "esperado", "label": "Esperado", "format": "text"},
                    {"key": "severidade", "label": "Severidade", "format": "badge"},
                ],
                "rows": findings,
            }
        )
    if historical_anomalies:
        historical_summary = resumo_anomalias_historicas(historical_anomalies)
        ui_blocks.append(
            {
                "type": "table",
                "title": "Anomalias Detectadas vs. Histórico (Últimos 90 Dias)",
                "columns": [
                    {"key": "item", "label": "Item", "format": "monospace"},
                    {"key": "produto", "label": "Produto", "format": "text"},
                    {"key": "campo", "label": "Campo", "format": "monospace"},
                    {"key": "encontrado", "label": "Encontrado", "format": "text"},
                    {"key": "padrao_historico", "label": "Padrão histórico", "format": "text"},
                    {"key": "severidade", "label": "Severidade", "format": "badge"},
                ],
                "rows": historical_anomalies,
            }
        )
        resumo += f" {historical_summary}"
    return ToolResponse(
        llm_context={
            "resumo": resumo,
            "apontamentos": findings,
            "anomalias_historicas": historical_anomalies,
            "resumo_historico": (
                resumo_anomalias_historicas(historical_anomalies)
                if historical_anomalies
                else ""
            ),
        },
        ui_blocks=ui_blocks,
    ).model_dump(mode="json")
