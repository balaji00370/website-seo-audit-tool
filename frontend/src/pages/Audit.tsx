import { useEffect, type ReactNode } from 'react'
import { Link, Outlet, useOutletContext, useParams } from 'react-router-dom'
import { affectedLabel, api, type AuditDetail, type Category } from '../api'
import { CategoryBars, ScoreGauge, ScoreMeter } from '../charts'
import {
  Card, Empty, ErrorBox, fmtDate, fmtMs, SeverityBadge, SeverityIcon, shortUrl, Spinner, StatusCode, useAsync,
} from '../ui'

export const CATEGORY_LABELS: Record<Category, string> = {
  meta: 'Meta tags',
  content: 'Content',
  links: 'Links',
  performance: 'Performance',
  technical: 'Technical',
}

export function useAudit() {
  return useOutletContext<{ audit: AuditDetail }>().audit
}

export function AuditLayout() {
  const auditId = Number(useParams().auditId)
  const { data: audit, error, loading, reload } = useAsync(() => api.getAudit(auditId), [auditId])
  const inProgress = audit?.status === 'queued' || audit?.status === 'running'

  useEffect(() => {
    if (!inProgress) return
    const timer = setInterval(reload, 2000)
    return () => clearInterval(timer)
  }, [inProgress, reload])

  if (loading && !audit) return <Spinner />
  if (error && !audit) return <ErrorBox message={error} onRetry={reload} />
  if (!audit) return null

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <Link to={`/projects/${audit.project_id}`} className="text-xs text-ink-2 hover:text-ink">← {audit.project_name}</Link>
          <h1 className="text-2xl font-semibold">SEO audit</h1>
          <p className="text-sm text-ink-2">
            <a href={audit.root_url} target="_blank" rel="noreferrer" className="break-all text-series hover:underline">{audit.root_url}</a>
            {' · '}<span className="capitalize">{audit.device}</span>
            {' · '}{fmtDate(audit.finished_at ?? audit.created_at)}
          </p>
        </div>
        {audit.status === 'completed' && (
          <div className="flex gap-2">
            <a href={api.pdfUrl(audit.id)} className="rounded-md bg-series-strong px-3 py-1.5 text-sm font-medium text-white hover:bg-series">
              Download PDF
            </a>
            <a href={api.csvUrl(audit.id)} className="rounded-md border border-line px-3 py-1.5 text-sm hover:bg-surface-2">
              Download CSV
            </a>
          </div>
        )}
      </header>

      {inProgress ? (
        <Progress audit={audit} />
      ) : audit.status === 'failed' ? (
        <ErrorBox message={audit.error ?? 'The audit failed.'} />
      ) : (
        <Outlet context={{ audit }} />
      )}
    </div>
  )
}

function Progress({ audit }: { audit: AuditDetail }) {
  const pct = Math.min(100, Math.round((audit.pages_crawled / audit.max_pages) * 100))
  return (
    <Card>
      <div className="space-y-3 py-6 text-center">
        <p className="font-medium">
          {audit.status === 'queued' ? 'Waiting for the crawler to start…' : `Crawling… ${audit.pages_crawled} pages so far`}
        </p>
        <div className="mx-auto h-2 max-w-md rounded-full bg-line" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-2 rounded-full bg-series transition-all" style={{ width: `${Math.max(pct, 3)}%` }} />
        </div>
        <p className="text-xs text-ink-2">
          Up to {audit.max_pages} pages. Links are checked after the pages are crawled.
          {audit.status === 'queued' && ' If this does not start, make sure the worker is running (python -m app.worker).'}
        </p>
      </div>
    </Card>
  )
}

function Tile({ label, value, children }: { label: ReactNode; value: ReactNode; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="tabular mt-1 text-2xl font-semibold">{value}</div>
      {children}
    </div>
  )
}

