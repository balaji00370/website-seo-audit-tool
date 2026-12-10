# Architecture

This document describes how the Website SEO Audit Tool is built: its parts, how data moves between them, the database, the API, the SEO rules, the scoring formula and the security measures.

## 1. Overview

```
 ┌──────────────┐    HTTP/JSON     ┌──────────────┐
 │  React       │ ───────────────▶ │  FastAPI     │
 │  dashboard   │ ◀─────────────── │  (API)       │
 └──────────────┘                  └──────┬───────┘
                                          │ creates audit (status = queued)
                                          ▼
                                   ┌──────────────┐
                                   │  PostgreSQL  │
                                   └──────┬───────┘
                                          ▲ claims queued audit, writes results
                                          │
                                   ┌──────┴───────┐      ┌─────────────────┐
                                   │  Worker      │ ───▶ │ Target website  │
                                   │  Playwright  │      │ (pages, links)  │
                                   │  + httpx     │      └─────────────────┘
                                   └──────────────┘
```

An audit can take minutes, so the API never crawls inside a request. Instead:

1. The user submits a URL. The API validates it, saves an `audits` row with status `queued` and returns the audit id at once.
2. A worker process claims the queued audit, crawls the site and saves pages, links and issues.
3. The dashboard polls `GET /api/audits/{id}` every few seconds to show progress, then loads the results.

The queue lives in the database, so no Redis or Celery is needed. A worker claims a job with a conditional update, `UPDATE audits SET status='running' WHERE id=? AND status='queued'`. Only one worker's update can succeed, so several workers can run without taking the same job. This works on PostgreSQL and on SQLite, which the tests use. An audit left `running` long past the time limit belongs to a worker that stopped, so it is marked `failed`.

## 2. Folder layout

```
Website SEO Audit Tool/
├── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   └── ROADMAP.md
├── backend/
│   ├── requirements.txt
│   ├── .env.example              # copy to .env and add the database password
│   ├── alembic/                  # database migrations
│   ├── app/
│   │   ├── main.py               # FastAPI app, routers, CORS
│   │   ├── config.py             # settings and rule thresholds
│   │   ├── db.py                 # engine and session
│   │   ├── models.py             # SQLAlchemy tables
│   │   ├── schemas.py            # Pydantic request and response models
│   │   ├── worker.py             # job loop: schedules, claims audits, saves results
│   │   ├── security.py           # passwords, sessions, sign-in limit
│   │   ├── alerts.py             # email when a site gets worse
│   │   ├── cli.py                # command-line audit, no database
│   │   ├── create_db.py          # creates the PostgreSQL database
│   │   ├── api/
│   │   │   ├── projects.py
│   │   │   ├── audits.py         # audits, pages, issues, links, rules
│   │   │   ├── auth.py           # register, sign in, sign out
│   │   │   └── reports.py        # PDF and CSV export
│   │   ├── crawler/
│   │   │   ├── crawler.py        # breadth-first crawl with Playwright
│   │   │   ├── page_data.py      # extracts title, meta, headings, links
│   │   │   ├── link_checker.py   # status codes and redirects via httpx
│   │   │   ├── performance.py    # timing and Web Vitals in the browser
│   │   │   ├── robots.py         # robots.txt
│   │   │   ├── sitemap.py        # sitemap download and validation
│   │   │   ├── proxy.py          # checking proxy for all crawler traffic
│   │   │   ├── throttle.py       # delay between requests to one host
│   │   │   ├── urls.py           # URL normalisation
│   │   │   └── url_safety.py     # blocks private and local addresses
│   │   └── audits/
│   │       ├── registry.py       # every rule: category, severity, fix tip
│   │       ├── rules.py          # checks on one page
│   │       ├── site_rules.py     # checks across pages (duplicates, sitemap)
│   │       ├── scoring.py        # health score
│   │       ├── analyze.py        # runs all rules and the score
│   │       ├── compare.py        # differences between two audits
│   │       └── report.py         # PDF report
│   └── tests/
│       ├── local_site.py         # small test website with known problems
│       ├── test_url_safety.py
│       ├── test_page_data.py
│       ├── test_rules_and_scoring.py
│       ├── test_crawler.py       # real crawl in Chromium
│       └── test_api.py           # API + worker, start to finish
└── frontend/
    ├── vite.config.ts            # sends /api to the backend in development
    └── src/
        ├── api.ts                # types and API calls
        ├── ui.tsx                # shared pieces: cards, badges, tables, loading
        ├── charts.tsx            # score gauge, category bars, score trend
        ├── App.tsx               # routes and sidebar
        └── pages/
            ├── Projects.tsx      # website list, add a website
            ├── Project.tsx       # start an audit, history, score trend
            ├── Audit.tsx         # progress and overview
            └── AuditViews.tsx    # issues, pages, page detail, links, speed
```

