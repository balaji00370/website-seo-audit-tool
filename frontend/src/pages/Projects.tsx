import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Button, Card, Empty, ErrorBox, fmtDate, inputClass, scoreBand, Spinner, useAsync } from '../ui'

export function ProjectsPage() {
  const navigate = useNavigate()
  const projects = useAsync(() => api.listProjects(), [])
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string>()

  async function create(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setFormError(undefined)
    try {
      const project = await api.createProject(name || url, url)
      navigate(`/projects/${project.id}`)
    } catch (err) {
      setFormError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Projects</h1>
        <p className="text-sm text-ink-2">Add a website, then run an audit to find its SEO problems.</p>
      </header>

      <Card title="Add a website">
        <form onSubmit={create} className="flex flex-wrap items-end gap-3">
          <label className="flex w-full flex-col gap-1 text-sm text-ink-2 sm:w-auto sm:flex-1">
            Website address
            <input className={inputClass} required placeholder="https://example.com" value={url}
              onChange={(e) => setUrl(e.target.value)} />
          </label>
          <label className="flex w-full flex-col gap-1 text-sm text-ink-2 sm:w-56">
            Name (optional)
            <input className={inputClass} placeholder="My website" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <Button type="submit" disabled={saving || !url}>{saving ? 'Adding…' : 'Add website'}</Button>
        </form>
        {formError && <div className="mt-3"><ErrorBox message={formError} /></div>}
        <p className="mt-3 text-xs text-ink-2">Only audit sites you own or have permission to test.</p>
      </Card>

      <Card title="Your websites">
        {projects.loading && !projects.data ? <Spinner /> : projects.error ? (
          <ErrorBox message={projects.error} onRetry={projects.reload} />
        ) : !projects.data?.length ? (
          <Empty>No websites yet. Add one above.</Empty>
        ) : (
          <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-2">
              <tr className="border-b border-line">
                <th className="py-2 font-medium">Website</th>
                <th className="py-2 font-medium">Score</th>
                <th className="py-2 font-medium">Last audit</th>
              </tr>
            </thead>
            <tbody>
              {projects.data.map((p) => {
                const audit = p.latest_audit
                const band = scoreBand(audit?.score)
                return (
                  <tr key={p.id} className="border-b border-line/60 last:border-0 hover:bg-surface-2/50">
                    <td className="py-2.5">
                      <Link to={`/projects/${p.id}`} className="font-medium text-ink hover:text-series">{p.name}</Link>
                      <div className="break-all text-xs text-ink-2">{p.root_url}</div>
                    </td>
                    <td className="tabular py-2.5">
                      {audit?.score != null ? (
                        <span className="flex items-center gap-1.5">
                          <span className="text-xs" style={{ color: band.color }} aria-hidden>{band.icon}</span>
                          <span className="font-semibold">{audit.score}</span>
                          <span className="text-xs text-ink-2">{band.label}</span>
                        </span>
                      ) : <span className="text-ink-2">–</span>}
                    </td>
                    <td className="py-2.5 text-ink-2">
                      {audit ? (
                        <Link to={`/audits/${audit.id}`} className="hover:text-ink">
                          {audit.status === 'completed' ? fmtDate(audit.finished_at) : audit.status}
                        </Link>
                      ) : 'Never'}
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
