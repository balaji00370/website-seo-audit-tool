"""Settings and behaviour used when everything runs as one service (Render)."""

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import alerts
from app.config import Settings, settings
from app.crawler.crawler import CrawlResult, PageResult
from app.main import serve_dashboard
from app.worker import NothingToAudit, require_a_loaded_page


def test_provider_database_urls_get_the_async_driver():
    for url in ("postgres://u:p@host/db", "postgresql://u:p@host/db"):
        assert Settings(database_url=url).database_url == "postgresql+asyncpg://u:p@host/db"
    assert Settings(database_url="sqlite+aiosqlite:///x.db").database_url == "sqlite+aiosqlite:///x.db"


def test_dashboard_files_and_page_links(tmp_path):
    site = tmp_path / "static"
    site.mkdir()
    (site / "index.html").write_text("<title>dashboard</title>")
    (site / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")

    app = FastAPI()
    serve_dashboard(app, site)
    client = TestClient(app)

    assert client.get("/app.js").text == "console.log(1)"
    assert "dashboard" in client.get("/").text
    assert "dashboard" in client.get("/audits/3/compare").text
    assert "secret" not in client.get("/%2e%2e/secret.txt").text
    assert client.get("/api/missing").status_code == 404


def test_alert_goes_through_the_email_api_when_a_key_is_set(monkeypatch):
    sent = {}

    def fake_post(url, **kwargs):
        sent.update(url=url, **kwargs)
        return httpx.Response(201, request=httpx.Request("POST", url))

    monkeypatch.setattr(settings, "brevo_api_key", "test-key")
    monkeypatch.setattr(settings, "smtp_from", "alerts@example.com")
    monkeypatch.setattr(alerts.httpx, "post", fake_post)

    alerts.send_email("owner@example.com", "SEO alert\nfor Site", "body")

    assert sent["url"] == alerts.BREVO_URL
    assert sent["headers"] == {"api-key": "test-key"}
    assert sent["json"]["to"] == [{"email": "owner@example.com"}]
    assert sent["json"]["subject"] == "SEO alert for Site"


def test_a_site_that_only_returns_errors_gets_no_score():
    def result(status):
        page = PageResult(url="https://example.com/", final_url="https://example.com/", depth=0,
                          status_code=status, data=object())
        return CrawlResult(start_url="https://example.com/", pages=[page])

    require_a_loaded_page(result(200))
    with pytest.raises(NothingToAudit, match="HTTP 403"):
        require_a_loaded_page(result(403))
