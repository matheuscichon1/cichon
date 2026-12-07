"""Authenticated access to CAVOK dictionary metadata and format validation."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.data.cavok_dictionary import search_cavok_fields
from app.dependencies import require_current_user
from app.validators.cavok import validate_cavok_values


router = APIRouter(prefix="/api/cavok", tags=["Dicionário CAVOK"])


class CavokValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: str = Field(min_length=1, max_length=200)
    values: dict[str, Any]


@router.get("/dictionary")
def consult_cavok_dictionary(
    route: str | None = None,
    module: str | None = None,
    field: str | None = Query(default=None, max_length=100),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=500),
    _: int = Depends(require_current_user),
):
    """Search exact CAVOK field names, labels, routes, tables, and fiscal links."""
    return search_cavok_fields(
        route=route,
        module=module,
        field_name=field,
        query=q,
        limit=limit,
    )


@router.post("/dictionary/validate")
def validate_cavok_dictionary_values(
    request: CavokValidationRequest,
    _: int = Depends(require_current_user),
):
    """Validate supplied fiscal field formats; does not persist or send data to CAVOK."""
    return validate_cavok_values(request.route, request.values)
