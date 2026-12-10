"""Request and response models for the API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings
from app.crawler.url_safety import UnsafeURLError, validate_url_syntax


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=200)


class RegisterBody(Credentials):
    password: str = Field(min_length=8, max_length=200)


class UserOut(ORM):
    id: int
    email: str


class ScheduleUpdate(BaseModel):
    schedule: Literal["off", "daily", "weekly"]
    device: Literal["desktop", "mobile"] = "desktop"
    max_pages: int = Field(default=50, ge=1, le=settings.max_pages)
    max_depth: int = Field(default=3, ge=0, le=settings.max_depth)
    alerts_enabled: bool = False


class CompareIssue(BaseModel):
    rule_id: str
    title: str
    severity: str
    page_url: str | None
    message: str
    new_page: bool = False  # the older audit did not crawl this page


class Comparison(BaseModel):
    base: "AuditSummary"
    current: "AuditSummary"
    score_change: int
    new: list[CompareIssue]
    fixed: list[CompareIssue]
    unchanged: int
    not_rechecked: int  # old issues on pages the newer audit did not crawl


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    root_url: str = Field(max_length=2000)

    @field_validator("root_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        value = value.strip()
        if "://" not in value:
            value = "https://" + value
        try:
            return validate_url_syntax(value)
        except UnsafeURLError as exc:
            raise ValueError(str(exc)) from exc


class ProjectOut(ORM):
    id: int
    name: str
    root_url: str
    created_at: datetime
    schedule: str = "off"
    schedule_device: str = "desktop"
    schedule_max_pages: int = 50
    schedule_max_depth: int = 3
    next_run_at: datetime | None = None
    alerts_enabled: bool = False
    latest_audit: "AuditSummary | None" = None


class AuditCreate(BaseModel):
    device: Literal["desktop", "mobile"] = "desktop"
    max_pages: int = Field(default=50, ge=1, le=settings.max_pages)
    max_depth: int = Field(default=3, ge=0, le=settings.max_depth)


class AuditSummary(ORM):
    id: int
    project_id: int
    status: str
    device: str
    max_pages: int
    max_depth: int
    pages_crawled: int
    score: int | None
    category_scores: dict[str, int] | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AuditDetail(AuditSummary):
    root_url: str
    project_name: str
    issue_counts: dict[str, int]  # by severity
    category_counts: dict[str, int]  # issues by category
    broken_links: int
    avg_load_ms: int | None
    avg_lcp_ms: int | None
    avg_cls: float | None
    avg_tbt_ms: int | None


class PageOut(ORM):
    id: int
    url: str
    final_url: str
    status_code: int | None
    depth: int
    title: str | None
    meta_description: str | None
    canonical: str | None
    h1: str | None
    h1_count: int
    word_count: int
    image_count: int
    images_missing_alt: int
    is_indexable: bool
    ttfb_ms: int | None
    load_ms: int | None
    lcp_ms: int | None
    tbt_ms: int | None
    cls: float | None
    page_bytes: int | None
    request_count: int | None
    error: str | None
    issue_count: int = 0


class IssueOut(ORM):
    id: int
    page_id: int | None
    page_url: str | None = None
    rule_id: str
    category: str
    severity: str
    message: str
    details: dict | None


class PageDetail(PageOut):
    issues: list[IssueOut]


class RuleGroup(BaseModel):
    """All issues of one rule, for the grouped issues view."""
    rule_id: str
    title: str
    category: str
    severity: str  # the worst severity seen
    fix: str
    pages_affected: int
    site_wide: bool = False  # true when the issue applies to the whole site, not to pages


class LinkOut(ORM):
    id: int
    source_page_id: int
    source_url: str | None = None
    target_url: str
    is_internal: bool
    status_code: int | None
    redirect_hops: int
    final_url: str | None
    error: str | None


class RuleOut(BaseModel):
    id: str
    title: str
    category: str
    severity: str
    fix: str


class Paginated[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


ProjectOut.model_rebuild()
Comparison.model_rebuild()
