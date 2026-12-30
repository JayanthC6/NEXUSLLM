import { useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { fetchRequestLogs } from '../api/requestLogs'
import type { RequestLogFilters, RequestProviderFilter } from '../api/requestLogs'
import type { RequestRecord } from '../types/gateway'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { EmptyState, ErrorState, LoadingState } from '../components/common/PanelState'
import { RequestDetails, NoRequestSelected, RequestStatus, RequestCache } from '../components/requests/RequestDetails'
import { formatUtc, providerLabel, tokenCount } from '../utils/requestFormatters'
import { useCurrency } from '../context/currency-context'
import { latency, number, utcTime } from '../utils/formatters'
import './request-logs.css'

const defaults: RequestLogFilters = { days: 7, provider: '', statusCode: null, page: 1, pageSize: 20 }

function LogsTable({ rows, selectedId, onSelect }: { rows: RequestRecord[]; selectedId?: string; onSelect: (id: string) => void }) {
  const { currency, formatCost } = useCurrency()
  return <div className="table-scroll">
    <table className="logs-table">
      <thead><tr>
        <th scope="col">Time (UTC)</th><th scope="col">Request ID</th><th scope="col">Provider</th>
        <th scope="col">Model</th><th scope="col">Status</th><th scope="col">Latency</th>
        <th scope="col">Cache</th><th scope="col">Retries</th><th scope="col">Tokens</th><th scope="col">Cost ({currency})</th>
      </tr></thead>
      <tbody>{rows.map(request => (
        <tr key={request.id} className={request.id === selectedId ? 'logs-selected' : ''} onClick={() => onSelect(request.id)}>
          <td className="mono logs-time" title={formatUtc(request.created_at)}>
            <span>{request.created_at.slice(5, 10)}</span>
            <span>{utcTime(request.created_at).slice(0, 8)}</span>
          </td>
          <td><button type="button" className="logs-select-id mono" title={request.id}
            aria-label={'Show details for request ' + request.id}
            aria-pressed={request.id === selectedId}
            onClick={event => { event.stopPropagation(); onSelect(request.id) }}>
            {request.id.slice(0, 8)}…
          </button></td>
          <td title={'Requested: ' + providerLabel(request.requested_provider)}>{providerLabel(request.provider)}</td>
          <td className="mono logs-model" title={request.model ?? 'No model recorded'}>{request.model ?? '—'}</td>
          <td><RequestStatus request={request} /></td>
          <td className="mono logs-numeric" title="Gateway end-to-end latency">{latency(request.gateway_latency_ms)}</td>
          <td><RequestCache request={request} /></td>
          <td className="mono logs-numeric">{number(request.retry_count)}</td>
          <td className="mono logs-numeric">{tokenCount(request.total_tokens)}</td>
          <td className="mono logs-numeric" title={request.estimated_cost == null ? 'No cost recorded' : 'Original USD: ' + request.estimated_cost}>{formatCost(request.estimated_cost)}</td>
        </tr>
      ))}</tbody>
    </table>
  </div>
}

export default function RequestLogs() {
  const [filters, setFilters] = useState<RequestLogFilters>(defaults)
  const [statusDraft, setStatusDraft] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const logs = useQuery({
    queryKey: ['request-logs', filters],
    queryFn: ({ signal }) => fetchRequestLogs(filters, signal),
  })
  const data = logs.isError ? undefined : logs.data
  const rows = data?.requests ?? []
  const selected = rows.find(row => row.id === selectedId) ?? rows[0]
  const draftStatus = statusDraft.trim()
  const validStatus = draftStatus === '' || (/^\d{3}$/.test(draftStatus) && Number(draftStatus) >= 100 && Number(draftStatus) <= 599)
  const statusDirty = draftStatus !== (filters.statusCode === null ? '' : String(filters.statusCode))
  const maxPage = Math.min(data?.total_pages ?? 0, 10000)
  const canPrevious = !logs.isFetching && filters.page > 1
  const canNext = !logs.isFetching && !!data && filters.page < maxPage
  const filtered = filters.provider !== '' || filters.statusCode !== null || filters.days !== defaults.days || filters.pageSize !== defaults.pageSize

  function updateFilters(changes: Partial<RequestLogFilters>) {
    setSelectedId(null)
    setFilters(previous => ({ ...previous, ...changes, page: 1 }))
  }

  function applyStatus(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!validStatus || !statusDirty) return
    updateFilters({ statusCode: draftStatus ? Number(draftStatus) : null })
  }

  function changePage(page: number) {
    if (page < 1 || page > 10000) return
    setSelectedId(null)
    setFilters(previous => ({ ...previous, page }))
  }

  function resetFilters() {
    setStatusDraft('')
    setSelectedId(null)
    setFilters(defaults)
  }

  const firstResult = data && rows.length > 0 ? (data.page - 1) * data.page_size + 1 : 0
  const lastResult = data && rows.length > 0 ? firstResult + rows.length - 1 : 0

  return (
    <div className="logs-page">
      <header className="page-header">
        <div><h1>Request Logs</h1><p>Inspect recorded gateway requests and routing outcomes.</p></div>
        <div className="desktop-theme"><ThemeSwitcher /></div>
      </header>

      <div className="logs-toolbar">
        <div className="logs-filters">
          <div className="range-control">
            <select aria-label="Filter by final provider" value={filters.provider}
              onChange={event => updateFilters({ provider: event.target.value as RequestProviderFilter })}>
              <option value="">All providers</option>
              <option value="gemini">Gemini</option><option value="groq">Groq</option>
              <option value="unattributed">Unattributed</option>
            </select><ChevronDown size={13} aria-hidden="true" />
          </div>
          <form className="logs-status-form" onSubmit={applyStatus}>
            <input className="logs-status-input mono" type="text" inputMode="numeric" list="logs-status-options"
              maxLength={3} placeholder="All statuses" aria-label="Exact HTTP status code (100–599)"
              aria-invalid={!validStatus}
              value={statusDraft} onChange={event => setStatusDraft(event.target.value)} />
            <datalist id="logs-status-options">
              <option value="200" label="OK" /><option value="422" label="Validation error" />
              <option value="429" label="Too many requests" /><option value="500" label="Server error" />
              <option value="502" label="Bad gateway" /><option value="503" label="Unavailable" />
              <option value="504" label="Gateway timeout" />
            </datalist>
            <button className="button" type="submit" disabled={!validStatus || !statusDirty}>Apply status</button>
          </form>
          <div className="range-control">
            <CalendarDays size={15} aria-hidden="true" />
            <select aria-label="Request date range" value={filters.days} onChange={event => updateFilters({ days: Number(event.target.value) })}>
              <option value={1}>Last 24 hours</option><option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select><ChevronDown size={13} aria-hidden="true" />
          </div>
          <div className="range-control">
            <select aria-label="Rows per page" value={filters.pageSize} onChange={event => updateFilters({ pageSize: Number(event.target.value) })}>
              <option value={5}>5 / page</option><option value={10}>10 / page</option>
              <option value={20}>20 / page</option><option value={50}>50 / page</option><option value={100}>100 / page</option>
            </select><ChevronDown size={13} aria-hidden="true" />
          </div>
          {(filtered || statusDraft !== '') && <button type="button" className="button" onClick={resetFilters}>Reset</button>}
        </div>
        <button className="button" type="button" disabled={logs.isFetching} onClick={() => { void logs.refetch() }}>
          <RefreshCw size={14} className={logs.isFetching ? 'animate-spin' : ''} />Refresh
        </button>
      </div>

      {!validStatus && <p className="logs-error-text logs-note" role="alert">Enter an HTTP status from 100 to 599, or clear the field.</p>}
      {validStatus && statusDirty && <p className="logs-note" role="status">Apply the status filter to update the results.</p>}

      <div className="logs-layout">
        <div className="logs-list">
          <section className="panel logs-table-panel" aria-label="Recorded requests">
            {logs.isError ? <ErrorState error={logs.error} retry={() => { void logs.refetch() }} />
              : logs.isPending ? <LoadingState label="Loading request logs…" />
              : rows.length === 0 ? <EmptyState label="No requests match the selected filters or page." />
              : <LogsTable rows={rows} selectedId={selected?.id} onSelect={setSelectedId} />}
          </section>
          <footer className="logs-pagination">
            <span className="mono logs-muted" aria-live="polite">
              {data ? rows.length ? 'Showing ' + number(firstResult) + '–' + number(lastResult) + ' of ' + number(data.total)
                : 'Showing 0 of ' + number(data.total) : '—'}
            </span>
            <div className="logs-pagination-controls">
              <button type="button" className="button" disabled={!canPrevious} onClick={() => changePage(filters.page - 1)}>
                <ChevronLeft size={14} />Previous
              </button>
              {data && <span className="mono logs-muted">Page {data.total_pages ? data.page : 0} of {number(data.total_pages)}</span>}
              <button type="button" className="button" disabled={!canNext} onClick={() => changePage(filters.page + 1)}>
                Next<ChevronRight size={14} />
              </button>
            </div>
          </footer>
          {data && data.total_pages > 10000 && <p className="logs-note">The backend limits pagination to 10,000 pages. Narrow the filters to inspect older requests.</p>}
          <p className="logs-note">Provider filters use the recorded final provider. Latency is gateway latency; costs are estimates. A dash indicates unavailable data.</p>
        </div>
        {selected ? <RequestDetails request={selected} key={selected.id} /> : <NoRequestSelected />}
      </div>
    </div>
  )
}