## 3. Crawl process

For each audit the worker:

1. **Checks the start URL** with `url_safety.py` (see section 8).
2. **Reads `robots.txt`**, skips paths it disallows for our user agent, and looks for a sitemap.
3. **Crawls breadth first** with several workers at once. The start URL is depth 0. Each URL is first **checked with httpx**: a `HEAD` request (confirmed with `GET` if it fails), following redirects one hop at a time so chains and loops can be recorded.
   - An error status or a failed request is saved as a page with that status.
   - A URL that redirects to another site, or that is not HTML (a PDF or image), is not opened.
   - A URL that redirects to a page already crawled is not crawled twice.
4. **Opens HTML pages in Chromium** through Playwright, so pages built with JavaScript are seen as a visitor sees them.
5. **Extracts data** from the rendered HTML: title, meta description, robots meta, canonical, headings, images and `alt` text, `lang`, viewport, Open Graph tags, `http://` resources on HTTPS pages, and every link.
6. **Records performance:** TTFB, load time, page weight, request count, LCP, CLS and TBT.
7. **Queues internal links** (same site, with or without `www.`, after normalising: lowercase host, no `#fragment`, `utm_*` and other tracking parameters removed) until the page or depth limit is reached.
8. **Checks every link** found on every page, and each canonical URL, once (up to 3,000 per audit), reusing results from step 3.
9. **Runs the page rules** on each page, then the **site rules** across all pages (duplicate titles, missing sitemap).
10. **Calculates the scores**, saves everything and sets the audit status to `completed`. If the audit fails or passes the time limit, the status becomes `failed` and the reason is saved.

The worker updates `pages_crawled` after each page, so the dashboard can show a progress bar.

## 4. Database schema

```
projects 1───* audits 1───* pages 1───* issues
                  │           │
                  │           └──* links
                  └──────────────* issues   (site-wide issues have page_id = NULL)
```

### users and sessions
`users` holds `id`, `email` (unique), `password_hash` (Argon2) and `created_at`. `sessions` holds `token_hash` (SHA-256 of the cookie value), `user_id` and `expires_at`.

### projects| Column | Type | Notes |
|---|---|---|
| id | serial, primary key | |
| name | text | |
| root_url | text | |
| owner_id | foreign key → users | who can see it |
| schedule | text | `off`, `daily`, `weekly` |
| schedule_device, schedule_max_pages, schedule_max_depth | | settings for scheduled audits |
| next_run_at | timestamptz, nullable | when the worker queues the next one |
| alerts_enabled | bool | email the owner if a new audit is worse |
| created_at | timestamptz | |

### audits
| Column | Type | Notes |
|---|---|---|
| id | serial, primary key | |
| project_id | foreign key → projects | |
| status | text | `queued`, `running`, `completed`, `failed` |
| device | text | `desktop` or `mobile` |
| max_pages, max_depth | int | limits used for this audit |
| pages_crawled | int | progress counter |
| score | int, nullable | 0–100, set when completed |
| category_scores | json, nullable | score for each category |
| error | text, nullable | why it failed |
| created_at, started_at, finished_at | timestamptz | |

### pages
| Column | Type | Notes |
|---|---|---|
| id | serial, primary key | |
| audit_id | foreign key → audits | |
| url, final_url | text | `final_url` is after redirects |
| status_code | int | |
| depth | int | |
| title, meta_description, canonical, h1 | text, nullable | |
| h1_count, word_count, image_count, images_missing_alt | int | |
| is_indexable | bool | false if `noindex` or blocked |
| ttfb_ms, load_ms, lcp_ms, tbt_ms | int, nullable | |
| cls | float, nullable | |
| page_bytes, request_count | int | |
| error | text, nullable | why the page could not be loaded |

### links
| Column | Type | Notes |
|---|---|---|
| id | serial, primary key | |
| audit_id | foreign key → audits | |
| source_page_id | foreign key → pages | page where the link was found |
| target_url | text | |
| is_internal | bool | |
| status_code | int, nullable | null when the request failed outright |
| redirect_hops | int | |
| final_url | text | |
| error | text, nullable | timeout, DNS failure, etc. |

### issues
| Column | Type | Notes |
|---|---|---|
| id | serial, primary key | |
| audit_id | foreign key → audits | |
| page_id | foreign key → pages, nullable | null for site-wide issues |
| rule_id | text | for example `title_missing` |
| category | text | `meta`, `content`, `links`, `performance`, `technical` |
| severity | text | `critical`, `warning`, `notice` |
| message | text | readable description |
| details | jsonb | extra data, such as the title length |

