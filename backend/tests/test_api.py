import httpx
import pytest

from app.config import settings
from app.db import Base, engine
from app.main import app
from app.worker import claim_next_audit, run_audit
from tests.local_site import start_test_site


@pytest.fixture
async def client():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await engine.dispose()


async def register(c, email="owner@example.com"):
    r = await c.post("/api/auth/register", json={"email": email, "password": "correct horse battery"})
    assert r.status_code == 201, r.text
    return r.json()


async def test_health(client):
    assert (await client.get("/api/health")).json() == {"status": "ok"}


async def test_rejects_private_and_bad_urls(client):
    await register(client)
    r = await client.post("/api/projects", json={"name": "x", "root_url": "http://127.0.0.1:8000"})
    assert r.status_code == 400
    r = await client.post("/api/projects", json={"name": "x", "root_url": "ftp://example.com"})
    assert r.status_code == 422


async def test_missing_records_404(client):
    await register(client)
    assert (await client.get("/api/projects/999")).status_code == 404
    assert (await client.get("/api/audits/999")).status_code == 404


async def test_full_audit_flow(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_private_networks", True)
    await register(client)
    server, site = start_test_site()
    try:
        r = await client.post("/api/projects", json={"name": "Test site", "root_url": site})
        assert r.status_code == 201
        project_id = r.json()["id"]

        r = await client.post(f"/api/projects/{project_id}/audits", json={"max_pages": 20, "max_depth": 3})
        assert r.status_code == 202
        audit_id = r.json()["id"]
        assert r.json()["status"] == "queued"

        # A second audit while one is queued is refused.
        r = await client.post(f"/api/projects/{project_id}/audits", json={})
        assert r.status_code == 409

        assert await claim_next_audit() == audit_id
        assert await claim_next_audit() is None  # nothing left to claim
        await run_audit(audit_id)
    finally:
        server.shutdown()

    audit = (await client.get(f"/api/audits/{audit_id}")).json()
    assert audit["status"] == "completed", audit["error"]
    assert 0 <= audit["score"] < 100
    assert audit["issue_counts"]["critical"] > 0
    assert audit["broken_links"] >= 3  # /missing, /error, /loop-a
    assert set(audit["category_scores"]) == {"meta", "content", "links", "performance", "technical"}

    pages = (await client.get(f"/api/audits/{audit_id}/pages", params={"sort": "issues"})).json()
    assert pages["total"] >= 6
    errors = (await client.get(f"/api/audits/{audit_id}/pages", params={"status": "client_error"})).json()
    assert [p["status_code"] for p in errors["items"]] == [404]

    page_id = pages["items"][0]["id"]
    detail = (await client.get(f"/api/audits/{audit_id}/pages/{page_id}")).json()
    assert detail["issue_count"] == len(detail["issues"]) > 0

    groups = (await client.get(f"/api/audits/{audit_id}/issue-groups")).json()
    assert groups[0]["severity"] == "critical"
    assert {"title_duplicate", "broken_internal_link", "redirect_loop"} <= {g["rule_id"] for g in groups}
    sitemap = next(g for g in groups if g["rule_id"] == "sitemap_missing")
    assert sitemap["site_wide"] and sitemap["pages_affected"] == 0

    issues = (await client.get(f"/api/audits/{audit_id}/issues",
                               params={"rule_id": "title_duplicate"})).json()
    assert issues["total"] == 2

    broken = (await client.get(f"/api/audits/{audit_id}/links", params={"broken": True})).json()
    assert broken["total"] >= 3

    csv = await client.get(f"/api/audits/{audit_id}/report.csv")
    assert csv.headers["content-type"].startswith("text/csv")
    assert "Duplicate title" in csv.text

    projects = (await client.get("/api/projects")).json()
    assert projects[0]["latest_audit"]["id"] == audit_id

    assert (await client.delete(f"/api/projects/{project_id}")).status_code == 204
    assert (await client.get(f"/api/audits/{audit_id}")).status_code == 404
