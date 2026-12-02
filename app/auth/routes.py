"""Rotas de cadastro, login, logout e recuperação de senha."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from app.auth import db
from app.auth.email_utils import send_password_reset_email
from app.auth.models import (
    AuthMessage,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.auth.session import clear_session_cookie, create_session_cookie, get_user_id_from_request

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Resposta genérica para não revelar se um email está cadastrado ou não.
GENERIC_FORGOT_MESSAGE = (
    "Se este email estiver cadastrado, você receberá as instruções de redefinição em instantes."
)


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: RegisterRequest) -> UserOut:
    if db.email_exists(payload.email):
        raise HTTPException(status_code=409, detail="Este email já está cadastrado.")

    user_id = db.create_user(payload.name, payload.email, payload.password, payload.whatsapp)
    user = db.get_user_by_id(user_id)
    return UserOut(id=user["id"], name=user["name"], email=user["email"], whatsapp=user["whatsapp"])


@router.post("/login", response_model=UserOut)
def login(payload: LoginRequest, response: Response) -> UserOut:
    user = db.get_user_by_email(payload.email)
    if user is None or not db.verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email ou senha inválidos.")

    create_session_cookie(response, user["id"])
    return UserOut(id=user["id"], name=user["name"], email=user["email"], whatsapp=user["whatsapp"])


@router.post("/logout", response_model=AuthMessage)
def logout(response: Response) -> AuthMessage:
    clear_session_cookie(response)
    return AuthMessage(message="Sessão encerrada.")


@router.get("/me", response_model=UserOut)
def me(request: Request) -> UserOut:
    user_id = get_user_id_from_request(request)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Não autenticado.")
    user = db.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Não autenticado.")
    return UserOut(id=user["id"], name=user["name"], email=user["email"], whatsapp=user["whatsapp"])


@router.post("/forgot-password", response_model=AuthMessage)
def forgot_password(payload: ForgotPasswordRequest) -> AuthMessage:
    user = db.get_user_by_email(payload.email)
    if user is not None:
        token = db.create_reset_token(user["id"])
        send_password_reset_email(user["email"], user["name"], token)
    # Sempre retorna a mesma mensagem, exista ou não o email, por segurança.
    return AuthMessage(message=GENERIC_FORGOT_MESSAGE)


@router.post("/reset-password", response_model=AuthMessage)
def reset_password(payload: ResetPasswordRequest) -> AuthMessage:
    reset = db.get_valid_reset(payload.token)
    if reset is None:
        raise HTTPException(status_code=400, detail="Link de redefinição inválido ou expirado.")

    db.update_password(reset["user_id"], payload.password)
    db.consume_reset_token(payload.token)
    return AuthMessage(message="Senha redefinida com sucesso. Você já pode fazer login.")
