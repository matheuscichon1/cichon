"""Dependências compartilhadas da aplicação FastAPI."""

from fastapi import HTTPException, Request

from app.auth.session import get_user_id_from_request


def get_optional_user_id(request: Request) -> int | None:
    """Retorna o ID do usuário autenticado ou None."""
    return get_user_id_from_request(request)


def require_current_user(request: Request) -> int:
    """Garante que a requisição pertence a um usuário autenticado."""
    user_id = get_user_id_from_request(request)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Faça login para acessar este recurso.")
    return user_id
