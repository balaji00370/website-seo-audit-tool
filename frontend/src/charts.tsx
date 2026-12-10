// Charts follow the dataviz skill: one blue for single-series charts, hairline grid,
// 4px rounded bar ends, 2px lines, hover tooltips, status colour only with icon + label.
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { scoreBand } from './ui'

const AXIS = { stroke: 'var(--color-axis)', tick: { fill: 'var(--color-ink-2)', fontSize: 12 } }

function TooltipBox({ title, value }: { title: string; value: string }) {
  return (
    <div className="rounded-md border border-line bg-surface-2 px-3 py-2 text-xs shadow-lg">
      <div className="text-ink-2">{title}</div>
      <div className="tabular text-sm font-semibold text-ink">{value}</div>
    </div>
  )
}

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

// ---- issues by category ---------------------------------------------------

export function CategoryBars({ data }: { data: { name: string; count: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={data.length * 36 + 30}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }} barCategoryGap={10}>
        <CartesianGrid horizontal={false} stroke="var(--color-line)" />
        <XAxis type="number" allowDecimals={false} {...AXIS} tickLine={false} />
        <YAxis type="category" dataKey="name" width={96} {...AXIS} tickLine={false} axisLine={false} />
        <Tooltip
          cursor={{ fill: 'rgba(255,255,255,0.04)' }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <TooltipBox title={String(payload[0].payload.name)} value={`${payload[0].value} issues`} />
            ) : null
          }
        />
        <Bar dataKey="count" fill="var(--color-series)" radius={[0, 4, 4, 0]} maxBarSize={18} />
      </BarChart>
    </ResponsiveContainer>
  )
}

// ---- score over time --------------------------------------------------------

export function ScoreTrend({ data }: { data: { label: string; score: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: -16 }}>
        <CartesianGrid vertical={false} stroke="var(--color-line)" />
        <XAxis dataKey="label" {...AXIS} tickLine={false} />
        <YAxis domain={[0, 100]} ticks={[0, 50, 90, 100]} {...AXIS} tickLine={false} axisLine={false} />
        <Tooltip
          cursor={{ stroke: 'var(--color-axis)' }}
          content={({ active, payload }) =>
            active && payload?.length ? (
              <TooltipBox title={String(payload[0].payload.label)} value={`Score ${payload[0].value}`} />
            ) : null
          }
        />
        <Line type="monotone" dataKey="score" stroke="var(--color-series)" strokeWidth={2}
          dot={{ r: 4, fill: 'var(--color-series)', stroke: 'var(--color-surface)', strokeWidth: 2 }}
          activeDot={{ r: 6, stroke: 'var(--color-surface)', strokeWidth: 2 }} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}
