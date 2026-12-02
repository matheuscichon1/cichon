"""Rotas de base de conhecimento e assistente de IA fiscal."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import require_current_user
from app.scrapers.faq_scraper import answer_fiscal_question, list_faqs

router = APIRouter(prefix="/api/ai", tags=["IA Fiscal"])


class AiQuestionRequest(BaseModel):
    question: str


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
    """Responde dúvidas fiscais com base nos erros e FAQs populados."""
    return answer_fiscal_question(payload.question)
