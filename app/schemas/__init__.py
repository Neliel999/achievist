"""Typed API contracts: Pydantic response models, one module per domain.

Routers declare ``response_model=`` from here (issue #96); handlers then
return plain data and Pydantic owns coercion and date serialization instead
of every handler hand-rolling ``int(... or 0)`` / ``.isoformat()``.

Keep this package free of business logic and DB access — it is the OpenAPI
contract: ``openapi.json`` at the repo root is generated from it and CI
fails when the committed file is stale (tests/test_openapi_schema.py).
"""
