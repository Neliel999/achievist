"""Typed API contracts — one module per domain, mirroring app/routers/ (#96).

Routers declare `response_model=` from these modules, so Pydantic owns
coercion (NULL sums -> 0, Decimal -> float) and date serialization instead
of every handler hand-shaping plain dicts. The generated openapi.json
(committed at the repo root, kept honest by tests/test_openapi_schema.py)
is built from these models and feeds codegen (issue #26).

Convert one router per PR; tests/test_route_inventory.py asserts that
every converted route declares a response_model.
"""

from app.schemas.summary import PlatformSummary, Summary

__all__ = ["PlatformSummary", "Summary"]
