import os

os.environ.setdefault("PDFHUB_DATABASE_URL", "sqlite+pysqlite:////tmp/pdfhub-tests.db")
os.environ.setdefault("PDFHUB_DATA_DIR", "/tmp/pdfhub-test-data")
os.environ.setdefault("PDFHUB_API_KEY_PEPPER", "ci-test-pepper-change-me")
os.environ.setdefault("PDFHUB_ADMIN_API_KEY", "pdfh_ci_admin_key_change_me")
os.environ.setdefault("PDFHUB_WEBHOOK_MASTER_SECRET", "ci-webhook-master-secret-change-me")
os.environ.setdefault("PDFHUB_DOWNLOAD_SIGNING_SECRET", "ci-download-signing-secret-change-me-at-least-32")

import pytest
from app.db import Base, engine


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def assert_staged_routes_disabled():
    """Prove disabled routes are absent from runtime and schema.

    FastAPI 0.137+ includes router trees rather than flattening app.routes.
    The supported iterator includes schema-hidden routes too; do not ignore
    wrappers or rely on OpenAPI alone. Check every concrete staged method/path
    by an actual request as well.
    """
    from fastapi.routing import iter_route_contexts
    from fastapi.testclient import TestClient

    def check(app, staged_router, matches_path):
        registered = {route.path for route in iter_route_contexts(app.routes)}
        assert not any(matches_path(path) for path in registered)
        assert not any(matches_path(path) for path in app.openapi()["paths"])
        staged_endpoints = {
            (method, route.path)
            for route in iter_route_contexts(staged_router.routes)
            if matches_path(route.path)
            for method in route.methods
        }
        assert staged_endpoints, "No declared staged endpoint was tested"
        client = TestClient(app)
        try:
            for method, path in sorted(staged_endpoints):
                assert "{" not in path, f"Expected concrete endpoint: {path}"
                response = client.request(method, path, follow_redirects=False)
                assert response.status_code == 404, (method, path, response.status_code)
        finally:
            client.close()

    return check
