"""Schemas Pydantic para rotas corporativas (API Keys e Multi-CNPJ)."""

from typing import Literal

from pydantic import BaseModel


class ApiKeyCreate(BaseModel):
    name: str = "ERP Principal"


class CompanyCreate(BaseModel):
    cnpj: str
    razao_social: str
    uf: str = "SP"
    regime_tributario: str = "Simples Nacional"
    atividade_principal: str = ""
    regras_especificas: str = ""
    access_profile: Literal["ADMIN", "OPERADOR_FISCAL", "CONSULTA"] = "ADMIN"
