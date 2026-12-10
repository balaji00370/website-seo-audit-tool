import { useCallback, useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { Severity } from './api'

// ---- data loading -------------------------------------------------------

export function useAsync<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string>()
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    load()
      .then((value) => {
        if (!cancelled) {
          setData(value)
          setError(undefined)
        }
      })
      .catch((e: Error) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload }
}

// ---- formatting ---------------------------------------------------------

export const fmtMs = (ms: number | null | undefined) =>
  ms == null ? '–' : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`

export const fmtBytes = (b: number | null | undefined) =>
  b == null ? '–' : b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round(b / 1e3)} KB`

export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '–'

export const shortUrl = (url: string) => {
  try {
    const u = new URL(url)
    return u.pathname + u.search || '/'
  } catch {
    return url
  }
}

export function scoreBand(score: number | null | undefined) {
  if (score == null) return { label: 'No score', color: 'var(--color-ink-2)', icon: '–' }
  if (score >= 90) return { label: 'Good', color: 'var(--color-good)', icon: '✓' }
  if (score >= 50) return { label: 'Needs work', color: 'var(--color-warning)', icon: '!' }
  return { label: 'Poor', color: 'var(--color-critical)', icon: '✕' }
}

// ---- building blocks ----------------------------------------------------

export function Card({ title, actions, children, className = '' }: {
  title?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`min-w-0 rounded-lg border border-line bg-surface p-4 ${className}`}>
      {(title || actions) && (
        <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function Button({ variant = 'primary', className = '', ...props }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'ghost' | 'danger' }) {
  const styles = {
    primary: 'bg-series-strong text-white hover:bg-series',
    ghost: 'border border-line text-ink hover:bg-surface-2',
    danger: 'border border-line text-critical hover:bg-surface-2',
  }[variant]
  return (
    <button
      className={`rounded-md px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
      {...props}
    />
  )
}

export const inputClass =
  'rounded-md border border-line bg-page px-3 py-1.5 text-base sm:text-sm text-ink placeholder:text-ink-2 focus:border-series focus:outline-none'

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 p-6 text-sm text-ink-2" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-series" />
      {label}
    </div>
  )
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-md border border-critical/40 bg-critical/10 p-3 text-sm" role="alert">
      <span><span className="mr-2 font-bold text-critical">✕</span>{message}</span>
      {onRetry && <Button variant="ghost" onClick={onRetry}>Try again</Button>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="p-6 text-center text-sm text-ink-2">{children}</p>
}

const SEVERITY_STYLE: Record<Severity, { color: string; icon: string; label: string }> = {
  critical: { color: 'var(--color-critical)', icon: '✕', label: 'Critical' },
  warning: { color: 'var(--color-warning)', icon: '!', label: 'Warning' },
  notice: { color: 'var(--color-ink-2)', icon: 'i', label: 'Notice' },
}

export function SeverityIcon({ severity }: { severity: Severity }) {
  const s = SEVERITY_STYLE[severity]
  return (
    <span
      className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-page"
      style={{ background: s.color }}
      aria-hidden
    >
      {s.icon}
    </span>
  )
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink">
      <SeverityIcon severity={severity} />
      {SEVERITY_STYLE[severity].label}
    </span>
  )
}

export function StatusCode({ code }: { code: number | null }) {
  const color =
    code == null || code >= 400 ? 'var(--color-critical)' : code >= 300 ? 'var(--color-warning)' : 'var(--color-good)'
  return (
    <span className="tabular inline-flex items-center gap-1.5 text-xs font-medium text-ink">
      <span className="h-2 w-2 rounded-full" style={{ background: color }} aria-hidden />
      {code ?? 'Failed'}
    </span>
  )
}

export function Pagination({ page, pageSize, total, onChange }: {
  page: number
  pageSize: number
  total: number
  onChange: (page: number) => void
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  if (total <= pageSize) return null
  return (
    <div className="mt-3 flex flex-wrap items-center justify-end gap-2 text-sm text-ink-2">
      <span className="tabular">Page {page} of {pages} · {total} rows</span>
      <Button variant="ghost" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</Button>
      <Button variant="ghost" disabled={page >= pages} onClick={() => onChange(page + 1)}>Next</Button>
    </div>
  )
}

export function Select<T extends string>({ value, onChange, options, label }: {
  value: T
  onChange: (value: T) => void
  options: [T, string][]
  label: string
}) {
  return (
    <label className="flex min-w-0 max-w-full items-center gap-2 text-sm text-ink-2">
      {label}
      <select className={`${inputClass} min-w-0`} value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
  )
}