Indexes: `audits(status)`, `pages(audit_id)`, `issues(audit_id, severity)`, `links(audit_id, status_code)`.

## 5. API

Base path: `/api`. Everything except `/auth`, `/rules` and `/health` needs a signed-in user; records belonging to someone else return `404`. FastAPI generates interactive docs at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/projects` | Create a project `{name, root_url}` |
| GET | `/projects` | List projects with their latest score |
| GET | `/projects/{id}` | One project |
| DELETE | `/projects/{id}` | Delete a project and its audits |
| POST | `/projects/{id}/audits` | Start an audit `{device, max_pages, max_depth}`; returns `202` with the audit |
| GET | `/projects/{id}/audits` | Audit history (for the score trend chart) |
| GET | `/audits/{id}` | Status, progress, score and issue counts by severity and category |
| GET | `/audits/{id}/pages` | Crawled pages; filters `status_code`, `has_issues`; paginated |
| GET | `/audits/{id}/pages/{page_id}` | One page with all its data and issues |
| GET | `/audits/{id}/issues` | Issues; filters `severity`, `category`, `rule_id`; paginated |
| GET | `/audits/{id}/issue-groups` | Issues grouped by rule, worst first, with the fix tip and pages affected |
| GET | `/audits/{id}/links` | Links; filters `broken`, `internal`; paginated |
| GET | `/audits/{id}/report.csv` | Issues as CSV |
| GET | `/audits/{id}/report.pdf` | Summary report as PDF |
| GET | `/audits/{id}/compare?base=` | New and fixed issues against an earlier audit |
| PUT | `/projects/{id}/schedule` | Schedule and alert settings |
| POST | `/auth/register`, `/auth/login`, `/auth/logout` | Accounts |
| GET | `/auth/me` | The signed-in user |
| GET | `/rules` | Every rule with its category, severity and fix tip |
| GET | `/health` | Liveness check |

The pages list also accepts `status` (`ok`, `redirect`, `client_error`, `server_error`, `failed`), `has_issues`, `q` (text in the URL or title) and `sort` (`depth`, `issues`, `load_ms`, `status`, `url`).

Example: start an audit

```http
POST /api/projects/1/audits
Content-Type: application/json

{ "device": "desktop", "max_pages": 100, "max_depth": 4 }
```

```json
{ "id": 42, "status": "queued", "pages_crawled": 0, "score": null }
```

Errors use FastAPI's format, `{"detail": "..."}`, with `400` for a blocked or invalid URL, `404` for a missing record and `409` when the project already has an audit running.

## 6. SEO rules

Each rule is a small function that takes the data of one page (or all pages, for site rules) and returns zero or more issues. This keeps every rule easy to unit-test with a sample HTML file.

### Meta and content
| Rule id | Severity | Triggered when |
|---|---|---|
| `title_missing` | critical | No `<title>` or it is empty |
| `title_too_long` | warning | Longer than 60 characters |
| `title_too_short` | notice | Shorter than 30 characters |
| `title_duplicate` | warning | Same title on more than one page (site rule) |
| `meta_description_missing` | warning | No meta description |
| `meta_description_length` | notice | Outside 70–160 characters |
| `meta_description_duplicate` | warning | Same description on more than one page (site rule) |
| `h1_missing` | warning | No `<h1>` |
| `h1_multiple` | notice | More than one `<h1>` |
| `img_alt_missing` | warning | Images without an `alt` attribute |
| `thin_content` | notice | Fewer than 200 words on an indexable page |
| `og_tags_missing` | notice | No `og:title` or `og:image` |
| `twitter_card_missing` | notice | No `twitter:card` tag |

### Links and status
| Rule id | Severity | Triggered when |
|---|---|---|
| `page_4xx` | critical | A crawled page returns 4xx |
| `page_5xx` | critical | A crawled page returns 5xx |
| `page_unreachable` | critical | A page timed out or could not be loaded |
| `broken_internal_link` | critical | An internal link returns 4xx, 5xx or fails |
| `broken_external_link` | warning | An external link returns 4xx, 5xx or fails |
| `redirect_chain` | warning | A link needs more than one redirect hop |
| `redirect_loop` | critical | A redirect leads back to a URL already visited |
| `internal_link_to_redirect` | notice | An internal link points to a URL that redirects |

### Technical
| Rule id | Severity | Triggered when |
|---|---|---|
| `canonical_missing` | notice | No canonical tag |
| `canonical_broken` | warning | Canonical URL does not return 200 |
| `noindex_page` | notice | Page has `noindex` (reported so it is not a surprise) |
| `not_https` | critical | Page served over plain HTTP |
| `mixed_content` | warning | HTTPS page loads HTTP resources |
| `viewport_missing` | warning | No mobile viewport meta tag |
| `lang_missing` | notice | `<html>` has no `lang` attribute |
| `sitemap_missing` | notice | No sitemap found at the address in `robots.txt` or at `/sitemap.xml` (site rule) |
| `sitemap_invalid` | warning | A sitemap file is not valid or cannot be downloaded (site rule) |
| `sitemap_broken_url` | warning | Listed URLs are broken or redirect; the first 200 are checked (site rule) |
| `page_missing_from_sitemap` | notice | An indexable crawled page is not listed |
| `structured_data_invalid` | warning | A JSON-LD block is not valid JSON |
| `structured_data_missing_type` | notice | A JSON-LD block has no `@type` |

### Performance
| Rule id | Severity | Triggered when |
|---|---|---|
| `slow_ttfb` | warning | TTFB over 800 ms |
| `slow_load` | warning | Load time over 3 s |
| `heavy_page` | warning | Page weight over 3 MB |
| `lcp_poor` | warning | LCP over 2.5 s (critical over 4 s) |
| `cls_poor` | warning | CLS over 0.1 (critical over 0.25) |
| `tbt_poor` | warning | TBT over 200 ms (critical over 600 ms) |

Thresholds live in `config.py`, so they can be tuned without changing rules.

**About Web Vitals.** Google's current Core Web Vitals are LCP, CLS and INP. INP (which replaced FID in March 2024) needs real visitors' clicks, so a crawler cannot measure it. Lab tools such as Lighthouse use TBT instead, and so does this tool. The browser measures LCP and CLS with `PerformanceObserver`, and TBT from `longtask` entries (the part of each long task over 50 ms, summed).

## 7. Health score

The score starts at 100 and loses points for each rule that fails, in proportion to the share of pages affected:

```
penalty(rule) = weight[severity] × (pages affected ÷ pages crawled)
score         = max(0, round(100 − Σ penalty(rule)))

