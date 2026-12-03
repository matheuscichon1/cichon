"""Rotas de base de conhecimento e assistente de IA fiscal."""

import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.db import get_conn
from app.data.fiscal_tables import search_cfop, search_ncm, search_nfse_services, search_reforma
from app.dependencies import require_current_user
from app.models import BatchReviewReport
from app.scrapers.faq_scraper import answer_fiscal_question, list_faqs

router = APIRouter(prefix="/api/ai", tags=["IA Fiscal"])


class AiQuestionRequest(BaseModel):
    question: str
    history: list[dict[str, str]] = []


class SuggestCodesRequest(BaseModel):
    description: str


class AiFeedbackRequest(BaseModel):
    question: str
    answer: str
    helpful: bool


@router.get("/faqs")
def get_ai_faqs(
    q: str = "",
    category: str = "ALL",
    _: int = Depends(require_current_user),
):
    """Lista erros e perguntas frequentes da base de conhecimento."""
    return {"items": list_faqs(query=q, category=category)}


@router.post("/ask")
def ask_ai(
    payload: AiQuestionRequest,
    _: int = Depends(require_current_user),
):
    """Responde dúvidas fiscais com base nos erros, tabelas, legislação e histórico."""
    context_prefix = ""
    if payload.history:
        last_turns = payload.history[-3:]
        context_prefix = " ".join(t.get("content", "") for t in last_turns if t.get("role") == "user").strip()
    full_q = f"{context_prefix} {payload.question}".strip() if context_prefix else payload.question
    return answer_fiscal_question(full_q)


@router.post("/explain-review")
def explain_review_with_ai(
    report: BatchReviewReport,
    _: int = Depends(require_current_user),
):
    """Traduz os erros e alertas de um BatchReviewReport em um plano de ação passo a passo."""
    steps: list[str] = []
    for doc in report.reports:
        if not doc.issues:
            steps.append(f"**{doc.filename}**: Documento aprovado sem inconsistências.")
            continue
        lines = [f"**{doc.filename} ({doc.document_type.upper()} — {doc.status.upper()})**:"]
        for idx, issue in enumerate(doc.issues[:10], start=1):
            sug = f" → *Como corrigir:* {issue.suggestion}" if issue.suggestion else ""
            loc = f" (`{issue.location}`)" if issue.location else ""
            lines.append(f"{idx}. **[{issue.severity.upper()}] {issue.code}**{loc}: {issue.message}{sug}")
        steps.append("\n".join(lines))
    return {"explanation": "\n\n".join(steps) or "Nenhum documento enviado."}


@router.post("/suggest-codes")
def suggest_fiscal_codes(
    payload: SuggestCodesRequest,
    _: int = Depends(require_current_user),
):
    """Sugere NCM, CFOP, serviço NFS-e (LC 116) e cClassTrib/cIndOp a partir da descrição do item."""
    q = payload.description.strip()
    return {
        "description": q,
        "ncm": search_ncm(query=q, use_live_api=False).get("items", [])[:5],
        "cfop": search_cfop(query=q)[:5],
        "nfse_services": search_nfse_services(query=q)[:5],
        "reforma": search_reforma(query=q)[:5],
    }


@router.post("/feedback")
def save_ai_feedback(
    payload: AiFeedbackRequest,
    user_id: int = Depends(require_current_user),
):
    """Registra avaliação (👍/👎) das respostas da IA para melhoria contínua."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                helpful INTEGER NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO ai_feedback (user_id, question, answer, helpful, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, payload.question, payload.answer[:1000], 1 if payload.helpful else 0, time.time()),
        )
    return {"status": "ok"}
