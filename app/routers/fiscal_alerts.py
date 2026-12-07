"""Alertas fiscais proativos exibidos na tela inicial do chat."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from fastapi import APIRouter, Depends

from app.agent.store import get_a1_certificate_metadata
from app.dependencies import require_current_user
from app.storage import query_analyzed_notes
from app.validators.external_apis import lookup_cnpj_brasilapi

router = APIRouter(prefix="/api/fiscal", tags=["Alertas Fiscais"])


def _parse_openssl_date(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed is not None:
            return parsed
    except Exception:
        pass
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%b %d %H:%M:%S %Y %Z"):
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


@router.get("/alerts")
def fiscal_alerts(user_id: int = Depends(require_current_user)):
    alerts: list[dict[str, object]] = []

    cert = get_a1_certificate_metadata(user_id)
    if cert.get("configured"):
        expiry = _parse_openssl_date(str(cert.get("valid_until") or ""))
        if expiry is not None:
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            days_left = (expiry - now).total_seconds() / 86400
            if days_left < 0:
                alerts.append({
                    "type": "alert_banner",
                    "title": "Certificado Digital A1 vencido",
                    "data": {
                        "severity": "critical",
                        "title": "Certificado Digital A1 vencido",
                        "description": f"O certificado venceu em {cert.get('valid_until')}. Atualize-o antes de operar manifestações.",
                        "action_query": "Abrir configurações do Certificado A1",
                    },
                })
            elif days_left < 30:
                alerts.append({
                    "type": "alert_banner",
                    "title": "Certificado Digital A1 próximo do vencimento",
                    "data": {
                        "severity": "warning",
                        "title": "Certificado A1 vence em menos de 30 dias",
                        "description": f"Validade: {cert.get('valid_until')}.",
                        "action_query": "Como renovar o Certificado A1",
                    },
                })

    recent_notes = query_analyzed_notes(user_id, days=1, limit=100)
    risky: list[dict[str, str]] = []
    seen: set[str] = set()
    for note in recent_notes:
        supplier_cnpj = str(note.get("emitente_cnpj") or "").strip()
        if not supplier_cnpj or supplier_cnpj in seen:
            continue
        seen.add(supplier_cnpj)
        cadastral = lookup_cnpj_brasilapi(supplier_cnpj)
        situation = str((cadastral or {}).get("situacao_cadastral") or "").strip()
        if situation.lower() in {"inapta", "inapto", "suspensa", "suspenso", "baixada", "baixado"}:
            risky.append({
                "cnpj": supplier_cnpj,
                "situacao": situation,
                "razao_social": str((cadastral or {}).get("razao_social") or ""),
            })
    if risky:
        names = ", ".join(
            f"{item['razao_social'] or item['cnpj']} ({item['situacao']})"
            for item in risky[:5]
        )
        alerts.append({
            "type": "alert_banner",
            "title": "Risco cadastral de fornecedores",
            "data": {
                "severity": "warning",
                "title": "Fornecedores com situação irregular",
                "description": f"Notas recentes: {names}.",
                "action_query": "Analisar risco cadastral dos fornecedores recentes",
            },
        })

    if recent_notes:
        alerts.append({
            "type": "alert_banner",
            "title": "Novas notas fiscais sincronizadas",
            "data": {
                "severity": "info",
                "title": f"{len(recent_notes)} nova(s) NF-e nas últimas 24h",
                "description": "Notas analisadas pelo worker de sincronização estão disponíveis.",
                "action_query": "Listar novas notas capturadas nas últimas 24 horas",
            },
        })

    return {"items": alerts}
