import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, type Project } from '../api'
import { ScoreTrend } from '../charts'
import { Button, Card, Empty, ErrorBox, fmtDate, inputClass, scoreBand, Select, Spinner, useAsync } from '../ui'

export function ProjectPage() {
  const projectId = Number(useParams().projectId)
  const navigate = useNavigate()
  const project = useAsync(() => api.getProject(projectId), [projectId])
  const audits = useAsync(() => api.listAudits(projectId), [projectId])

  const [device, setDevice] = useState<'desktop' | 'mobile'>('desktop')
  const [maxPages, setMaxPages] = useState(50)
  const [maxDepth, setMaxDepth] = useState(3)
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string>()

  const active = audits.data?.find((a) => a.status === 'queued' || a.status === 'running')

  // While an audit is in progress, refresh the list every few seconds.
  const { reload } = audits
  useEffect(() => {
    if (!active) return
    const timer = setInterval(reload, 3000)
    return () => clearInterval(timer)
  }, [active, reload])

  async function start(e: FormEvent) {
    e.preventDefault()
    setStarting(true)
    setStartError(undefined)
    try {
      const audit = await api.startAudit(projectId, { device, max_pages: maxPages, max_depth: maxDepth })
      navigate(`/audits/${audit.id}`)
    } catch (err) {
      setStartError((err as Error).message)
      setStarting(false)
    }
  }

  async function remove() {
    if (!confirm('Delete this website and all its audits?')) return
    await api.deleteProject(projectId)
    navigate('/')
  }

  if (project.loading && !project.data) return <Spinner />
  if (project.error) return <ErrorBox message={project.error} onRetry={project.reload} />
  const p = project.data!

  const completed = (audits.data ?? []).filter((a) => a.status === 'completed' && a.score != null).reverse()
  const trend = completed.map((a) => ({
    label: new Date(a.finished_at!).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
    score: a.score!,
  }))

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <Link to="/" className="text-xs text-ink-2 hover:text-ink">← Projects</Link>
          <h1 className="text-2xl font-semibold">{p.name}</h1>
          <a href={p.root_url} target="_blank" rel="noreferrer" className="break-all text-sm text-series hover:underline">{p.root_url}</a>
        </div>
        <Button variant="danger" onClick={remove}>Delete website</Button>
      </header>

      <Card title="Run an audit">
        {active ? (
          <p className="text-sm">
            An audit is {active.status}.{' '}
            <Link to={`/audits/${active.id}`} className="text-series hover:underline">Watch its progress</Link>
          </p>
        ) : (
          <form onSubmit={start} className="flex flex-wrap items-end gap-4">
            <Select label="Device" value={device} onChange={setDevice}
              options={[['desktop', 'Desktop'], ['mobile', 'Mobile (slow 4G)']]} />
            <label className="flex items-center gap-2 text-sm text-ink-2">
              Max pages
              <input type="number" min={1} max={200} className={`${inputClass} w-20`} value={maxPages}
                onChange={(e) => setMaxPages(Number(e.target.value))} />
            </label>
            <label className="flex items-center gap-2 text-sm text-ink-2">
              Max depth
              <input type="number" min={0} max={5} className={`${inputClass} w-16`} value={maxDepth}
                onChange={(e) => setMaxDepth(Number(e.target.value))} />
            </label>
            <Button type="submit" disabled={starting}>{starting ? 'Starting…' : 'Start audit'}</Button>
          </form>
        )}
        {startError && <div className="mt-3"><ErrorBox message={startError} /></div>}
      </Card>

      <ScheduleCard project={p} onSaved={project.reload} />

      {trend.length >= 2 && (
        <Card title="Health score over time">
          <ScoreTrend data={trend} />
        </Card>
      )}

      <Card title="Audit history">
        {audits.loading && !audits.data ? <Spinner /> : audits.error ? (
          <ErrorBox message={audits.error} onRetry={audits.reload} />
        ) : !audits.data?.length ? (
          <Empty>No audits yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-2">
              <tr className="border-b border-line">
                <th className="py-2 font-medium">Started</th>
                <th className="py-2 font-medium">Device</th>
                <th className="py-2 font-medium">Status</th>
                <th className="py-2 text-right font-medium">Pages</th>
                <th className="py-2 text-right font-medium">Score</th>
              </tr>
            </thead>
            <tbody>
              {audits.data.map((a) => {
                const band = scoreBand(a.score)
                return (
                  <tr key={a.id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-surface-2/50"
                    onClick={() => navigate(`/audits/${a.id}`)}>
                    <td className="py-2.5">{fmtDate(a.created_at)}</td>
                    <td className="py-2.5 capitalize text-ink-2">{a.device}</td>
                    <td className="py-2.5 capitalize text-ink-2">{a.status}</td>
                    <td className="tabular py-2.5 text-right">{a.pages_crawled}</td>
                    <td className="tabular py-2.5 text-right">
                      {a.score != null ? (
                        <span className="inline-flex items-center gap-1.5">
                          <span className="text-xs" style={{ color: band.color }} aria-hidden>{band.icon}</span>
                          <span className="font-semibold">{a.score}</span>
                        </span>
                      ) : '–'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </div>
        )}
      </Card>
    </div>
  )
}

function ScheduleCard({ project, onSaved }: { project: Project; onSaved: () => void }) {
  const [schedule, setSchedule] = useState(project.schedule)
  const [device, setDevice] = useState(project.schedule_device)
  const [alerts, setAlerts] = useState(project.alerts_enabled)
  const [maxPages, setMaxPages] = useState(project.schedule_max_pages)
  const [message, setMessage] = useState<string>()

  async function save(e: FormEvent) {
    e.preventDefault()
    try {
      await api.setSchedule(project.id, {
        schedule, device, alerts_enabled: alerts, max_pages: maxPages, max_depth: project.schedule_max_depth,
      })
      setMessage('Saved')
      onSaved()
    } catch (err) {
      setMessage((err as Error).message)
    }
  }

  return (
    <Card title="Scheduled audits and alerts">
      <form onSubmit={save} className="flex flex-wrap items-center gap-4">
        <Select label="Run" value={schedule} onChange={setSchedule}
          options={[['off', 'Only when I start it'], ['daily', 'Every day'], ['weekly', 'Every week']]} />
        <Select label="Device" value={device} onChange={setDevice} options={[['desktop', 'Desktop'], ['mobile', 'Mobile']]} />
        <label className="flex items-center gap-2 text-sm text-ink-2">
          Max pages
          <input type="number" min={1} max={200} className={`${inputClass} w-20`} value={maxPages}
            onChange={(e) => setMaxPages(Number(e.target.value))} />
        </label>
        <label className="flex items-center gap-2 text-sm text-ink-2">
          <input type="checkbox" checked={alerts} onChange={(e) => setAlerts(e.target.checked)} />
          Email me if it gets worse
        </label>
        <Button type="submit" variant="ghost">Save</Button>
        {message && <span className="text-sm text-ink-2" role="status">{message}</span>}
      </form>
      {project.next_run_at && <p className="mt-2 text-xs text-ink-2">Next audit: {fmtDate(project.next_run_at)}</p>}
    </Card>
  )
}