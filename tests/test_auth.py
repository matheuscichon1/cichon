"""Testes do fluxo de cadastro, login e recuperação de senha."""

import uuid

from fastapi.testclient import TestClient

from app.auth import db as auth_db
from app.main import app


def _new_email() -> str:
    return f"user-{uuid.uuid4().hex}@example.com"


def test_register_login_and_me():
    client = TestClient(app)
    email = _new_email()

    register = client.post(
        "/api/auth/register",
        json={"name": "Maria Silva", "email": email, "whatsapp": "11999999999", "password": "senha1234"},
    )
    assert register.status_code == 201
    assert register.json()["email"] == email

    duplicate = client.post(
        "/api/auth/register",
        json={"name": "Outra Maria", "email": email, "whatsapp": "11999999999", "password": "outrasenha"},
    )
    assert duplicate.status_code == 409

    bad_login = client.post("/api/auth/login", json={"email": email, "password": "errada"})
    assert bad_login.status_code == 401

    login = client.post("/api/auth/login", json={"email": email, "password": "senha1234"})
    assert login.status_code == 200

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == "Maria Silva"

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200

    me_after_logout = client.get("/api/auth/me")
    assert me_after_logout.status_code == 401


def test_forgot_and_reset_password_flow():
    client = TestClient(app)
    email = _new_email()

    client.post(
        "/api/auth/register",
        json={"name": "João Souza", "email": email, "whatsapp": "11999999999", "password": "senhaantiga"},
    )

    forgot = client.post("/api/auth/forgot-password", json={"email": email})
    assert forgot.status_code == 200

    # Em modo de desenvolvimento (sem SMTP configurado) não há como capturar o
    # link enviado por email a partir da API pública, então geramos o token
    # diretamente pela camada de dados para validar o fluxo de reset.
    user = auth_db.get_user_by_email(email)
    token = auth_db.create_reset_token(user["id"])

    reset = client.post(
        "/api/auth/reset-password",
        json={"token": token, "password": "senhanova123"},
    )
    assert reset.status_code == 200

    # Token não pode ser reutilizado.
    reset_again = client.post(
        "/api/auth/reset-password",
        json={"token": token, "password": "outraSenha123"},
    )
    assert reset_again.status_code == 400

    old_password_login = client.post(
        "/api/auth/login", json={"email": email, "password": "senhaantiga"}
    )
    assert old_password_login.status_code == 401

    new_password_login = client.post(
        "/api/auth/login", json={"email": email, "password": "senhanova123"}
    )
    assert new_password_login.status_code == 200


def test_forgot_password_does_not_reveal_unknown_email():
    client = TestClient(app)
    known = client.post("/api/auth/forgot-password", json={"email": _new_email()})
    unknown = client.post("/api/auth/forgot-password", json={"email": _new_email()})
    assert known.status_code == unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"]
