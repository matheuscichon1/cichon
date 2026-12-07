"""Rotas unificadas de chat, streaming SSE, histórico de sessões e anexos XML."""

from __future__ import annotations

import json
from typing import Iterator

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.agent.orchestrator import run_chat_turn
from app.agent.schemas import (
    ChatRequest,
    ChatResponse,
    RichBlock,
    SessionRenameRequest,
    ToolEvent,
)
from app.agent.store import (
    create_chat_session,
    delete_chat_session,
    get_chat_session,
    list_chat_sessions,
    save_chat_attachment,
    update_chat_session_title,
)
from app.dependencies import require_current_user
from app.governance import save_ai_audit_log

router = APIRouter(prefix="/api/chat", tags=["Agente Chat-First"])

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
ALLOWED_ATTACHMENT_EXTS = (
    ".xml", ".zip", ".pdf", ".txt", ".md", ".csv", ".json",
    ".log", ".yaml", ".yml", ".html", ".docx", ".xlsx",
    ".png", ".jpg", ".jpeg", ".webp",
)


@router.get("/sessions")
def get_sessions(user_id: int = Depends(require_current_user)):
    """Lista todas as sessões de conversa do usuário autenticado."""
    return {"items": list_chat_sessions(user_id)}


@router.post("/sessions")
def new_session(user_id: int = Depends(require_current_user)):
    """Cria uma nova sessão de conversa vazia."""
    return create_chat_session(user_id)


@router.get("/sessions/{session_id}")
def get_session_detail(session_id: str, user_id: int = Depends(require_current_user)):
    """Retorna uma sessão e todas as suas mensagens persistidas."""
    session = get_chat_session(user_id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada.")
    return session


@router.patch("/sessions/{session_id}")
def rename_session(
    session_id: str,
    payload: SessionRenameRequest,
    user_id: int = Depends(require_current_user),
):
    """Renomeia uma sessão de conversa."""
    if not update_chat_session_title(user_id, session_id, payload.title):
        raise HTTPException(status_code=404, detail="Conversa não encontrada ou título inválido.")
    return {"status": "ok", "id": session_id, "title": payload.title.strip()[:80]}


@router.delete("/sessions/{session_id}")
def remove_session(session_id: str, user_id: int = Depends(require_current_user)):
    """Remove uma sessão de conversa do usuário autenticado."""
    if not delete_chat_session(user_id, session_id):
        raise HTTPException(status_code=404, detail="Conversa não encontrada.")
    return {"status": "ok"}


@router.post("/attachments")
async def upload_chat_attachments(
    files: list[UploadFile] = File(..., description="Arquivos multi-formato (XML, PDF, JSON, CSV, TXT, DOCX, XLSX, imagens)"),
    session_id: str | None = None,
    user_id: int = Depends(require_current_user),
):
    """Recebe anexos multi-formato diretamente pela barra de input do chat."""
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo.")

    saved = []
    for upload in files:
        fname = upload.filename or "anexo.txt"
        lower_name = fname.lower()
        if not lower_name.endswith(ALLOWED_ATTACHMENT_EXTS):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Formato não suportado em '{fname}'. Formatos aceitos: "
                    "XML, ZIP, PDF, TXT, MD, CSV, JSON, DOCX, XLSX, PNG, JPG e WEBP."
                ),
            )
        content = await upload.read()
        if len(content) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(status_code=413, detail=f"Arquivo '{fname}' excede o limite de 10 MB.")
        if not content:
            raise HTTPException(status_code=400, detail=f"Arquivo '{fname}' está vazio.")
        saved.append(
            save_chat_attachment(
                user_id=user_id,
                filename=fname,
                content_type=upload.content_type or "application/octet-stream",
                content_bytes=content,
                session_id=session_id,
            )
        )
    return {"items": saved}


@router.post("", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    user_id: int = Depends(require_current_user),
) -> ChatResponse:
    """Endpoint unificado síncrono do Agente Fiscal."""
    if not payload.message.strip() and not payload.attachment_ids:
        raise HTTPException(status_code=400, detail="Envie uma mensagem ou anexe um arquivo XML.")

    res = run_chat_turn(
        user_id=user_id,
        message=payload.message,
        session_id=payload.session_id,
        attachment_ids=payload.attachment_ids,
    )
    save_ai_audit_log(
        empresa_id=res.empresa_id,
        usuario_id=user_id,
        conversa_id=res.session_id,
        prompt_usuario=payload.message,
        tools_executadas=res.tools_executadas,
        latencia_ms=res.latencia_ms,
    )
    return ChatResponse(
        session_id=res.session_id,
        session_title=res.session_title,
        message_id=res.message_id,
        reply=res.reply,
        tool_events=[ToolEvent(**ev) for ev in res.tool_events],
        rich_blocks=[RichBlock(**b) for b in res.rich_blocks],
        followups=res.followups,
        model_used=res.model_used,
    )


@router.post("/stream")
def chat_stream_endpoint(
    payload: ChatRequest,
    user_id: int = Depends(require_current_user),
):
    """Endpoint SSE do Agente Fiscal emitindo status de tools, blocos ricos e streaming de texto."""
    if not payload.message.strip() and not payload.attachment_ids:
        raise HTTPException(status_code=400, detail="Envie uma mensagem ou anexe um arquivo XML.")

    def event_generator() -> Iterator[str]:
        events_queue: list[tuple[str, dict]] = []

        def on_event(ev_name: str, ev_data: dict) -> None:
            events_queue.append((ev_name, ev_data))

        res = run_chat_turn(
            user_id=user_id,
            message=payload.message,
            session_id=payload.session_id,
            attachment_ids=payload.attachment_ids,
            on_event=on_event,
        )
        save_ai_audit_log(
            empresa_id=res.empresa_id,
            usuario_id=user_id,
            conversa_id=res.session_id,
            prompt_usuario=payload.message,
            tools_executadas=res.tools_executadas,
            latencia_ms=res.latencia_ms,
        )
        for ev_name, ev_data in events_queue:
            yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"

        done_payload = {
            "session_id": res.session_id,
            "session_title": res.session_title,
            "message_id": res.message_id,
            "reply": res.reply,
            "tool_events": res.tool_events,
            "rich_blocks": res.rich_blocks,
            "followups": res.followups,
            "model_used": res.model_used,
        }
        yield f"event: done\ndata: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
