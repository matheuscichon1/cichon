"""Schemas Pydantic para rotas corporativas (API Keys e Multi-CNPJ)."""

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
