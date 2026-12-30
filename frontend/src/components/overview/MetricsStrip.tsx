import type { OverviewResponse } from '../../types/gateway'
import { useCurrency } from '../../context/currency-context'
import { latency, number, percent } from '../../utils/formatters'

export function MetricsStrip({ data }: { data: OverviewResponse }) {
  const { currency, formatCost } = useCurrency()
  const hasRequests = data.total_requests > 0
  const items = [
    { label: 'Requests', value: number(data.total_requests) },
    { label: 'Success', value: hasRequests ? percent(data.success_rate) : '—' },
    { label: 'Average', value: latency(data.average_latency_ms), note: 'Average recorded gateway processing latency' },
    { label: 'P95', value: latency(data.p95_latency_ms), note: '95th percentile of recorded gateway processing latency' },
    { label: 'Cached', value: hasRequests ? percent(data.cache_hit_percentage) : '—', note: 'Cached requests as a percentage of all logged requests' },
    { label: `Recorded cost (${currency})`, value: data.cost_recorded_requests > 0 ? formatCost(data.total_estimated_cost) : '—', note: `Estimated cost; ${data.cost_recorded_requests} of ${data.total_requests} requests have recorded costs. Not actual billing.` },
  ]
  return (
    <div className="metrics-strip" aria-label="Historical gateway metrics">
      {items.map(item => <div className="metric-cell" key={item.label} title={item.note}>
        <span className="metric-label">{item.label}</span>
        <strong className="metric-value mono">{item.value}</strong>
      </div>)}
    </div>
  )
}
