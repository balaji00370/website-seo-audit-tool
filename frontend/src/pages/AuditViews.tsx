import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { affectedLabel, api, type CompareIssue, type Category, type PageRow, type RuleGroup, type Severity } from '../api'
import {
  Card, Empty, ErrorBox, fmtBytes, fmtDate, fmtMs, inputClass, Pagination, Select, SeverityBadge, SeverityIcon,
  shortUrl, Spinner, StatusCode, useAsync,
} from '../ui'
import { CATEGORY_LABELS, useAudit } from './Audit'

const PAGE_SIZE = 25

// ---- Issues -----------------------------------------------------------------

export function IssuesView() {
  const audit = useAudit()
  const groups = useAsync(() => api.issueGroups(audit.id), [audit.id])
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [category, setCategory] = useState<Category | ''>('')
  const [open, setOpen] = useState<string | null>(null)

  const visible = (groups.data ?? []).filter(
    (g) => (!severity || g.severity === severity) && (!category || g.category === category),
  )

  return (
    <Card title="Issues" actions={
      <div className="flex flex-wrap gap-3">
        <Select label="Severity" value={severity} onChange={setSeverity}
          options={[['', 'All'], ['critical', 'Critical'], ['warning', 'Warning'], ['notice', 'Notice']]} />
        <Select label="Category" value={category} onChange={setCategory}
          options={[['', 'All'], ...(Object.entries(CATEGORY_LABELS) as [Category, string][])]} />
      </div>
    }>
      {groups.loading && !groups.data ? <Spinner /> : groups.error ? (
        <ErrorBox message={groups.error} onRetry={groups.reload} />
      ) : !visible.length ? <Empty>No issues match these filters.</Empty> : (
        <ul className="divide-y divide-line">
          {visible.map((g) => (
            <li key={g.rule_id}>
              <button className="flex w-full items-center gap-3 py-3 text-left text-sm hover:bg-surface-2/40"
                aria-expanded={open === g.rule_id} onClick={() => setOpen(open === g.rule_id ? null : g.rule_id)}>
                <SeverityIcon severity={g.severity} />
                <span className="flex-1 font-medium">{g.title}</span>
                <span className="hidden text-xs text-ink-2 sm:inline">{CATEGORY_LABELS[g.category]}</span>
                <span className="tabular shrink-0 text-right text-ink-2 sm:w-20">{affectedLabel(g)}</span>
                <span className="w-4 text-ink-2" aria-hidden>{open === g.rule_id ? '−' : '+'}</span>
              </button>
              {open === g.rule_id && <IssueGroupDetail auditId={audit.id} group={g} />}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function IssueGroupDetail({ auditId, group }: { auditId: number; group: RuleGroup }) {
  const [page, setPage] = useState(1)
  const issues = useAsync(
    () => api.listIssues(auditId, { rule_id: group.rule_id, page, page_size: PAGE_SIZE }),
    [auditId, group.rule_id, page],
  )
  return (
    <div className="mb-3 space-y-3 sm:ml-7 rounded-md bg-page p-3 text-sm">
      <p><span className="font-medium">How to fix: </span><span className="text-ink-2">{group.fix}</span></p>
      {issues.loading && !issues.data ? <Spinner /> : issues.error ? <ErrorBox message={issues.error} /> : (
        <>
          <ul className="space-y-1.5">
            {issues.data?.items.map((i) => (
              <li key={i.id} className="flex flex-wrap gap-x-3">
                {i.page_id ? (
                  <Link to={`../pages/${i.page_id}`} relative="path" className="max-w-md truncate text-series hover:underline" title={i.page_url ?? ''}>
                    {i.page_url ? shortUrl(i.page_url) : '–'}
                  </Link>
                ) : <span className="text-ink-2">Whole site</span>}
                <span className="text-ink-2">{i.message}</span>
                <IssueLinks details={i.details} />
              </li>
            ))}
          </ul>
          {issues.data && <Pagination page={page} pageSize={PAGE_SIZE} total={issues.data.total} onChange={setPage} />}
        </>
      )}
    </div>
  )
}

/** Shows the list of offending links stored in an issue's details, if any. */
function IssueLinks({ details }: { details: Record<string, unknown> | null }) {
  const links = details?.links as { url?: string; status?: number | null; error?: string | null }[] | string[] | undefined
  if (!links?.length) return null
  return (
    <ul className="mt-1 w-full space-y-0.5 pl-4 text-xs text-ink-2">
      {links.slice(0, 5).map((l, n) => {
        const url = typeof l === 'string' ? l : l.url
        const status = typeof l === 'string' ? null : l.error ?? l.status
        return <li key={n} className="truncate">→ {url}{status != null && ` (${status})`}</li>
      })}
      {links.length > 5 && <li>… and {links.length - 5} more</li>}
    </ul>
  )
}

// ---- Pages ------------------------------------------------------------------

type StatusFilter = '' | 'ok' | 'redirect' | 'client_error' | 'server_error' | 'failed'
type SortKey = 'depth' | 'issues' | 'load_ms' | 'status' | 'url'

export function PagesView() {
  const audit = useAudit()
  const navigate = useNavigate()
  const [status, setStatus] = useState<StatusFilter>('')
  const [sort, setSort] = useState<SortKey>('depth')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const pages = useAsync(
    () => api.listPages(audit.id, { status, sort, q: query, page, page_size: PAGE_SIZE }),
    [audit.id, status, sort, query, page],
  )

  return (
    <Card title="Crawled pages" actions={
      <div className="flex flex-wrap gap-3">
        <input className={`${inputClass} w-48`} placeholder="Search URL or title" value={query}
          onChange={(e) => { setQuery(e.target.value); setPage(1) }} />
        <Select label="Status" value={status} onChange={(v) => { setStatus(v); setPage(1) }} options={[
          ['', 'All'], ['ok', '2xx OK'], ['redirect', '3xx'], ['client_error', '4xx'], ['server_error', '5xx'], ['failed', 'Failed']]} />
        <Select label="Sort" value={sort} onChange={setSort} options={[
          ['depth', 'Depth'], ['issues', 'Most issues'], ['load_ms', 'Slowest'], ['status', 'Status'], ['url', 'URL']]} />
      </div>
    }>
      {pages.loading && !pages.data ? <Spinner /> : pages.error ? (
        <ErrorBox message={pages.error} onRetry={pages.reload} />
      ) : !pages.data?.items.length ? <Empty>No pages match.</Empty> : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-2">
                <tr className="border-b border-line">
                  <th className="py-2 font-medium">URL</th>
                  <th className="py-2 font-medium">Status</th>
                  <th className="py-2 font-medium">Title</th>
                  <th className="py-2 text-right font-medium">Load</th>
                  <th className="py-2 text-right font-medium">Words</th>
                  <th className="py-2 text-right font-medium">Issues</th>
                </tr>
              </thead>
              <tbody>
                {pages.data.items.map((p) => (
                  <tr key={p.id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-surface-2/50"
                    onClick={() => navigate(`${p.id}`)}>
                    <td className="max-w-64 truncate py-2 pr-3" title={p.final_url}>{shortUrl(p.final_url)}</td>
                    <td className="py-2"><StatusCode code={p.status_code} /></td>
                    <td className="max-w-72 truncate py-2 pr-3 text-ink-2" title={p.title ?? ''}>{p.title ?? p.error ?? '–'}</td>
                    <td className="tabular py-2 text-right">{fmtMs(p.load_ms)}</td>
                    <td className="tabular py-2 text-right">{p.status_code && p.status_code < 300 ? p.word_count : '–'}</td>
                    <td className="tabular py-2 text-right">{p.issue_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={pages.data.total} onChange={setPage} />
        </>
      )}
    </Card>
  )
}

export function PageDetailView() {
  const audit = useAudit()
  const pageId = Number(useParams().pageId)
  const detail = useAsync(() => api.getPage(audit.id, pageId), [audit.id, pageId])
  const rules = useAsync(() => api.issueGroups(audit.id), [audit.id])
  const fixes = Object.fromEntries((rules.data ?? []).map((r) => [r.rule_id, r.fix]))

  if (detail.loading && !detail.data) return <Spinner />
  if (detail.error) return <ErrorBox message={detail.error} onRetry={detail.reload} />
  const p = detail.data!

  return (
    <div className="space-y-5">
      <div>
        <Link to=".." relative="path" className="text-xs text-ink-2 hover:text-ink">← All pages</Link>
        <h2 className="break-all text-lg font-semibold">{p.final_url}</h2>
        {p.url !== p.final_url && <p className="text-xs text-ink-2">Reached from {p.url}</p>}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Page details">
          <dl className="space-y-2 text-sm">
            <Fact label="Status"><StatusCode code={p.status_code} /></Fact>
            <Fact label="Title">{p.title ?? '–'}</Fact>
            <Fact label="Meta description">{p.meta_description ?? '–'}</Fact>
            <Fact label="H1">{p.h1 ? `${p.h1}${p.h1_count > 1 ? ` (+${p.h1_count - 1} more)` : ''}` : '–'}</Fact>
            <Fact label="Canonical">{p.canonical ?? '–'}</Fact>
            <Fact label="Indexable">{p.is_indexable ? 'Yes' : 'No'}</Fact>
            <Fact label="Words">{p.word_count}</Fact>
            <Fact label="Images">{p.image_count} ({p.images_missing_alt} without alt)</Fact>
            <Fact label="Click depth">{p.depth}</Fact>
            {p.error && <Fact label="Error">{p.error}</Fact>}
          </dl>
        </Card>
        <Card title="Speed">
          <dl className="space-y-2 text-sm">
            <Fact label="Time to first byte">{fmtMs(p.ttfb_ms)}</Fact>
            <Fact label="Load time">{fmtMs(p.load_ms)}</Fact>
            <Fact label="LCP">{fmtMs(p.lcp_ms)}</Fact>
            <Fact label="CLS">{p.cls?.toFixed(3) ?? '–'}</Fact>
            <Fact label="TBT">{fmtMs(p.tbt_ms)}</Fact>
            <Fact label="Page weight">{fmtBytes(p.page_bytes)}</Fact>
            <Fact label="Requests">{p.request_count ?? '–'}</Fact>
          </dl>
        </Card>
      </div>
      <Card title={`Issues on this page (${p.issues.length})`}>
        {!p.issues.length ? <Empty>No issues on this page.</Empty> : (
          <ul className="divide-y divide-line">
            {p.issues.map((i) => (
              <li key={i.id} className="space-y-1 py-3 text-sm">
                <div className="flex items-center gap-3">
                  <SeverityBadge severity={i.severity} />
                  <span className="font-medium">{i.message}</span>
                </div>
                {fixes[i.rule_id] && <p className="text-xs text-ink-2">{fixes[i.rule_id]}</p>}
                <IssueLinks details={i.details} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[6.5rem_1fr] sm:grid-cols-[9rem_1fr] gap-3 border-b border-line/60 pb-2 last:border-0">
      <dt className="text-ink-2">{label}</dt>
      <dd className="break-words">{children}</dd>
    </div>
  )
}

// ---- Links ------------------------------------------------------------------

export function LinksView() {
  const audit = useAudit()
  const [show, setShow] = useState<'broken' | 'all'>('broken')
  const [scope, setScope] = useState<'' | 'internal' | 'external'>('')
  const [page, setPage] = useState(1)
  const links = useAsync(
    () => api.listLinks(audit.id, {
      broken: show === 'broken' ? true : undefined,
      internal: scope === '' ? undefined : scope === 'internal',
      page, page_size: PAGE_SIZE,
    }),
    [audit.id, show, scope, page],
  )

  return (
    <Card title={show === 'broken' ? 'Broken links' : 'All links'} actions={
      <div className="flex flex-wrap gap-3">
        <Select label="Show" value={show} onChange={(v) => { setShow(v); setPage(1) }}
          options={[['broken', 'Broken only'], ['all', 'All links']]} />
        <Select label="Type" value={scope} onChange={(v) => { setScope(v); setPage(1) }}
          options={[['', 'All'], ['internal', 'Internal'], ['external', 'External']]} />
      </div>
    }>
      {links.loading && !links.data ? <Spinner /> : links.error ? (
        <ErrorBox message={links.error} onRetry={links.reload} />
      ) : !links.data?.items.length ? <Empty>{show === 'broken' ? 'No broken links found.' : 'No links.'}</Empty> : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-2">
                <tr className="border-b border-line">
                  <th className="py-2 font-medium">Link</th>
                  <th className="py-2 font-medium">Result</th>
                  <th className="py-2 text-right font-medium">Redirects</th>
                  <th className="py-2 pl-4 font-medium">Found on</th>
                </tr>
              </thead>
              <tbody>
                {links.data.items.map((l) => (
                  <tr key={l.id} className="border-b border-line/60 last:border-0">
                    <td className="max-w-80 truncate py-2 pr-3" title={l.target_url}>
                      <span className="mr-2 text-xs text-ink-2">{l.is_internal ? 'INT' : 'EXT'}</span>{l.target_url}
                    </td>
                    <td className="py-2">
                      <StatusCode code={l.error ? null : l.status_code} />
                      {l.error && <span className="ml-2 text-xs text-ink-2">{l.error}</span>}
                    </td>
                    <td className="tabular py-2 text-right">{l.redirect_hops}</td>
                    <td className="max-w-56 truncate py-2 pl-4">
                      <Link to={`../pages/${l.source_page_id}`} relative="path" className="text-series hover:underline">
                        {l.source_url ? shortUrl(l.source_url) : '–'}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={links.data.total} onChange={setPage} />
        </>
      )}
    </Card>
  )
}

// ---- Compare ----------------------------------------------------------------

export function CompareView() {
  const audit = useAudit()
  const history = useAsync(() => api.listAudits(audit.project_id), [audit.project_id])
  const older = (history.data ?? []).filter((a) => a.status === 'completed' && a.id < audit.id)
  const [base, setBase] = useState('')
  const chosen = base ? Number(base) : older.find((a) => a.device === audit.device)?.id
  const result = useAsync(
    () => (chosen ? api.compare(audit.id, chosen) : Promise.resolve(undefined)),
    [audit.id, chosen],
  )

  if (history.loading && !history.data) return <Spinner />
  if (history.error) return <ErrorBox message={history.error} onRetry={history.reload} />
  if (!older.length) {
    return <Card title="Compare audits"><Empty>Run a second audit of this website to see what changed.</Empty></Card>
  }
  const data = result.data

  return (
    <div className="space-y-5">
      <Card title="Compare audits" actions={
        <Select label="Compare with" value={String(chosen ?? '')} onChange={setBase}
          options={[
            ...(chosen ? [] : [['', 'Choose an audit'] as [string, string]]),
            ...older.map((a) => [String(a.id), `#${a.id} · ${fmtDate(a.created_at)} · ${a.device} · score ${a.score}`] as [string, string]),
          ]} />
      }>
        {result.error ? <ErrorBox message={result.error} /> : result.loading ? <Spinner /> : !data ? (
          <Empty>Choose an earlier audit.</Empty>
        ) : (
          <div className="space-y-2 text-sm">
            <p className="tabular text-2xl font-semibold">
              {data.base.score} → {data.current.score}
              <span className="ml-3 text-sm font-medium text-ink-2">
                {data.score_change > 0 ? `▲ up ${data.score_change}` : data.score_change < 0 ? `▼ down ${-data.score_change}` : 'no change'}
              </span>
            </p>
            <p className="text-ink-2">
              {data.fixed.length} fixed · {data.new.length} new · {data.unchanged} unchanged
              {data.not_rechecked > 0 && ` · ${data.not_rechecked} not rechecked (page not crawled this time)`}
            </p>
          </div>
        )}
      </Card>
      {data && (
        <div className="grid gap-5 lg:grid-cols-2">
          <ChangeList title="New issues" items={data.new} />
          <ChangeList title="Fixed issues" items={data.fixed} />
        </div>
      )}
    </div>
  )
}

function ChangeList({ title, items }: { title: string; items: CompareIssue[] }) {
  return (
    <Card title={`${title} (${items.length})`}>
      {!items.length ? <Empty>None.</Empty> : (
        <ul className="divide-y divide-line">
          {items.slice(0, 100).map((i, n) => (
            <li key={n} className="flex items-start gap-3 py-2 text-sm">
              <SeverityIcon severity={i.severity} />
              <div className="min-w-0">
                <div className="font-medium">{i.title}</div>
                <div className="truncate text-xs text-ink-2" title={i.page_url ?? ''}>
                  {i.page_url ? shortUrl(i.page_url) : 'Whole site'} · {i.message}{i.new_page && ' · page not crawled last time'}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {items.length > 100 && <p className="mt-2 text-xs text-ink-2">… and {items.length - 100} more</p>}
    </Card>
  )
}

// ---- Performance ------------------------------------------------------------

// Thresholds match the backend rules (backend/app/config.py).
const LIMITS = {
  ttfb_ms: { warn: 800, bad: Infinity },
  load_ms: { warn: 3000, bad: Infinity },
  lcp_ms: { warn: 2500, bad: 4000 },
  cls: { warn: 0.1, bad: 0.25 },
  tbt_ms: { warn: 200, bad: 600 },
}

function Metric({ value, metric, text }: { value: number | null; metric: keyof typeof LIMITS; text: string }) {
  const limit = LIMITS[metric]
  const severity: Severity | null = value == null || value <= limit.warn ? null : value > limit.bad ? 'critical' : 'warning'
  return (
    <span className="tabular inline-flex items-center justify-end gap-1.5">
      {severity && <SeverityIcon severity={severity} />}
      {text}
    </span>
  )
}

export function PerformanceView() {
  const audit = useAudit()
  const [page, setPage] = useState(1)
  const pages = useAsync(
    () => api.listPages(audit.id, { status: 'ok', sort: 'load_ms', page, page_size: PAGE_SIZE }),
    [audit.id, page],
  )

  const tiles: { label: string; metric: keyof typeof LIMITS; value: number | null; text: string; target: string }[] = [
    { label: 'Average load time', metric: 'load_ms', value: audit.avg_load_ms, text: fmtMs(audit.avg_load_ms), target: 'under 3 s' },
    { label: 'Largest Contentful Paint', metric: 'lcp_ms', value: audit.avg_lcp_ms, text: fmtMs(audit.avg_lcp_ms), target: 'under 2.5 s' },
    { label: 'Cumulative Layout Shift', metric: 'cls', value: audit.avg_cls, text: audit.avg_cls?.toFixed(3) ?? '–', target: 'under 0.1' },
    { label: 'Total Blocking Time', metric: 'tbt_ms', value: audit.avg_tbt_ms, text: fmtMs(audit.avg_tbt_ms), target: 'under 200 ms' },
  ]

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map((t) => (
          <div key={t.label} className="rounded-lg border border-line bg-surface p-4">
            <div className="text-xs text-ink-2">{t.label}</div>
            <div className="mt-1 text-2xl font-semibold"><Metric value={t.value} metric={t.metric} text={t.text} /></div>
            <div className="mt-1 text-xs text-ink-2">Good: {t.target}</div>
          </div>
        ))}
      </div>
      <p className="text-xs text-ink-2">
        Lab measurements from a {audit.device === 'mobile' ? 'throttled mobile' : 'desktop'} browser; they vary between runs.
        Google's third Core Web Vital, INP, needs real visitors' clicks, so Total Blocking Time is shown in its place.
      </p>

      <Card title="Pages by load time">
        {pages.loading && !pages.data ? <Spinner /> : pages.error ? (
          <ErrorBox message={pages.error} onRetry={pages.reload} />
        ) : !pages.data?.items.length ? <Empty>No pages.</Empty> : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-right text-xs text-ink-2">
                  <tr className="border-b border-line">
                    <th className="py-2 text-left font-medium">URL</th>
                    <th className="py-2 font-medium">TTFB</th>
                    <th className="py-2 font-medium">Load</th>
                    <th className="py-2 font-medium">LCP</th>
                    <th className="py-2 font-medium">CLS</th>
                    <th className="py-2 font-medium">TBT</th>
                    <th className="py-2 font-medium">Size</th>
                    <th className="py-2 font-medium">Requests</th>
                  </tr>
                </thead>
                <tbody>
                  {pages.data.items.map((p: PageRow) => (
                    <tr key={p.id} className="border-b border-line/60 text-right last:border-0">
                      <td className="max-w-64 truncate py-2 pr-3 text-left">
                        <Link to={`../pages/${p.id}`} relative="path" className="hover:text-series" title={p.final_url}>{shortUrl(p.final_url)}</Link>
                      </td>
                      <td className="py-2"><Metric value={p.ttfb_ms} metric="ttfb_ms" text={fmtMs(p.ttfb_ms)} /></td>
                      <td className="py-2"><Metric value={p.load_ms} metric="load_ms" text={fmtMs(p.load_ms)} /></td>
                      <td className="py-2"><Metric value={p.lcp_ms} metric="lcp_ms" text={fmtMs(p.lcp_ms)} /></td>
                      <td className="py-2"><Metric value={p.cls} metric="cls" text={p.cls?.toFixed(3) ?? '–'} /></td>
                      <td className="py-2"><Metric value={p.tbt_ms} metric="tbt_ms" text={fmtMs(p.tbt_ms)} /></td>
                      <td className="tabular py-2">{fmtBytes(p.page_bytes)}</td>
                      <td className="tabular py-2">{p.request_count ?? '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={pages.data.total} onChange={setPage} />
          </>
        )}
      </Card>
    </div>
  )
}
