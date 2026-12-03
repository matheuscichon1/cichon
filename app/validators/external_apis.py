"""Consultas a APIs públicas gratuitas (BrasilAPI CNPJ e IBGE Localidades) com cache em memória."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import httpx


@lru_cache(maxsize=512)
def lookup_cnpj_brasilapi(cnpj: str) -> dict[str, Any] | None:
    """Consulta situação cadastral e UF de um CNPJ na BrasilAPI (timeout curto e fallback seguro)."""
    digits = "".join(ch for ch in (cnpj or "") if ch.isdigit())
    if len(digits) != 14:
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"https://brasilapi.com.br/api/cnpj/v1/{digits}")
            if resp.status_code != 200:
                return None
            data = resp.json()
            return {
                "cnpj": digits,
                "razao_social": data.get("razao_social"),
                "situacao_cadastral": data.get("descricao_situacao_cadastral"),
                "uf": data.get("uf"),
                "municipio": data.get("municipio"),
                "cnae_fiscal": data.get("cnae_fiscal"),
            }
    except Exception:
        return None


@lru_cache(maxsize=1024)
def lookup_municipio_ibge(cmun: str) -> dict[str, Any] | None:
    """Valida código IBGE de município (7 dígitos) na API oficial do IBGE."""
    digits = "".join(ch for ch in (cmun or "") if ch.isdigit())
    if len(digits) != 7:
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"https://servicodados.ibge.gov.br/api/v1/localidades/municipios/{digits}")
            if resp.status_code != 200:
                return None
            data = resp.json()
            if not isinstance(data, dict) or not data.get("id"):
                return None
            uf = (
                data.get("microrregiao", {})
                .get("mesorregiao", {})
                .get("UF", {})
                .get("sigla")
            )
            return {
                "codigo_ibge": str(data.get("id")),
                "nome": data.get("nome"),
                "uf": uf,
            }
    except Exception:
        return None


@lru_cache(maxsize=1024)
def lookup_cep_brasilapi(cep: str) -> dict[str, Any] | None:
    """Consulta endereço, cidade e UF de um CEP (8 dígitos) na BrasilAPI v2."""
    digits = "".join(ch for ch in (cep or "") if ch.isdigit())
    if len(digits) != 8:
        return None
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"https://brasilapi.com.br/api/cep/v2/{digits}")
            if resp.status_code != 200:
                return None
            data = resp.json()
            return {
                "cep": digits,
                "state": data.get("state"),
                "city": data.get("city"),
                "neighborhood": data.get("neighborhood"),
                "street": data.get("street"),
            }
    except Exception:
        return None
