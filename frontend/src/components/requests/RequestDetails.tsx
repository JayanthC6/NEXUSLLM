import { useState } from 'react'
import { Check, Copy, ScrollText } from 'lucide-react'
import type { RequestRecord } from '../../types/gateway'
import { useCurrency } from '../../context/currency-context'
import { latency, number, providerName } from '../../utils/formatters'

import { formatUtc, providerLabel, tokenCount } from '../../utils/requestFormatters'

const isRateLimited = (request: RequestRecord) => request.status_code === 429 && request.error_type === 'RateLimitExceeded'

export function RequestStatus({ request }: { request: RequestRecord }) {
  const tone = request.success ? 'success' : request.status_code === 429 ? 'warning' : 'error'
  return <span className={'status-badge mono ' + tone} title={request.error_type ?? undefined}>
    <i className="status-dot" aria-hidden="true" />{request.status_code}
  </span>
}

export function RequestCache({ request }: { request: RequestRecord }) {
  if (request.cache_hit) return <span className="cache-badge mono">Hit</span>
  if (isRateLimited(request)) return <span className="logs-muted">—</span>
  return <span className="logs-muted mono" title="No cache hit recorded; may be a miss or bypass">No hit</span>
}

function RequestPath({ request }: { request: RequestRecord }) {
  const rateLimited = isRateLimited(request)
  const stages: { label: string; value: string; tone: string }[] = []
  if (rateLimited) stages.push({ label: 'Rate limit blocked', value: '429', tone: 'error' })
  stages.push({
    label: 'Cache',
    value: request.cache_hit ? 'Hit' : rateLimited ? 'Not recorded' : 'No hit',
    tone: request.cache_hit ? 'success' : 'muted',
  })
  stages.push({
    label: 'Attempted providers',
    value: request.attempted_providers.length ? request.attempted_providers.map(providerName).join(' → ') : 'None recorded',
    tone: request.attempted_providers.length ? 'accent' : 'muted',
  })
  if (request.skipped_providers.length) {
    stages.push({ label: 'Skipped providers', value: request.skipped_providers.map(providerName).join(', '), tone: 'warning' })
  }
  if (request.retry_count > 0) stages.push({ label: 'Retries', value: number(request.retry_count), tone: 'warning' })
  if (request.fallback_used) stages.push({ label: 'Fallback used', value: 'Yes', tone: 'warning' })
  stages.push({
    label: request.success ? 'Response' : 'Request failed',
    value: request.success ? providerLabel(request.provider) : String(request.status_code),
    tone: request.success ? 'success' : 'error',
  })
  return <>
    <h3 className="logs-detail-heading">Request path</h3>
    <div className="logs-path">
      {stages.map(stage => <div className={'logs-stage ' + stage.tone} key={stage.label}>
        <i className="logs-stage-dot" aria-hidden="true" />
        <span>{stage.label}</span>
        <span className="mono logs-stage-value">{stage.value}</span>
      </div>)}
    </div>
    <p className="logs-note">Recorded routing metadata, not a timed event trace.</p>
  </>
}

export function RequestDetails({ request }: { request: RequestRecord }) {
  const { currency, formatCost } = useCurrency()
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle')
  async function copyId() {
    try {
      await navigator.clipboard.writeText(request.id)
      setCopyState('copied')
    } catch {
      setCopyState('failed')
    }
  }

  const rows = [
    ['Requested provider', providerLabel(request.requested_provider)],
    ['Actual provider', providerLabel(request.provider)],
    ['Model', request.model ?? '—'],
    ['Status', String(request.status_code)],
    ['Success', request.success ? 'Yes' : 'No'],
    ['Error type', request.error_type ?? '—'],
    ['Gateway latency', latency(request.gateway_latency_ms)],
    ['Provider latency', latency(request.latency_ms)],
    ['Cache hit', request.cache_hit ? 'Yes' : 'No'],
    ['Fallback used', request.fallback_used ? 'Yes' : 'No'],
    ['Retries', number(request.retry_count)],
    ['Input tokens', tokenCount(request.input_tokens)],
    ['Output tokens', tokenCount(request.output_tokens)],
    ['Total tokens', tokenCount(request.total_tokens)],
    [`Estimated cost (${currency})`, formatCost(request.estimated_cost)],
  ]

  return (
    <aside className="panel logs-detail-panel" aria-label="Selected request details">
      <div className="logs-detail-top">
        <div>
          <h2>Request details</h2>
          <p className="mono logs-muted">{formatUtc(request.created_at)}</p>
        </div>
        <RequestStatus request={request} />
      </div>
      <div className="logs-id-box">
        <span className="mono" title={request.id}>{request.id}</span>
        <button type="button" className="button logs-copy" aria-label="Copy full request ID" onClick={() => { void copyId() }}>
          {copyState === 'copied' ? <Check size={14} /> : <Copy size={14} />}
        </button>
      </div>
      {copyState === 'copied' && <p className="logs-note" role="status">Request ID copied.</p>}
      {copyState === 'failed' && <p className="logs-note" role="alert">Clipboard unavailable. Select and copy the ID manually.</p>}
      <dl className="logs-detail-data">
        {rows.map(([label, value]) => <div key={label} className="logs-detail-row">
          <dt>{label}</dt>
          <dd className={'mono' + (label === 'Error type' && request.error_type ? ' logs-error-text' : '')}>{value}</dd>
        </div>)}
      </dl>
      <RequestPath request={request} />
    </aside>
  )
}

export function NoRequestSelected() {
  return <aside className="panel logs-detail-panel logs-empty-detail">
    <ScrollText size={22} aria-hidden="true" />
    <p>No request selected.</p>
  </aside>
}
