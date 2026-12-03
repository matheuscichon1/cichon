"""Dependências compartilhadas da aplicação FastAPI."""

from fastapi import HTTPException, Request

from app.auth.session import get_user_id_from_request


def get_optional_user_id(request: Request) -> int | None:
    """Retorna o ID do usuário autenticado ou None."""
    return get_user_id_from_request(request)


def require_current_user(request: Request) -> int:
    """Garante que a requisição pertence a um usuário autenticado (via sessão ou X-API-Key)."""
    api_key = request.headers.get("X-API-Key")
    if api_key:
        from app.routers.enterprise import resolve_user_by_api_key

        key_user_id = resolve_user_by_api_key(api_key.strip())
        if key_user_id is not None:
            return key_user_id
        raise HTTPException(status_code=401, detail="X-API-Key inválida.")

    user_id = get_user_id_from_request(request)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Faça login para acessar este recurso.")
    return user_id
