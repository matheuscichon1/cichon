"""Perfis de acesso e trilha de auditoria do copiloto."""

from __future__ import annotations

from dataclasses import dataclass
import json
import time
from typing import Any

from app.auth.db import get_conn

PROFILES = ("ADMIN", "OPERADOR_FISCAL", "CONSULTA")
PROFILE_RANK = {"CONSULTA": 0, "OPERADOR_FISCAL": 1, "ADMIN": 2}

READ_ONLY_TOOLS = {
    "list_invoices",
    "lookup_cnpj",
    "consultar_legislacao_ativa",
    "consultar_impactos_legislativos",
    "auditar_xml_fiscal",
    "diagnosticar_retorno_sefaz",
}
OPERATOR_TOOLS = READ_ONLY_TOOLS | {"gerar_pacote_contabil", "gerar_danfe"}
TOOL_REQUIRED_PROFILE = {
    name: "CONSULTA" for name in READ_ONLY_TOOLS
} | {
    name: "OPERADOR_FISCAL" for name in OPERATOR_TOOLS - READ_ONLY_TOOLS
}


@dataclass(frozen=True)
class AccessContext:
    empresa_id: int | None
    profile: str


def get_access_context(user_id: int) -> AccessContext:
    """Resolve o perfil mais restritivo entre as empresas do usuário."""
    from app.routers.enterprise import _ensure_tables

    _ensure_tables()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, access_profile FROM companies WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
    if not rows:
        return AccessContext(empresa_id=None, profile="ADMIN")
    selected = min(
        rows,
        key=lambda row: PROFILE_RANK.get(str(row["access_profile"]), -1),
    )
    profile = str(selected["access_profile"])
    if profile not in PROFILES:
        profile = "CONSULTA"
    return AccessContext(empresa_id=int(selected["id"]), profile=profile)


def required_profile_for_tool(name: str) -> str | None:
    """Indica o perfil mínimo para uma ferramenta; demais tools são exclusivas do ADMIN."""
    return TOOL_REQUIRED_PROFILE.get(name, "ADMIN")


def profile_allows_tool(profile: str, name: str) -> bool:
    required = required_profile_for_tool(name)
    return PROFILE_RANK.get(profile, -1) >= PROFILE_RANK[required]


def require_admin(user_id: int) -> AccessContext:
    access = get_access_context(user_id)
    if access.profile != "ADMIN":
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Ação permitida somente para o perfil ADMIN.")
    return access


def save_ai_audit_log(
    *,
    empresa_id: int | None,
    usuario_id: int,
    conversa_id: str,
    prompt_usuario: str,
    tools_executadas: list[dict[str, Any]],
    latencia_ms: int,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO ai_audit_logs (
                empresa_id, usuario_id, conversa_id, prompt_usuario,
                tools_executadas, latencia_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                empresa_id,
                usuario_id,
                conversa_id,
                prompt_usuario,
                json.dumps(tools_executadas, ensure_ascii=False),
                max(0, latencia_ms),
                time.time(),
            ),
        )
