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

const AXIS = { stroke: 'var(--color-axis)', tick: { fill: 'var(--color-ink-2)', fontSize: 12 } }

function TooltipBox({ title, value }: { title: string; value: string }) {
  return (
    <div className="rounded-md border border-line bg-surface-2 px-3 py-2 text-xs shadow-lg">
      <div className="text-ink-2">{title}</div>
      <div className="tabular text-sm font-semibold text-ink">{value}</div>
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
