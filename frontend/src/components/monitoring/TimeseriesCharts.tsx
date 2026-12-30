import type { TimeseriesBucket, TimeseriesInterval } from '../../types/timeseries'
import { useCurrency } from '../../context/currency-context'
import { latency, number } from '../../utils/formatters'

const WIDTH = 600
const HEIGHT = 220
const LEFT = 60
const RIGHT = 22
const TOP = 18
const BOTTOM = 42
const PLOT_W = WIDTH - LEFT - RIGHT
const PLOT_H = HEIGHT - TOP - BOTTOM
const BASE = TOP + PLOT_H

const fullUtc = (value: string) => new Date(value).toISOString().replace('T', ' ').slice(0, 16) + ' UTC'
const formatTick = (value: number, interval: TimeseriesInterval) => {
  const date = new Date(value)
  const day = date.toISOString().slice(5, 10)
  return interval === 'day' ? day : day + ' ' + date.toISOString().slice(11, 16)
}

function makeScale(rows: TimeseriesBucket[], interval: TimeseriesInterval) {
  const step = interval === 'day' ? 86400000 : 3600000
  const min = Date.parse(rows[0].timestamp)
  const max = Date.parse(rows[rows.length - 1].timestamp)
  const slots = Math.max(1, (max - min) / step + 1)
  const slotWidth = PLOT_W / slots
  const x = (timestamp: number) => LEFT + (timestamp - min) / step * slotWidth + slotWidth / 2
  const tickCount = Math.min(4, Math.floor(slots))
  const indices = [...new Set(Array.from({ length: tickCount }, (_, i) =>
    tickCount === 1 ? 0 : Math.round(i * (slots - 1) / (tickCount - 1))
  ))]
  const ticks = indices.map(index => min + index * step)
  return { x, ticks, step, slotWidth }
}

function niceAxis(maximum: number, wholeNumbers: boolean) {
  if (maximum <= 0) return { top: 4, ticks: [0, 1, 2, 3, 4] }
  const ideal = maximum / 4
  const power = 10 ** Math.floor(Math.log10(ideal))
  const multiplier = [1, 2, 2.5, 5, 10].find(value => value * power >= ideal) ?? 10
  const step = wholeNumbers ? Math.max(1, Math.ceil(multiplier * power)) : multiplier * power
  const top = Math.ceil(maximum / step) * step
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, index) => index * step)
  return { top, ticks }
}

function PlotGrid({ top, ticks, label, scale, interval }: {
  top: number
  ticks: number[]
  label: (value: number) => string
  scale: ReturnType<typeof makeScale>
  interval: TimeseriesInterval
}) {
  return (
    <g className="monitoring-chart-grid">
      {ticks.map(value => {
        const y = BASE - value / top * PLOT_H
        return <g key={value}>
          <line x1={LEFT} y1={y} x2={WIDTH - RIGHT} y2={y} />
          <text x={LEFT - 9} y={y + 4} textAnchor="end">{label(value)}</text>
        </g>
      })}
      {scale.ticks.map(value => <text key={value} x={scale.x(value)} y={BASE + 21} textAnchor="middle">{formatTick(value, interval)}</text>)}
      <text x={WIDTH - RIGHT} y={HEIGHT - 3} textAnchor="end">UTC</text>
    </g>
  )
}

function RequestsChart({ rows, interval }: { rows: TimeseriesBucket[]; interval: TimeseriesInterval }) {
  const axis = niceAxis(Math.max(...rows.map(row => Math.max(row.total_requests, row.successful_requests + row.failed_requests))), true)
  const scale = makeScale(rows, interval)
  const barWidth = Math.max(0.6, Math.min(38, scale.slotWidth * 0.65))
  const barHeight = (value: number) => value / axis.top * PLOT_H

  return (
    <svg viewBox={'0 0 ' + WIDTH + ' ' + HEIGHT} className="monitoring-chart" role="img" aria-label="Successful and failed requests for recorded time buckets">
      <PlotGrid top={axis.top} ticks={axis.ticks} label={value => number(value)} scale={scale} interval={interval} />
      {rows.map(row => {
        const x = scale.x(Date.parse(row.timestamp)) - barWidth / 2
        const succeeded = barHeight(row.successful_requests)
        const failed = barHeight(row.failed_requests)
        return (
          <g key={row.timestamp}>
            <title>{fullUtc(row.timestamp)}: {number(row.total_requests)} requests; {number(row.successful_requests)} successful; {number(row.failed_requests)} failed; {number(row.cache_hits)} cache hits.</title>
            <rect x={x} y={BASE - succeeded} width={barWidth} height={succeeded} fill="var(--success)" rx={1.5} />
            <rect x={x} y={BASE - succeeded - failed} width={barWidth} height={failed} fill="var(--error)" rx={1.5} />
          </g>
        )
      })}
    </svg>
  )
}