export function AuditOverview() {
  const audit = useAudit()
  const groups = useAsync(() => api.issueGroups(audit.id), [audit.id])
  const pages = useAsync(() => api.listPages(audit.id, { sort: 'issues', page_size: 6 }), [audit.id])

  const categories = Object.keys(CATEGORY_LABELS) as Category[]
  const categoryData = categories
    .map((c) => ({ name: CATEGORY_LABELS[c], count: audit.category_counts[c] ?? 0 }))
    .sort((a, b) => b.count - a.count)

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Overall SEO health score">
          <div className="flex justify-center pt-2"><ScoreGauge score={audit.score} /></div>
          <p className="mt-3 text-center text-xs text-ink-2">90+ good · 50–89 needs work · under 50 poor</p>
        </Card>

        <div className="grid grid-cols-2 gap-3">
          {(['critical', 'warning', 'notice'] as const).map((s) => (
            <Tile key={s} label={<SeverityBadge severity={s} />} value={audit.issue_counts[s]}>
              <div className="mt-1 text-xs text-ink-2">issues</div>
            </Tile>
          ))}
          <Tile label="Pages crawled" value={audit.pages_crawled}>
            <div className="mt-1 text-xs text-ink-2">{audit.broken_links} broken links</div>
          </Tile>
        </div>

        <Card title="Score by category">
          <div className="space-y-3">
            {categories.map((c) => (
              <ScoreMeter key={c} label={CATEGORY_LABELS[c]} score={audit.category_scores?.[c] ?? null} />
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Top issues" actions={<Link to="issues" className="text-xs text-series hover:underline">All issues</Link>}>
          {groups.loading && !groups.data ? <Spinner /> : groups.error ? <ErrorBox message={groups.error} /> :
            !groups.data?.length ? <Empty>No issues found. Nice work!</Empty> : (
              <ul className="divide-y divide-line">
                {groups.data.slice(0, 6).map((g) => (
                  <li key={g.rule_id} className="flex items-center gap-3 py-2 text-sm">
                    <SeverityIcon severity={g.severity} />
                    <span className="flex-1">{g.title}</span>
                    <span className="tabular text-ink-2">{affectedLabel(g)}</span>
                  </li>
                ))}
              </ul>
            )}
        </Card>

        <Card title="Issues by category">
          {categoryData.every((d) => d.count === 0) ? <Empty>No issues.</Empty> : <CategoryBars data={categoryData} />}
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Pages with the most issues" className="lg:col-span-2"
          actions={<Link to="pages" className="text-xs text-series hover:underline">All pages</Link>}>
          {pages.loading && !pages.data ? <Spinner /> : pages.error ? <ErrorBox message={pages.error} /> : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-2">
                <tr className="border-b border-line">
                  <th className="py-2 font-medium">URL</th>
                  <th className="py-2 font-medium">Status</th>
                  <th className="py-2 text-right font-medium">Issues</th>
                </tr>
              </thead>
              <tbody>
                {pages.data?.items.map((p) => (
                  <tr key={p.id} className="border-b border-line/60 last:border-0">
                    <td className="max-w-0 truncate py-2 pr-3">
                      <Link to={`pages/${p.id}`} className="hover:text-series" title={p.final_url}>{shortUrl(p.final_url)}</Link>
                    </td>
                    <td className="py-2"><StatusCode code={p.status_code} /></td>
                    <td className="tabular py-2 text-right">{p.issue_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>

        <Card title="Page speed (averages)" actions={<Link to="performance" className="text-xs text-series hover:underline">Details</Link>}>
          <dl className="space-y-2 text-sm">
            <Row label="Load time" value={fmtMs(audit.avg_load_ms)} />
            <Row label="Largest Contentful Paint" value={fmtMs(audit.avg_lcp_ms)} />
            <Row label="Cumulative Layout Shift" value={audit.avg_cls?.toFixed(3) ?? '–'} />
            <Row label="Total Blocking Time" value={fmtMs(audit.avg_tbt_ms)} />
          </dl>
        </Card>
      </div>
    </div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between border-b border-line/60 pb-2 last:border-0">
      <dt className="text-ink-2">{label}</dt>
      <dd className="tabular font-medium">{value}</dd>
    </div>
  )
}
