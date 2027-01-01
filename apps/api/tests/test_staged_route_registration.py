"""Regression for schema-hidden and nested included-router route detection."""
import pytest
from fastapi import APIRouter, FastAPI


def test_staged_route_guard_detects_schema_hidden_nested_routes(assert_staged_routes_disabled):
    staged_router = APIRouter(prefix="/staged")

    @staged_router.post("/hidden", include_in_schema=False)
    def hidden():
        return {"status": "unexpectedly enabled"}

    app = FastAPI()
    match = lambda path: path.startswith("/staged/")
    assert_staged_routes_disabled(app, staged_router, match)
    nested = APIRouter()
    nested.include_router(staged_router)
    app.include_router(nested)
    assert not any(match(path) for path in app.openapi()["paths"])
    with pytest.raises(AssertionError):
        assert_staged_routes_disabled(app, staged_router, match)
