# Website SEO Audit Tool

A web platform that crawls a website and reports SEO problems: missing or duplicate meta tags, broken links, redirect problems, slow pages and poor Core Web Vitals. Each audit gets a health score from 0 to 100 and a list of issues ranked by severity, each with a suggested fix.

> **Status:** all [roadmap](docs/ROADMAP.md) features are built. The application is tested locally; the GitHub test workflow passes; the Docker setup has not been run yet, and it is not deployed anywhere.

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, folder layout, database schema, API, SEO rules, scoring, security |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased build plan, with what is done and what is next |

## Features

**Built**
- **Site crawl:** starts from one URL and follows internal links within page and depth limits. It respects `robots.txt` and renders JavaScript in Chromium.
- **Meta tag audit:** title and meta description (missing, duplicate, too long or too short), H1 problems, canonical tags, image `alt` text, `lang`, viewport and Open Graph tags.
- **Broken links:** 4xx and 5xx links, failed requests, redirect chains and redirect loops, for internal and external links.
- **Page speed:** time to first byte (TTFB), load time, page weight and request count, plus LCP, CLS and TBT measured in the browser.
- **Desktop and mobile audits:** mobile uses a phone screen, a 4× slower CPU and a slow 4G connection.
- **Health score:** 0–100 overall and for each category, weighted by severity and by how many pages each issue affects.
- **Dashboard:** score gauge, issue counts, top issues, issues by category, crawled pages, broken links, page speed, page details and fix tips.
- **Audit history:** past audits for each website, with a score trend chart.
- **Reports:** PDF report and CSV export of every issue.
- **Compare audits:** score change, new issues and fixed issues.
- **Sitemap, structured data and social tags:** invalid sitemaps, broken or missing sitemap entries, JSON-LD errors, Open Graph and Twitter cards.
- **Accounts:** each user sees only their own websites.
- **Scheduled audits** (daily or weekly) with an email alert when a site gets worse.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+ (tested on 3.14), FastAPI, Pydantic |
| Crawler | Playwright (Chromium), httpx, selectolax |
| Database | PostgreSQL (tested on 18), SQLAlchemy 2 (async), asyncpg, Alembic |
| Background jobs | A separate worker process, with the job queue kept in the `audits` table |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Recharts, React Router |
| Tests | pytest, pytest-asyncio |

## Running it locally

You need Python 3.12+, Node.js 20+ and PostgreSQL.

### 1. Backend setup (once)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

copy .env.example .env              # then put your PostgreSQL password in .env
python -m app.create_db             # creates the seo_audit database
alembic upgrade head                # creates the tables (run again after updates)
```

### 2. Frontend setup (once)

```powershell
cd frontend
npm install
```

### 3. Start the app (three terminals)

```powershell
# Terminal 1: API on http://localhost:8000 (docs at /docs)
cd backend; .venv\Scripts\activate; uvicorn app.main:app --reload

# Terminal 2: worker that runs audits
cd backend; .venv\Scripts\activate; python -m app.worker

