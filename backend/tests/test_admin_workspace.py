"""Unified administrator workspace (/admin/<section>): the page is served for every section path, old direct URLs
still work, and each section's API keeps its own role enforcement (the workspace adds no permission)."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import authorize

PAGES = ["/", "/admin", "/kitchen", "/inspect", "/device", "/about", "/order/abc",
         *(f"/admin/{s}" for s in ("overview", "analytics", "menu", "inspector", "kitchen", "tables", "requests",
                                   "devices", "usage", "settings"))]

# Each workspace section's API and the roles the server allows (app/auth.py). Kitchen must never reach an
# administrator-only section; service staff are refused the workspace's admin data too.
SECTION_APIS = [
    ("GET", "/api/v1/admin/summary", {"admin"}),
    ("GET", "/api/v1/admin/analytics", {"admin"}),
    ("GET", "/api/v1/admin/menu", {"admin", "kitchen", "service"}),
    ("GET", "/api/v1/inspector/sessions", {"admin"}),
    ("GET", "/api/v1/orders", {"admin", "kitchen", "service"}),
    ("GET", "/api/v1/staff-requests", {"admin", "kitchen", "service"}),
    ("GET", "/api/v1/devices", {"admin"}),
    ("GET", "/api/v1/admin/restaurant", {"admin", "kitchen", "service"}),
]


@pytest.fixture
def served(settings):
    dist = settings.frontend
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    with TestClient(create_app(replace(settings, inspector=True), clock=lambda: None)) as client:
        yield client, settings


@pytest.mark.parametrize("path", PAGES)
def test_every_workspace_and_legacy_path_serves_the_app(served, path):
    client, _ = served
    response = client.get(path)
    assert response.status_code == 200
    assert "id=root" in response.text


def test_page_paths_do_not_shadow_the_api(served):
    client, _ = served
    assert client.get("/api/v1/admin/menu").status_code == 401  # still the API, still protected


@pytest.mark.parametrize("role", ["admin", "kitchen", "service"])
def test_section_apis_keep_role_enforcement(served, role):
    client, settings = served
    authorize(client, settings, role=role)
    for method, path, roles in SECTION_APIS:
        status = client.request(method, path).status_code
        assert (status == 200) == (role in roles), (role, path, status)
        if role not in roles:
            assert status == 403, (role, path, status)


def test_anonymous_requests_are_refused(served):
    client, _ = served
    for method, path, _roles in SECTION_APIS:
        assert client.request(method, path).status_code == 401, path


def test_one_admin_sign_in_serves_every_section(served):
    """A single cookie session (the browser's path) reaches every administrator API without signing in again."""
    client, settings = served
    authorize(client, settings)  # creates the account; then sign in with a cookie only, like the browser
    client.headers.pop("Authorization")
    assert client.post("/api/v1/staff/login", json={"username": "test-admin",
                                                    "password": "correct horse battery"}).status_code == 200
    for method, path, _roles in SECTION_APIS:
        assert client.request(method, path, headers={"X-Requested-With": "dineflow"}).status_code == 200, path
