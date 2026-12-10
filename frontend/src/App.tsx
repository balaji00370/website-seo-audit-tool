import { useEffect, useState, type FormEvent } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useMatch } from 'react-router-dom'
import { AuditLayout, AuditOverview } from './pages/Audit'
import { api, type User } from './api'
import { Button, Card, ErrorBox, inputClass, Spinner } from './ui'
import { CompareView, IssuesView, LinksView, PageDetailView, PagesView, PerformanceView } from './pages/AuditViews'
import { ProjectPage } from './pages/Project'
import { ProjectsPage } from './pages/Projects'

const navClass = ({ isActive }: { isActive: boolean }) =>
  `block whitespace-nowrap rounded-md px-3 py-1.5 text-sm ${isActive ? 'bg-surface-2 text-ink font-medium' : 'text-ink-2 hover:text-ink hover:bg-surface-2/60'}`

function Sidebar({ user, onLogout }: { user: User; onLogout: () => void }) {
  const audit = useMatch('/audits/:auditId/*')
  const id = audit?.params.auditId
  // A sidebar on wide screens; on phones, a top bar with a scrollable row of sections.
  return (
    <aside className="flex shrink-0 flex-col border-b border-line bg-surface p-3 md:w-56 md:border-r md:border-b-0">
      <div className="mb-2 flex items-center justify-between gap-3 md:mb-6">
        <NavLink to="/" className="flex items-center gap-2 px-2 py-1">
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-series-strong text-sm font-bold text-white">S</span>
          <span className="font-semibold">SEO Audit</span>
        </NavLink>
        <button className="px-2 py-1.5 text-sm text-ink-2 hover:text-ink md:hidden" onClick={onLogout}>Sign out</button>
      </div>
      <nav className="flex gap-1 overflow-x-auto md:flex-col" aria-label="Main">
        <NavLink to="/" end className={navClass}>Projects</NavLink>
        {id && (
          <>
            <div className="hidden px-3 pt-5 pb-1 text-xs font-medium uppercase tracking-wide text-ink-2 md:block">Audit #{id}</div>
            <NavLink to={`/audits/${id}`} end className={navClass}>Overview</NavLink>
            <NavLink to={`/audits/${id}/issues`} className={navClass}>Issues</NavLink>
            <NavLink to={`/audits/${id}/pages`} className={navClass}>Crawled pages</NavLink>
            <NavLink to={`/audits/${id}/links`} className={navClass}>Broken links</NavLink>
            <NavLink to={`/audits/${id}/performance`} className={navClass}>Page speed</NavLink>
            <NavLink to={`/audits/${id}/compare`} className={navClass}>Compare</NavLink>
          </>
        )}
      </nav>
      <div className="mt-auto hidden space-y-1 border-t border-line pt-3 md:block">
        <p className="truncate px-3 text-xs text-ink-2" title={user.email}>{user.email}</p>
        <button className="px-3 py-1.5 text-sm text-ink-2 hover:text-ink" onClick={onLogout}>Sign out</button>
      </div>
    </aside>
  )
}

function SignIn({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [creating, setCreating] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(undefined)
    try {
      onSignedIn(await (creating ? api.register : api.login)(email, password))
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <Card title={creating ? 'Create your account' : 'Sign in to SEO Audit'} className="w-full max-w-sm">
        <form onSubmit={submit} className="flex flex-col gap-3">
          <label className="flex flex-col gap-1 text-sm text-ink-2">
            Email
            <input className={inputClass} type="email" required autoComplete="email" value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-sm text-ink-2">
            Password{creating && ' (at least 8 characters)'}
            <input className={inputClass} type="password" required minLength={creating ? 8 : 1}
              autoComplete={creating ? 'new-password' : 'current-password'} value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </label>
          {error && <ErrorBox message={error} />}
          <Button type="submit" disabled={busy}>{creating ? 'Create account' : 'Sign in'}</Button>
        </form>
        <button className="mt-3 text-sm text-series hover:underline" onClick={() => { setCreating(!creating); setError(undefined) }}>
          {creating ? 'I already have an account' : 'Create an account'}
        </button>
      </Card>
    </main>
  )
}

export default function App() {
  const [user, setUser] = useState<User | null>()

  useEffect(() => {
    const signedOut = () => setUser(null)
    window.addEventListener('signed-out', signedOut)
    api.me().then(setUser).catch(signedOut)
    return () => window.removeEventListener('signed-out', signedOut)
  }, [])

  if (user === undefined) return <Spinner />
  if (!user) return <SignIn onSignedIn={setUser} />

  async function logout() {
    await api.logout()
    setUser(null)
  }

  return (
    <BrowserRouter>
      <div className="flex min-h-screen flex-col md:flex-row">
        <Sidebar user={user} onLogout={logout} />
        <main className="min-w-0 flex-1 p-3 sm:p-6">
          <Routes>
            <Route path="/" element={<ProjectsPage />} />
            <Route path="/projects/:projectId" element={<ProjectPage />} />
            <Route path="/audits/:auditId" element={<AuditLayout />}>
              <Route index element={<AuditOverview />} />
              <Route path="issues" element={<IssuesView />} />
              <Route path="pages" element={<PagesView />} />
              <Route path="pages/:pageId" element={<PageDetailView />} />
              <Route path="links" element={<LinksView />} />
              <Route path="performance" element={<PerformanceView />} />
              <Route path="compare" element={<CompareView />} />
            </Route>
            <Route path="*" element={<p className="text-ink-2">Page not found.</p>} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}
