import type { TimeseriesBucket } from '../../types/timeseries'
import { number } from '../../utils/formatters'
import { numericCost, recordedCost } from '../../utils/recordedCost'

const WIDTH = 600
const HEIGHT = 232
const LEFT = 82
const RIGHT = 22
const TOP = 16
const BOTTOM = 38
const PLOT_W = WIDTH - LEFT - RIGHT
const PLOT_H = HEIGHT - TOP - BOTTOM
const BASE = TOP + PLOT_H
const DAY = 86400000

function makeAxis(maximum: number, integer: boolean) {
  if (maximum <= 0) return integer ? { top: 4, ticks: [0, 1, 2, 3, 4] } : { top: 1, ticks: [0, 0.25, 0.5, 0.75, 1] }
  const ideal = maximum / 4
  const scale = 10 ** Math.floor(Math.log10(ideal))
  const multiplier = [1, 2, 2.5, 5, 10].find(value => value * scale >= ideal) ?? 10
  const step = integer ? Math.max(1, Math.ceil(multiplier * scale)) : multiplier * scale
  const top = Math.ceil(maximum / step) * step
  return { top, ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, index) => index * step) }
}

const dayLabel = (timestamp: string | number) => new Date(timestamp).toISOString().slice(0, 10)
const chartCostLabel = (value: number, currency?: string) => {
  if (value === 0) return currency === 'USD' ? '$0' : '0'
  const amount = value.toLocaleString('en-US', { useGrouping: false, maximumFractionDigits: 10 })
  const label = amount === '0' ? value.toExponential(1) : amount
  return currency === 'USD' ? '$' + label : label
}

function UsageBarChart({ rows, metric, currency }: {
  rows: TimeseriesBucket[]
  metric: 'tokens' | 'cost'
  currency?: string
}) {
  const costChart = metric === 'cost'
  const values = rows.map(row => costChart ? numericCost(row.estimated_cost) : row.total_tokens)
  const measured = values.filter((value): value is number => value !== null)
  if (!measured.length) {
    return <div className="usage-chart-empty">No recorded costs in this range.</div>
  }
  const first = Date.parse(rows[0].timestamp)
  const last = Date.parse(rows[rows.length - 1].timestamp)
  const slots = Math.max(1, Math.round((last - first) / DAY) + 1)
  const slotWidth = PLOT_W / slots
  const x = (timestamp: number) => LEFT + ((timestamp - first) / DAY + 0.5) * slotWidth
  const axis = makeAxis(Math.max(...measured), !costChart)
  const ticks = Math.min(slots, 4)
  const tickIndices = Array.from({ length: ticks }, (_, index) =>
    ticks === 1 ? 0 : Math.round(index * (slots - 1) / (ticks - 1)))
  const barWidth = Math.min(38, Math.max(0.8, slotWidth * 0.65))
  return (
    <svg viewBox={'0 0 ' + WIDTH + ' ' + HEIGHT} className="usage-chart"
      role="img" aria-label={costChart ? 'Recorded estimated cost by UTC day' : 'Recorded tokens by UTC day'}>
      <g className="usage-chart-grid">
        {axis.ticks.map(value => {
          const y = BASE - value / axis.top * PLOT_H
          return <g key={value}>
            <line x1={LEFT} y1={y} x2={WIDTH - RIGHT} y2={y} />
            <text x={LEFT - 8} y={y + 4} textAnchor="end">{costChart ? chartCostLabel(value, currency) : number(value)}</text>
          </g>
        })}
        {tickIndices.map(index => {
          const stamp = first + index * DAY
          return <text key={stamp} x={x(stamp)} y={BASE + 21} textAnchor="middle">{dayLabel(stamp).slice(5)}</text>
        })}
        <text x={WIDTH - RIGHT} y={HEIGHT - 3} textAnchor="end">UTC</text>
      </g>
      {rows.map((row, index) => {
        const value = values[index]
        if (value === null) return null
        const height = value / axis.top * PLOT_H
        const center = x(Date.parse(row.timestamp))
        return <g key={row.timestamp}>
          <title>{dayLabel(row.timestamp)}: {costChart ? recordedCost(row.estimated_cost, currency) : number(row.total_tokens) + ' recorded tokens'}</title>
          {height > 0 ?
            <rect x={center - barWidth / 2} y={BASE - height} width={barWidth} height={height} rx={1.5}
              fill={costChart ? 'var(--success)' : 'var(--accent)'} />
            : <line x1={center - barWidth / 3} x2={center + barWidth / 3} y1={BASE} y2={BASE}
                stroke={costChart ? 'var(--success)' : 'var(--accent)'} strokeWidth={2} />}
        </g>
      })}
    </svg>
  )
}

export function UsageCharts({ rows, currency }: { rows: TimeseriesBucket[]; currency?: string }) {
  if (!rows.length) return null
  return (
    <>
      <div className="usage-charts">
        <section className="panel usage-chart-panel" aria-labelledby="tokens-chart-heading">
          <div className="usage-chart-heading"><h2 id="tokens-chart-heading">Token usage over time</h2><span>Daily</span></div>
          <UsageBarChart rows={rows} metric="tokens" currency={currency} />
        </section>
        <section className="panel usage-chart-panel" aria-labelledby="cost-chart-heading">
          <div className="usage-chart-heading"><h2 id="cost-chart-heading">Cost over time</h2><span>{currency ?? 'Reported units'} · Daily</span></div>
          <UsageBarChart rows={rows} metric="cost" currency={currency} />
        </section>
      </div>
      <details className="panel usage-buckets">
        <summary>View exact daily values ({number(rows.length)} recorded buckets)</summary>
        <div className="table-scroll">
          <table className="usage-table usage-bucket-table">
            <thead><tr><th scope="col">Date (UTC)</th><th scope="col">Requests</th>
              <th scope="col">Recorded tokens</th><th scope="col">Cache hits</th><th scope="col">Estimated cost</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.timestamp}>
                <td className="mono">{dayLabel(row.timestamp)}</td>
                <td className="mono">{number(row.total_requests)}</td>
                <td className="mono">{number(row.total_tokens)}</td>
                <td className="mono">{number(row.cache_hits)}</td>
                <td className="mono">{recordedCost(row.estimated_cost, currency)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </details>
      <p className="usage-note">Only returned UTC buckets are plotted. Unknown costs and missing dates are not replaced with zeroes; daily costs include recorded estimates only.</p>
    </>
  )
}
