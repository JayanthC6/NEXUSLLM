import type { RequestHistoryResponse } from '../../types/gateway'
import { useCurrency } from '../../context/currency-context'
import { latency, providerName, utcTime } from '../../utils/formatters'
import { EmptyState } from '../common/PanelState'

export function RecentRequests({ data }: { data: RequestHistoryResponse }) {
  const { currency, formatCost } = useCurrency()
  if (!data.requests.length) return <EmptyState label="No requests recorded in this time range." />
  return (
    <div className="table-scroll">
      <table className="requests-table">
        <thead><tr>
          {['Timestamp (UTC)', 'Request ID', 'Provider', 'Model', 'Cache', 'Status', 'Latency', `Cost (${currency})`].map(label => <th key={label}>{label}</th>)}
        </tr></thead>
        <tbody>
          {data.requests.map(request => (
            <tr key={request.id}>
              <td className="mono" title={request.created_at}>{utcTime(request.created_at)}</td>
              <td className="mono" title={request.id}>{request.id.slice(0, 8)}…</td>
              <td title={`Requested: ${request.requested_provider}`}>{providerName(request.provider)}</td>
              <td className="mono" title={request.model ?? 'No responding model'}>{request.model ?? '—'}</td>
              <td className="mono">
                {request.cache_hit ? <span className="cache-badge">HIT</span> : request.status_code === 429 ? '—' : <span title="No cache hit; may be a miss or a bypass">NO HIT</span>}
              </td>
              <td className="mono">
                <span className={`status-badge ${request.success ? 'success' : request.status_code === 429 ? 'warning' : 'error'}`} title={request.error_type ?? undefined}>
                  <i className="status-dot" />{request.status_code} {request.success ? 'OK' : request.status_code === 429 ? 'LIMIT' : 'ERR'}
                </span>
              </td>
              <td className="mono numeric">{latency(request.gateway_latency_ms)}</td>
              <td className="mono numeric" title={request.estimated_cost == null ? "No recorded cost" : "Original USD: " + request.estimated_cost}>{formatCost(request.estimated_cost)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