# Terminal 3: dashboard on http://localhost:5173
cd frontend; npm run dev
```

Open http://localhost:5173, create an account, add a website and start an audit. The first account also receives any websites added before accounts existed.

### Command-line audit (no database needed)

```powershell
cd backend
python -m app.cli https://example.com --max-pages 20 --device mobile
```

### Tests

```powershell
cd backend
pytest
```

The tests use a temporary SQLite database and a small local website with known problems, so they need neither PostgreSQL nor internet access.

## Running with Docker

```bash
cp .env.example .env      # set POSTGRES_PASSWORD
docker compose up --build -d
# open http://localhost:8080
```

## Deploying on Render (free)

The root [Dockerfile](Dockerfile) puts the dashboard, API and worker in one service, and [render.yaml](render.yaml) describes it with its database.

1. Push this repository to GitHub.
2. In the [Render dashboard](https://dashboard.render.com), choose **New > Blueprint** and pick the repository. Leave `BREVO_API_KEY` and `SMTP_FROM` empty unless you want email alerts.
3. When the build finishes, open the service address and create your account straight away: anyone who has the address can register.
4. In the service's **Environment** tab, set `ALLOW_REGISTRATION` to `false`.

Limits of the free plan (see [Render's documentation](https://render.com/docs/free)):

- The service sleeps after 15 minutes without visitors and takes about a minute to wake. For scheduled audits, add a GitHub repository variable `APP_URL` with the service address; the [wake workflow](.github/workflows/wake.yml) then wakes it daily.
- The free database expires 30 days after it is created and is deleted after a 14-day grace period. Upgrade it, or move to another PostgreSQL provider by changing `DATABASE_URL`, to keep your data.
- Mail ports are blocked. For alerts, create a [Brevo](https://www.brevo.com) account, verify a sender address, then set `BREVO_API_KEY` and `SMTP_FROM`.
- Memory is 512 MB, so audits fetch one page at a time and are limited to 50 pages. A very heavy website may still be too much for it.

## Deploying on your own server

On a Linux server with Docker:

1. Copy the project to the server and create `.env` with a long random `POSTGRES_PASSWORD`.
2. Put an HTTPS reverse proxy (for example Caddy or nginx with Let's Encrypt) in front of port 8080, and block direct access to that port from the internet.
3. In `.env`, set `APP_URL=https://your-domain` and `COOKIE_SECURE=true`.
4. Add the `SMTP_*` settings if you want email alerts.
5. Run `docker compose up --build -d`, create your account straight away, then set `ALLOW_REGISTRATION=false` and run the command again.

The sign-in attempt limit is kept in memory, so run a single API process.

## Configuration

Settings are read from environment variables or from `backend/.env`.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/seo_audit` | Database connection |
| `MAX_PAGES` | `200` | Highest page limit a user can choose for an audit |
| `MAX_DEPTH` | `5` | Highest click depth a user can choose |
| `CRAWL_CONCURRENCY` | `4` | Pages fetched at the same time |
| `REQUEST_TIMEOUT_SECONDS` | `20` | Timeout for each request and page load |
| `AUDIT_TIMEOUT_SECONDS` | `1800` | Maximum time for one audit |
| `CRAWL_DELAY_MS` | `250` | Pause between requests to the same host |
| `USER_AGENT` | `SEOAuditBot/1.0` | Name the crawler sends to websites |
| `ALLOW_PRIVATE_NETWORKS` | `false` | Leave off. When on, the crawler can reach localhost and internal networks |
| `CORS_ORIGINS` | the two local addresses on port 5173 | Frontend addresses allowed to call the API |
| `ALLOW_REGISTRATION` | `true` | Whether new accounts can be created (the first one always can) |
| `SESSION_DAYS` | `14` | How long a sign-in lasts |
| `COOKIE_SECURE` | `false` | Set to `true` when served over HTTPS |
| `MAX_AUDITS_PER_HOUR` | `30` | Audits one user can start per hour |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | empty | Mail server for alerts; without it alerts are only logged |
| `BREVO_API_KEY` | empty | Send alerts through Brevo's HTTPS API instead of a mail server; `SMTP_FROM` is the sender |
| `STATIC_DIR` | empty | Folder with the built dashboard for the API to serve |
| `RUN_WORKER_IN_API` | `false` | Run audits inside the API process instead of a separate worker |
| `APP_URL` | `http://localhost:5173` | Dashboard address used in alert emails |
| `ALERT_SCORE_DROP` | `5` | Score drop that triggers an alert |

Rule thresholds, such as the maximum title length or what counts as a slow page, are also settings. See [backend/app/config.py](backend/app/config.py).

## Responsible use

Only audit sites you own or have permission to test. The crawler obeys `robots.txt`, identifies itself with its user agent, waits between requests and stops at the page limit. It refuses to fetch localhost and private network addresses.
