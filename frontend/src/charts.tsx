// Score charts drawn with plain SVG and CSS; the Recharts ones are in rechartsCharts.tsx.
import { lazy, Suspense } from 'react'
import { scoreBand } from './ui'

// ---- score gauge ----------------------------------------------------------

export function ScoreGauge({ score, size = 200 }: { score: number | null; size?: number }) {
  const band = scoreBand(score)
  const stroke = 14
  const r = (size - stroke) / 2
  const cx = size / 2
  const cy = size / 2
  const arc = (from: number, to: number) => {
    // angles in degrees, 180 = left, 0 = right, drawn over the top
    const p = (deg: number) => [cx + r * Math.cos((deg * Math.PI) / 180), cy - r * Math.sin((deg * Math.PI) / 180)]
    const [x1, y1] = p(from)
    const [x2, y2] = p(to)
    return `M ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2}`
  }
  const value = Math.max(0, Math.min(100, score ?? 0))
  const end = 180 - (value / 100) * 180

  return (
    <figure className="flex flex-col items-center" aria-label={`Health score ${score ?? 'not available'} out of 100, ${band.label}`}>
      <svg width={size} height={size / 2 + stroke} viewBox={`0 0 ${size} ${size / 2 + stroke}`} role="img">
        <path d={arc(180, 0)} fill="none" stroke="var(--color-line)" strokeWidth={stroke} strokeLinecap="round" />
        {score != null && value > 0 && (
          <path d={arc(180, end)} fill="none" stroke={band.color} strokeWidth={stroke} strokeLinecap="round" />
        )}
        <text x={cx} y={cy - 6} textAnchor="middle" fill="var(--color-ink)" fontSize={size / 4.5} fontWeight={700}>
          {score ?? '–'}
        </text>
        <text x={cx} y={cy + 12} textAnchor="middle" fill="var(--color-ink-2)" fontSize={12}>out of 100</text>
      </svg>
      <figcaption className="mt-1 flex items-center gap-1.5 text-sm font-medium text-ink">
        <span className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold text-page"
          style={{ background: band.color }} aria-hidden>{band.icon}</span>
        {band.label}
      </figcaption>
    </figure>
  )
}

// ---- small score meter (category scores) ----------------------------------

export function ScoreMeter({ label, score }: { label: string; score: number | null }) {
  const band = scoreBand(score)
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between text-sm">
        <span className="text-ink-2">{label}</span>
        <span className="tabular flex items-center gap-1 font-semibold text-ink">
          <span className="text-xs" style={{ color: band.color }} aria-hidden>{band.icon}</span>
          {score ?? '–'}
          <span className="sr-only">{band.label}</span>
        </span>
      </div>
      <div className="h-1.5 rounded-full bg-line">
        <div className="h-1.5 rounded-full" style={{ width: `${score ?? 0}%`, background: band.color }} />
      </div>
    </div>
  )
}

// ---- Recharts charts, downloaded only when first shown ---------------------

const LazyBars = lazy(() => import('./rechartsCharts').then((m) => ({ default: m.CategoryBars })))
const LazyTrend = lazy(() => import('./rechartsCharts').then((m) => ({ default: m.ScoreTrend })))

export function CategoryBars(props: { data: { name: string; count: number }[] }) {
  return (
    <Suspense fallback={<div style={{ height: props.data.length * 36 + 30 }} />}>
      <LazyBars {...props} />
    </Suspense>
  )
}

export function ScoreTrend(props: { data: { label: string; score: number }[] }) {
  return (
    <Suspense fallback={<div style={{ height: 220 }} />}>
      <LazyTrend {...props} />
    </Suspense>
  )
}