function LatencyChart({ rows, interval }: { rows: TimeseriesBucket[]; interval: TimeseriesInterval }) {
  const measured = rows.filter(row => row.average_latency_ms !== null)
  if (!measured.length) return <div className="monitoring-chart-empty">No recorded latency for this range.</div>
  const axis = niceAxis(Math.max(...measured.map(row => row.average_latency_ms ?? 0)), false)
  const scale = makeScale(rows, interval)
  const y = (ms: number) => BASE - ms / axis.top * PLOT_H

  return (
    <svg viewBox={'0 0 ' + WIDTH + ' ' + HEIGHT} className="monitoring-chart" role="img" aria-label="Average recorded latency in milliseconds over time">
      <PlotGrid top={axis.top} ticks={axis.ticks} label={value => number(Number(value.toFixed(2)))} scale={scale} interval={interval} />
      {rows.map((row, index) => {
        const previous = rows[index - 1]
        if (!previous || previous.average_latency_ms == null || row.average_latency_ms == null) return null
        const currentTime = Date.parse(row.timestamp)
        const previousTime = Date.parse(previous.timestamp)
        // Missing buckets and null latency measurements are not interpolated.
        if (currentTime - previousTime > scale.step) return null
        return <line key={row.timestamp}
          x1={scale.x(previousTime)} y1={y(previous.average_latency_ms)}
          x2={scale.x(currentTime)} y2={y(row.average_latency_ms)}
          stroke="var(--accent)" strokeWidth={2.2} strokeLinecap="round" />
      })}
      {measured.map(row => (
        <circle key={row.timestamp}
          cx={scale.x(Date.parse(row.timestamp))} cy={y(row.average_latency_ms ?? 0)} r={3.8}
          fill="var(--accent)" stroke="var(--surface)" strokeWidth={1.5}>
          <title>{fullUtc(row.timestamp)}: {latency(row.average_latency_ms)}</title>
        </circle>
      ))}
    </svg>
  )
}

export function TimeseriesCharts({ rows, interval }: { rows: TimeseriesBucket[]; interval: TimeseriesInterval }) {
  const { currency, formatCost } = useCurrency()
  if (!rows.length) return null
  return (
    <>
      <div className="monitoring-charts">
        <section className="panel monitoring-chart-panel" aria-labelledby="volume-chart-title">
          <div className="monitoring-chart-header">
            <h3 id="volume-chart-title">Request volume</h3>
            <div className="monitoring-legend"><span><i className="chart-key success" />Success</span><span><i className="chart-key error" />Failed</span></div>
          </div>
          <RequestsChart rows={rows} interval={interval} />
        </section>
        <section className="panel monitoring-chart-panel" aria-labelledby="latency-chart-title">
          <div className="monitoring-chart-header">
            <h3 id="latency-chart-title">Average recorded latency</h3>
            <span className="mono monitoring-muted">ms</span>
          </div>
          <LatencyChart rows={rows} interval={interval} />
        </section>
      </div>
      <p className="monitoring-note">Time axis uses UTC. Only recorded buckets are plotted; gaps are not filled with invented data.</p>
      <details className="panel monitoring-buckets">
        <summary>View recorded {interval === 'day' ? 'daily' : 'hourly'} buckets ({number(rows.length)})</summary>
        <div className="table-scroll">
          <table className="monitoring-table bucket-table">
            <thead><tr>
              <th scope="col">Timestamp (UTC)</th><th scope="col">Requests</th><th scope="col">Successful</th>
              <th scope="col">Failed</th><th scope="col">Cache hits</th><th scope="col">Average latency</th>
              <th scope="col">Tokens</th><th scope="col">Estimated cost ({currency})</th>
            </tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.timestamp}>
                <td className="mono">{fullUtc(row.timestamp)}</td>
                <td className="mono">{number(row.total_requests)}</td>
                <td className="mono">{number(row.successful_requests)}</td>
                <td className="mono">{number(row.failed_requests)}</td>
                <td className="mono">{number(row.cache_hits)}</td>
                <td className="mono">{latency(row.average_latency_ms)}</td>
                <td className="mono">{number(row.total_tokens)}</td>
                <td className="mono">{formatCost(row.estimated_cost)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </details>
    </>
  )
}
