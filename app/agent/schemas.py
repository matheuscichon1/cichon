"""Schemas Pydantic do Orquestrador de Chat e Rich UI Blocks."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolResponse(BaseModel):
    """Contrato estrito de retorno das tools visuais do agente."""

    model_config = ConfigDict(extra="forbid")

    llm_context: dict[str, Any]
    ui_blocks: list[dict[str, Any]]


class RichBlock(BaseModel):
    """Bloco visual estruturado retornado por tools para renderização rica no chat."""

    type: Literal[
        "kpi_grid",
        "kpi_row",
        "table",
        "badges",
        "issue_list",
        "alert",
        "alert_banner",
        "legal_citation",
        "chart",
        "action_confirm",
        "file_download",
        "detail_card",
    ]
    title: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    severity: str | None = None
    description: str | None = None
    action_query: str | None = None
    columns: list[dict[str, Any]] | None = None
    rows: list[dict[str, Any]] | None = None
    norma: str | None = None
    dispositivo: str | None = None
    vigencia_badge: dict[str, str] | None = None
    abrangencia: str | None = None
    resumo_pratico: str | None = None
    texto_literal: str | None = None
    url_oficial: str | None = None


class ToolEvent(BaseModel):
    """Registro de execução determinística de uma tool durante o turno."""

    tool: str
    status_label: str
    ok: bool = True
    summary: str = ""


class ChatAttachmentRef(BaseModel):
    """Referência a um arquivo XML/ZIP previamente anexado na sessão."""

    id: str
    filename: str
    size_bytes: int = 0


class ChatRequest(BaseModel):
    """Payload unificado para conversação com o Agente Fiscal."""

    message: str = ""
    session_id: str | None = None
    attachment_ids: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    """Resposta completa do agente com texto Markdown, blocos ricos e continuações."""

    session_id: str
    session_title: str
    message_id: int
    reply: str
    tool_events: list[ToolEvent] = Field(default_factory=list)
    rich_blocks: list[RichBlock] = Field(default_factory=list)
    followups: list[str] = Field(default_factory=list)
    model_used: str = "deterministic"


class SessionRenameRequest(BaseModel):
    title: str
