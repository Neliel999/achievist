"""Shared response-model building blocks (issue #96).

Coercion helpers and tiny shapes shared by several domains live here, not
copied per-file; domain modules import them from here.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator

# SUM() over zero rows is NULL; the API has always reported that as 0.
NonNullInt = Annotated[int, BeforeValidator(lambda v: 0 if v is None else v)]

# Same for the ROUND(AVG(...)) aggregates over zero rows: always 0.0, never null.
NonNullFloat = Annotated[float, BeforeValidator(lambda v: 0.0 if v is None else v)]


class StatusOk(BaseModel):
    """The {"status": "ok"} acknowledgement body of the mutation routes."""

    status: Literal["ok"]
