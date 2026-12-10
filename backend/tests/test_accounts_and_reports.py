from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app import alerts
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Audit, Issue, Page, Project, utcnow
from app.security import login_limiter
from app.worker import enqueue_due_audits
from tests.test_api import client, register  # noqa: F401  (client is a fixture)

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def fresh_limiter():
    login_limiter._failures.clear()


async def test_login_required(client):
    for method, path in [("GET", "/api/projects"), ("GET", "/api/audits/1"), ("GET", "/api/audits/1/report.pdf"),
                         ("GET", "/api/auth/me")]:
        assert (await client.request(method, path)).status_code == 401


async def test_register_login_logout(client):
    await register(client)
    assert (await client.get("/api/auth/me")).json()["email"] == "owner@example.com"
    r = await client.post("/api/auth/register", json={"email": "OWNER@example.com", "password": PASSWORD})
    assert r.status_code == 409
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401
    bad = await client.post("/api/auth/login", json={"email": "owner@example.com", "password": "nope"})
    assert bad.status_code == 401
    good = await client.post("/api/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert good.status_code == 200 and "HttpOnly" in good.headers["set-cookie"]


async def test_short_password_and_login_limit(client):
    r = await client.post("/api/auth/register", json={"email": "a@b.co", "password": "short"})
    assert r.status_code == 422
    codes = [(await client.post("/api/auth/login", json={"email": "a@b.co", "password": "x"})).status_code
             for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


async def test_registration_can_be_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_registration", False)
    await register(client)  # the very first account is always allowed
    r = await client.post("/api/auth/register", json={"email": "b@example.com", "password": PASSWORD})
    assert r.status_code == 403


async def test_other_websites_cannot_post(client):
    r = await client.post("/api/auth/login", headers={"Origin": "https://evil.example"},
                          json={"email": "a@b.co", "password": "x"})
    assert r.status_code == 403


async def _two_audits(project_id: int) -> tuple[int, int]:
    """Insert two finished audits: the second fixes one issue and adds a critical one."""
    async with SessionLocal() as s:
        ids = []
        for score, rules in [(90, [("title_missing", "critical"), ("h1_missing", "warning")]),
                             (70, [("h1_missing", "warning"), ("page_5xx", "critical")])]:
            audit = Audit(project_id=project_id, status="completed", max_pages=5, max_depth=1, score=score,
                          pages_crawled=1, category_scores={"meta": score}, finished_at=utcnow())
            s.add(audit)
            await s.flush()
            page = Page(audit_id=audit.id, url="https://example.com/", final_url="https://example.com/<b>",
                        depth=0, status_code=200)
            s.add(page)
            await s.flush()
            s.add_all(Issue(audit_id=audit.id, page_id=page.id, rule_id=r, category="meta", severity=sev,
                            message=r) for r, sev in rules)
            ids.append(audit.id)
        await s.commit()
    return ids[0], ids[1]


async def _project(client) -> int:
    await register(client)
    r = await client.post("/api/projects", json={"name": "Site <x>", "root_url": "https://8.8.8.8/"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_compare_pdf_and_isolation(client):
    project_id = await _project(client)
    first, second = await _two_audits(project_id)

    change = (await client.get(f"/api/audits/{second}/compare")).json()
    assert change["score_change"] == -20 and change["unchanged"] == 1
    assert [i["rule_id"] for i in change["fixed"]] == ["title_missing"]
    assert [i["rule_id"] for i in change["new"]] == ["page_5xx"]
    assert (await client.get(f"/api/audits/{first}/compare")).status_code == 404

    pdf = await client.get(f"/api/audits/{second}/report.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Another user sees none of it.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
        await register(other, "intruder@example.com")
        assert (await other.get("/api/projects")).json() == []
        for path in (f"/api/projects/{project_id}", f"/api/audits/{second}", f"/api/audits/{second}/pages",
                     f"/api/audits/{second}/report.csv", f"/api/audits/{second}/report.pdf",
                     f"/api/audits/{second}/compare"):
            assert (await other.get(path)).status_code == 404, path
        assert (await other.delete(f"/api/projects/{project_id}")).status_code == 404
        assert (await other.post(f"/api/projects/{project_id}/audits", json={})).status_code == 404


async def test_audit_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_audits_per_hour", 1)
    project_id = await _project(client)
    assert (await client.post(f"/api/projects/{project_id}/audits", json={})).status_code == 202
    async with SessionLocal() as s:
        await s.execute(update(Audit).values(status="failed"))
        await s.commit()
    assert (await client.post(f"/api/projects/{project_id}/audits", json={})).status_code == 429


async def test_schedule_enqueues_once(client):
    project_id = await _project(client)
    r = await client.put(f"/api/projects/{project_id}/schedule",
                         json={"schedule": "daily", "device": "mobile", "max_pages": 7})
    assert r.status_code == 200 and r.json()["next_run_at"]

    await enqueue_due_audits()  # not due yet
    async with SessionLocal() as s:
        assert (await s.scalars(select(Audit))).all() == []
        await s.execute(update(Project).values(next_run_at=utcnow() - timedelta(minutes=1)))
        await s.commit()
    await enqueue_due_audits()
    await enqueue_due_audits()
    async with SessionLocal() as s:
        audits = (await s.scalars(select(Audit))).all()
    assert [(a.device, a.max_pages) for a in audits] == [("mobile", 7)]

    off = await client.put(f"/api/projects/{project_id}/schedule", json={"schedule": "off"})
    assert off.json()["next_run_at"] is None


async def test_alert_email_when_worse(client, monkeypatch):
    sent = []
    monkeypatch.setattr(alerts, "send_email", lambda to, subject, body: sent.append((to, subject, body)))
    project_id = await _project(client)
    first, second = await _two_audits(project_id)

    assert not await alerts.send_alert_if_worse(second)  # alerts are off
    await client.put(f"/api/projects/{project_id}/schedule", json={"schedule": "off", "alerts_enabled": True})
    assert not await alerts.send_alert_if_worse(first)  # nothing to compare with
    assert await alerts.send_alert_if_worse(second)
    to, subject, body = sent[0]
    assert to == "owner@example.com" and "90 -> 70" in body and "server error" in body.lower()
