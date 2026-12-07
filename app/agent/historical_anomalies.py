"""Baseline de 90 dias e detecção de desvios por produto fiscal."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from app.auth.db import get_conn
from app.models import ParsedInvoice
from app.storage import init_app_db
from app.validators.common import digits_only

MINIMUM_HISTORICAL_NOTES = 3
PREDOMINANCE_THRESHOLD = 80.0


def _historical_items(
    empresa_id: int,
    tipo_operacao: str,
    *,
    codigo_produto: str | None = None,
    ncm: str | None = None,
) -> list[dict[str, Any]]:
    conditions = [
        "i.empresa_id = ?",
        "d.empresa_id = ?",
        "d.status_sefaz = 'AUTORIZADA'",
        "d.tipo_operacao = ?",
        "d.data_emissao >= date('now', '-90 days')",
        "d.data_emissao < date('now', '+1 day')",
    ]
    params: list[Any] = [empresa_id, empresa_id, tipo_operacao]
    if codigo_produto is not None:
        conditions.append("i.codigo_produto = ?")
        params.append(codigo_produto)
    if ncm is not None:
        conditions.append("i.ncm = ?")
        params.append(ncm)

    with get_conn() as conn:
        return [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT d.id AS documento_id, d.id_destino,
                       i.codigo_produto, i.ncm, i.cfop, i.cst_icms,
                       i.cst_ibscbs, i.c_class_trib, i.valor_unitario,
                       i.quantidade
                FROM fiscal_documento_itens i
                JOIN fiscal_documentos d ON d.id = i.documento_id
                WHERE {" AND ".join(conditions)}
                """,
                params,
            ).fetchall()
        ]