weight: critical = 10, warning = 4, notice = 1
```

Site rules (such as a missing sitemap) count as affecting every page. A rule's penalty can never be more than its weight (and never more than 10), so one problem repeated on every page cannot drive the score to zero by itself, while many different problems will.

Score bands shown in the dashboard: **90–100 good**, **50–89 needs work**, **0–49 poor**.

The dashboard also shows per-category scores (meta, content, links, performance, technical), calculated the same way using only that category's rules.

## 8. Security

The tool fetches URLs that users type, so it must not become a way into private networks (server-side request forgery).

- **Schemes:** only `http` and `https`.
- **Address checks:** resolve the host name and refuse it if any address is loopback, private, link-local, multicast, reserved or unspecified. This includes `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16` (cloud metadata), `::1`, `fc00::/7` and `fe80::/10`. Python's `ipaddress` module provides these checks.
- **Every hop:** the check runs again for each redirect and each link, not just the start URL.
- **Inside the browser:** Playwright's `context.route` intercepts every request a page makes and aborts any that resolve to a blocked address. Service workers are blocked so they cannot get around this.
- **Limits:** page count, depth, links checked per audit, per-request timeout and total audit timeout. Link checks read only status and headers, never the body.
- **DNS rebinding:** all crawler traffic (httpx and Chromium) goes through a local proxy (`proxy.py`). It resolves each host once, refuses blocked addresses and connects to exactly the address it checked. WebRTC is prevented from sending traffic around it.
- **Accounts:** Argon2 password hashes; random session tokens in an HttpOnly, SameSite=Lax cookie, stored only as hashes; ten failed sign-ins per address and email block further tries for 15 minutes.
- **Cross-site requests:** state-changing requests from an unknown `Origin` are refused.
- **Reports:** website text is HTML-escaped in the PDF, which renders with JavaScript and network access off; CSV cells that look like formulas are neutralised.
- **Politeness:** obey `robots.txt`, wait `CRAWL_DELAY_MS` between requests to one host, and send an honest user agent.
- **API:** Pydantic validates all input; SQLAlchemy parameters prevent SQL injection; CORS allows only the frontend's address; one running audit per project; a per-user hourly audit limit.

## 9. Testing

- **Extraction and rule tests:** sample HTML and page data, checking both that each rule fires and that a good page has no issues.
- **Scoring tests:** known inputs give known scores.
- **URL safety tests:** every blocked range is refused, including tricks such as `http://2130706433/` (127.0.0.1 as an integer) and host names that resolve to private addresses.
- **Crawler tests:** a real Chromium crawl of a small local test site (`tests/local_site.py`) with known broken links, a redirect chain, a redirect loop, a 500 error, a PDF and duplicate titles. These tests allow private addresses only for themselves.
- **API tests:** the whole flow through the API and the worker (create project, start audit, run it, read every endpoint, export CSV, delete), using httpx against the app and a temporary SQLite database.
