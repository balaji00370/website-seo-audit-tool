# Roadmap

The project is built in seven phases. Each phase ends with something that works and can be shown, so the project is useful even if later phases are cut.

| Phase | Goal | Status |
|---|---|---|
| 0 | Project setup | Done |
| 1 | Crawler and SEO rules, run from the command line | Done |
| 2 | Database, API and background worker | Done |
| 3 | Dashboard | Done |
| 4 | Performance and Core Web Vitals | Done |
| 5 | Reports, history and extra checks | Done |
| 6 | Accounts, scheduling and deployment | Built; not yet deployed |

Checks marked ✅ are covered by the automated tests (`pytest` in `backend/`) or were confirmed in a browser.

---

## Phase 0: Project setup — done

- [x] `backend/` and `frontend/` folders following [ARCHITECTURE.md](ARCHITECTURE.md#2-folder-layout)
- [x] `.gitignore` (`.venv`, `node_modules`, `.env`, databases)
- [x] Python virtual environment and `requirements.txt`
- [x] `playwright install chromium`
- [x] `config.py` reading settings from environment variables and `.env`
- [x] FastAPI app with `GET /api/health`
- [x] Local PostgreSQL instead of Docker (Docker moved to Phase 6)

**Done when:** `GET /api/health` returns `{"status": "ok"}`. ✅

---

## Phase 1: Crawler and SEO rules — done

- [x] `url_safety.py`: block private, local and reserved addresses, with tests
- [x] `robots.py`: read `robots.txt`, find the sitemap
- [x] `crawler.py`: breadth-first crawl with Playwright, URL normalisation, page and depth limits, concurrency, delay between requests
- [x] `page_data.py`: extract title, meta description, robots meta, canonical, headings, images, `lang`, viewport, Open Graph and links
- [x] `link_checker.py`: check each unique link once; follow redirects one hop at a time; detect chains and loops
- [x] `rules.py` and `site_rules.py`: 34 rules from the [rules table](ARCHITECTURE.md#6-seo-rules)
- [x] `scoring.py`: overall and per-category scores
- [x] Local test website with known problems
- [x] Command line: `python -m app.cli https://example.com`

**Done when:** the command prints a score and a sensible list of issues for a real site, and `pytest` passes. ✅

---

## Phase 2: Database, API and worker — done

- [x] SQLAlchemy models for `projects`, `audits`, `pages`, `links`, `issues`
- [x] First Alembic migration
- [x] `worker.py`: claim queued audits safely, run the crawl, save results, update progress, mark `completed` or `failed`
- [x] Audits stuck in `running` past the time limit are marked `failed`
- [x] Project endpoints (create, list, get, delete)
- [x] Audit endpoints (start, status, history)
- [x] Results endpoints (pages, issues, issue groups, links) with filters and pagination
- [x] CSV export
- [x] `409` if a project already has an audit running
- [x] API tests covering the full flow

**Done when:** you can create a project, start an audit, watch `pages_crawled` rise and read the issues when it completes. ✅

---

## Phase 3: Dashboard — done

- [x] Vite, React, TypeScript and Tailwind setup; API client
- [x] **Projects page:** list with latest score; "add a website" form
- [x] **Start audit:** device and limits; progress bar while running
- [x] **Overview:** score gauge, issue counts by severity, top issues, issues by category chart, category scores, pages with most issues, speed averages
- [x] **Issues view:** grouped by rule, filter by severity and category, affected pages under each rule, fix tip for each rule
- [x] **Pages table:** URL, status, title, load time, words, issue count; search, filter, sort; page detail view
- [x] **Broken links view:** link, result, redirect hops, page it was found on
- [x] Loading, empty and error states
- [x] Dark theme

**Done when:** a new user can audit a site and understand its main problems using only the dashboard. ✅ (tested on books.toscrape.com)

---

## Phase 4: Performance and Core Web Vitals — done

- [x] TTFB, load time, page weight and request count for every page
- [x] LCP and CLS with `PerformanceObserver`
- [x] TBT from `longtask` entries
- [x] Mobile audits: phone screen, mobile user agent, slow 4G and 4× CPU slowdown via Chrome DevTools Protocol
- [x] Performance rules: `slow_ttfb`, `slow_load`, `heavy_page`, `lcp_poor`, `cls_poor`, `tbt_poor`
- [x] Dashboard: page speed view with LCP, CLS and TBT (not FID, which Google retired), slowest pages first

**Done when:** desktop and mobile audits of the same site show different, believable numbers.

---

## Phase 5: Reports, history and extra checks — done

- [x] Score trend chart from audit history
- [x] Open Graph and Twitter card checks
- [x] "How to fix" text for every rule
- [x] Compare two audits: issues fixed, issues new
- [x] PDF report
- [x] Sitemap validation: valid XML, listed pages return 200, crawled pages missing from it
- [x] Structured data check: JSON-LD parses and has `@type`

**Done when:** you can hand someone a PDF showing a site's score, its main problems and how the score changed since the last audit. ✅

---

## Phase 6: Accounts, scheduling and deployment — built, not deployed

- [x] Sign-up and sign-in with session cookies and Argon2 password hashes ✅
- [x] Each user sees only their own websites ✅
- [x] Limits on sign-in attempts and on starting audits ✅
- [x] Daily or weekly audits run by the worker ✅
- [x] Email alert when the score drops or new critical issues appear (tested with a stand-in sender; no real mail server yet)
- [x] DNS rebinding gap closed with a checking proxy ✅
- [x] Dockerfiles and `docker-compose.yml` (written, **not yet run**)
- [x] GitHub Actions workflow (written, **not yet run**)
- [x] Single-service build and Render Blueprint (tested locally without Docker) ✅
- [ ] Run the Docker setup
- [x] Push to GitHub and confirm the workflow passes ✅
- [ ] Configure a mail server and receive a real alert
- [ ] Deploy to a server with HTTPS (see [Deploying](../README.md#deploying))

**Done when:** the app runs on a public address, and a scheduled audit sends an email when a site gets worse.

---
## Ideas for later

- AI suggestions for better titles and meta descriptions
- Google Search Console integration for real search data
- Real-user Core Web Vitals (including INP) from the Chrome UX Report API
- Keyword and content analysis
- Browser extension to audit the current page
- Public API with API keys

## Risks and how to handle them

| Risk | Handling |
|---|---|
| Playwright is slow on big sites | Page limit, concurrency setting, links checked with httpx instead of the browser |
| Sites block the crawler | Honest user agent, delays, obey `robots.txt`; blocked pages are recorded as issues rather than failing the audit |
| Users submit internal addresses | Address checks on every request (see [Security](ARCHITECTURE.md#8-security)) |
| Results differ between runs | Fixed viewport and throttling settings; the dashboard notes that lab numbers vary |
| Scope grows | Deploy what exists before adding ideas from the list above |