def _mode(rows: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
    docs_by_value: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        value = str(row.get(field) or "").strip()
        if value:
            docs_by_value[value].add(int(row["documento_id"]))
    if not docs_by_value:
        return None
    total_notes = len(set().union(*docs_by_value.values()))
    value, note_ids = min(
        docs_by_value.items(),
        key=lambda item: (-len(item[1]), item[0]),
    )
    count = len(note_ids)
    return {
        "value": value,
        "notes": count,
        "total_notes": total_notes,
        "predominance": count / total_notes * 100,
    }


def _price_statistics(rows: list[dict[str, Any]]) -> dict[str, Decimal | int] | None:
    priced_rows: list[tuple[Decimal, Decimal]] = []
    for row in rows:
        raw_price = row.get("valor_unitario")
        if raw_price is None:
            continue
        price = Decimal(str(raw_price))
        raw_quantity = row.get("quantidade")
        quantity = Decimal(str(raw_quantity)) if raw_quantity is not None else Decimal("0")
        if price >= 0 and quantity > 0:
            priced_rows.append((price, quantity))
    if not priced_rows:
        return None
    total_quantity = sum((quantity for _, quantity in priced_rows), Decimal("0"))
    weighted_average = sum(
        (price * quantity for price, quantity in priced_rows),
        Decimal("0"),
    ) / total_quantity
    prices = [price for price, _ in priced_rows]
    return {
        "weighted_average": weighted_average,
        "minimum": min(prices),
        "maximum": max(prices),
        "item_count": len(prices),
        "note_count": len({
            int(row["documento_id"])
            for row in rows
            if row.get("valor_unitario") is not None
                and row.get("quantidade") is not None
                and Decimal(str(row["quantidade"])) > 0
        }),
    }


def _build_baseline(
    *,
    empresa_id: int | None,
    codigo_produto: str | None,
    ncm: str | None,
    tipo_operacao: str,
) -> dict[str, Any]:
    """Agrega moda, predominância e preço por produto na mesma empresa/operação."""
    empty: dict[str, Any] = {
        "product_note_count": 0,
        "classification_note_count": 0,
        "classification_source": "none",
        "classification": {},
        "cfop_by_scope": {},
        "unit_price": None,
    }
    if empresa_id is None or tipo_operacao not in {"ENTRADA", "SAIDA"}:
        return empty
    clean_product = str(codigo_produto or "").strip()
    clean_ncm = digits_only(str(ncm or ""))
    product_rows = (
        _historical_items(
            empresa_id,
            tipo_operacao,
            codigo_produto=clean_product,
        )
        if clean_product
        else []
    )
    product_note_count = len({int(row["documento_id"]) for row in product_rows})
    classification_rows = product_rows
    classification_source = "codigo_produto"
    if product_note_count < MINIMUM_HISTORICAL_NOTES:
        classification_rows = (
            _historical_items(
                empresa_id,
                tipo_operacao,
                ncm=clean_ncm,
            )
            if len(clean_ncm) == 8
            else []
        )
        classification_source = "ncm" if classification_rows else "none"

    return {
        "product_note_count": product_note_count,
        "classification_note_count": len({
            int(row["documento_id"]) for row in classification_rows
        }),
        "classification_source": classification_source,
        "classification": {
            field: _mode(classification_rows, field)
            for field in ("cst_icms", "cst_ibscbs", "c_class_trib")
        },
        "cfop_by_scope": {
            scope: _mode(
                [
                    row for row in product_rows
                    if str(row.get("id_destino") or "") == scope
                ],
                "cfop",
            )
            for scope in ("1", "2")
        },
        "unit_price": _price_statistics(product_rows),
    }


def obter_baseline_historico_90d(
    *,
    empresa_id: int | None,
    codigo_produto: str | None,
    ncm: str | None,
    tipo_operacao: str,
) -> dict[str, Any]:
    """Agrega moda, predominância e preço por produto na mesma empresa/operação."""
    init_app_db()
    return _build_baseline(
        empresa_id=empresa_id,
        codigo_produto=codigo_produto,
        ncm=ncm,
        tipo_operacao=tipo_operacao,
    )


def _mode_description(label: str, mode: dict[str, Any]) -> str:
    return (
        f"{label} {mode['value']} "
        f"({mode['predominance']:.0f}% em {mode['notes']} notas)"
    )


def _currency(value: Decimal) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def detectar_anomalias_historicas(
    invoice: ParsedInvoice,
    *,
    empresa_id: int | None,
) -> list[dict[str, Any]]:
    """Compara os itens da NF-e com padrões consolidados dos últimos 90 dias."""
    operation = {"0": "ENTRADA", "1": "SAIDA"}.get(
        str(invoice.operation_type or ""), ""
    )
    scope = str(invoice.destination_id or "")
    anomalies: list[dict[str, Any]] = []
    if empresa_id is None:
        return anomalies
    init_app_db()
    for item in invoice.items:
        baseline = _build_baseline(
            empresa_id=empresa_id,
            codigo_produto=item.code,
            ncm=item.ncm,
            tipo_operacao=operation,
        )
        product_note_count = baseline["product_note_count"]
        class_note_count = baseline["classification_note_count"]
        current_values = {
            "cst_icms": item.icms_cst or item.icms_csosn,
            "cst_ibscbs": item.cst_ibscbs,
            "c_class_trib": item.c_class_trib,
        }
        display_names = {
            "cst_icms": "CST ICMS",
            "cst_ibscbs": "CST IBS/CBS",
            "c_class_trib": "cClassTrib",
        }
        history_labels = {
            "cst_icms": "CST",
            "cst_ibscbs": "CST",
            "c_class_trib": "cClassTrib",
        }
        product_label = f"{item.code or item.ncm or 'Item'} - {item.description or ''}".strip(" -")
        for field, current in current_values.items():
            mode = baseline["classification"].get(field)
            if (
                not current
                or class_note_count < MINIMUM_HISTORICAL_NOTES
                or mode is None
                or mode["total_notes"] < MINIMUM_HISTORICAL_NOTES
                or mode["predominance"] < PREDOMINANCE_THRESHOLD
                or str(current) == mode["value"]
            ):
                continue
            anomalies.append({
                "item": str(item.number),
                "produto": product_label,
                "campo": display_names[field],
                "encontrado": str(current),
                "padrao_historico": _mode_description(history_labels[field], mode),
                "severidade": {
                    "label": "Desvio Tributário",
                    "variant": "warning",
                },
            })

        cfop_mode = baseline["cfop_by_scope"].get(scope)
        if (
            item.cfop
            and product_note_count >= MINIMUM_HISTORICAL_NOTES
            and cfop_mode is not None
            and cfop_mode["total_notes"] >= MINIMUM_HISTORICAL_NOTES
            and cfop_mode["predominance"] >= PREDOMINANCE_THRESHOLD
            and str(item.cfop) != cfop_mode["value"]
        ):
            anomalies.append({
                "item": str(item.number),
                "produto": product_label,
                "campo": "CFOP",
                "encontrado": str(item.cfop),
                "padrao_historico": _mode_description("CFOP", cfop_mode),
                "severidade": {
                    "label": "CFOP Incomum",
                    "variant": "warning",
                },
            })

        price_baseline = baseline["unit_price"]
        if (
            item.unit_value is None
            or product_note_count < MINIMUM_HISTORICAL_NOTES
            or price_baseline is None
            or price_baseline["note_count"] < MINIMUM_HISTORICAL_NOTES
            or price_baseline["weighted_average"] <= 0
        ):
            continue
        average = price_baseline["weighted_average"]
        variation = (item.unit_value - average) / average * Decimal("100")
        if variation > 100 or variation < -70:
            severity = {"label": "Preço Atípico Crítico", "variant": "danger"}
        elif variation >= 30 or variation <= -30:
            severity = {"label": "Variação de Preço", "variant": "warning"}
        else:
            continue
        anomalies.append({
            "item": str(item.number),
            "produto": product_label,
            "campo": "vUnCom",
            "encontrado": _currency(item.unit_value),
            "padrao_historico": (
                f"Média ponderada {_currency(average)} "
                f"({variation:+.0f}%; min {_currency(price_baseline['minimum'])}, "
                f"max {_currency(price_baseline['maximum'])})"
            ),
            "severidade": severity,
        })
    return anomalies


def resumo_anomalias_historicas(anomalies: list[dict[str, Any]]) -> str:
    return (
        f"Foram encontrados {len(anomalies)} desvio(s) frente ao histórico dos últimos 90 dias. "
        "Confirme se a alteração foi intencional (como mudança de tabela de preços ou novo "
        "benefício fiscal) ou se pode ser erro de parametrização no ERP."
    )
