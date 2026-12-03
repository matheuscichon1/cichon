"""Cliente leve para persistência opcional no Supabase (plano gratuito via REST)."""

import json
import os
import urllib.error
import urllib.request
from typing import Any

from app.models import BatchReviewReport


def _get_supabase_config() -> tuple[str, str] | None:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key:
        return None
    return url, key


def is_supabase_configured() -> bool:
    """Indica se as variáveis SUPABASE_URL e SUPABASE_KEY estão configuradas."""
    return _get_supabase_config() is not None


def _post_rest(url: str, key: str, table: str, payload: Any) -> Any:
    endpoint = f"{url}/rest/v1/{table}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        method="POST",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        },
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else None


def save_batch_to_supabase(batch: BatchReviewReport, source: str = "xml") -> bool:
    """Salva o lote e seus relatórios no Supabase quando configurado.

    Retorna True se persistido com sucesso, False caso contrário.
    """
    config = _get_supabase_config()
    if config is None:
        return False

    url, key = config
    try:
        inserted = _post_rest(
            url,
            key,
            "review_batches",
            {
                "source": source,
                "total_files": batch.total_files,
                "approved_count": batch.approved_count,
                "warning_count": batch.warning_count,
                "rejected_count": batch.rejected_count,
                "total_issues": batch.total_issues,
            },
        )
        if not inserted or not isinstance(inserted, list):
            return False
        batch_id = inserted[0].get("id")
        if not batch_id:
            return False

        reports_payload = [
            {
                "batch_id": batch_id,
                "filename": r.filename,
                "document_type": r.document_type,
                "status": r.status,
                "emitter_document": r.summary.emitter_document,
                "total_value": r.summary.total_value,
                "issues_count": len(r.issues),
                "report_json": r.model_dump(mode="json"),
            }
            for r in batch.reports
        ]
        if reports_payload:
            _post_rest(url, key, "review_reports", reports_payload)
        return True
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        return False
