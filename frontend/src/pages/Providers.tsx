import { useState } from 'react'
import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronDown, RefreshCw, AlertCircle } from 'lucide-react'
import { gatewayApi } from '../api/gateway'
import { fetchProviderAnalytics } from '../api/providerAnalytics'
import { fetchRuntimeSettings } from '../api/settings'
import { describeError } from '../api/client'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { ErrorState, EmptyState, LoadingState } from '../components/common/PanelState'
import type { CircuitInfo, LiveProviderMetrics, RequestRecord } from '../types/gateway'
import type { ProviderAnalyticsRow } from '../types/providerAnalytics'
import { useCurrency } from '../context/currency-context'
import { latency, number, percent, providerName } from '../utils/formatters'
import './providers.css'

type ProviderColumn = {
  name: string
  circuit?: CircuitInfo
  live?: LiveProviderMetrics
  historical?: ProviderAnalyticsRow
  observedModel?: string | null
  configuredModel?: string
  threshold?: number
  recoverySeconds?: number
}

type ComparisonRow = { label: string; render: (column: ProviderColumn) => ReactNode }

const count = (value: number | null | undefined) => value == null ? '—' : number(value)
const rate = (value: number | null | undefined) => value == null ? '—' : percent(value)
const yesNo = (value: boolean | undefined) => value === undefined ? '—' : value ? 'Yes' : 'No'

function CircuitBadge({ circuit }: { circuit?: CircuitInfo }) {
  if (!circuit) return <span className="provider-muted">Unknown</span>
  const state = circuit.state === 'closed' ? { tone: 'success', name: 'Closed' }
    : circuit.state === 'half_open' ? { tone: 'warning', name: 'Half-open' }
    : circuit.state === 'open' ? { tone: 'error', name: 'Open' }
    : undefined
  if (!state) return <span className="provider-muted">Unknown</span>
  return <span className={'status-badge mono ' + state.tone}><i className="status-dot" aria-hidden="true" />{state.name}</span>
}

function ComparisonRows({ columns, rows }: { columns: ProviderColumn[]; rows: ComparisonRow[] }) {
  return (
    <>
      {rows.map(row => (
        <tr key={row.label}>
          <th scope="row">{row.label}</th>
          {columns.map(column => (
            <td key={column.name} className="mono">{row.render(column)}</td>
          ))}
        </tr>
      ))}
    </>
  )
}

function GroupHeading({ title, count, loading, unavailable }: {
  title: string; count: number; loading: boolean; unavailable: boolean
}) {
  return (
    <tr className="providers-group-header">
      <th colSpan={count + 1} scope="rowgroup">
        <div className="providers-group-heading">
          {title}
          {loading && <span role="status">Loading…</span>}
          {unavailable && <span>Unavailable</span>}
        </div>
      </th>
    </tr>
  )
}

export default function Providers() {
  const { currency, formatCost } = useCurrency()
  const [days, setDays] = useState(7)
  const registry = useQuery({
    queryKey: ['providers'],
    queryFn: ({ signal }) => gatewayApi.providers(signal),
    refetchInterval: 30000,
  })
  const circuits = useQuery({
    queryKey: ['circuits'],
    queryFn: ({ signal }) => gatewayApi.circuits(signal),
    refetchInterval: 10000,
  })
  const metrics = useQuery({
    queryKey: ['live-metrics'],
    queryFn: ({ signal }) => gatewayApi.metrics(signal),
    refetchInterval: 10000,
  })
  const analytics = useQuery({
    queryKey: ['provider-analytics', days],
    queryFn: ({ signal }) => fetchProviderAnalytics(days, signal),
    refetchInterval: 30000,
  })
  const recent = useQuery({
    queryKey: ['recent-requests', days],
    queryFn: ({ signal }) => gatewayApi.requests(days, signal),
    refetchInterval: 30000,
  })

  const config = useQuery({
    queryKey: ['runtime-settings'],
    queryFn: ({ signal }) => fetchRuntimeSettings(signal),
    staleTime: 30000,
  })
  const publicConfig = config.isError ? undefined : config.data
  const queries = [registry, circuits, metrics, analytics, recent, config]
  const refreshing = queries.some(query => query.isFetching)
  const refresh = () => { void Promise.all(queries.map(query => query.refetch())) }

  const registered = registry.isError ? [] : [...new Set(registry.data?.providers ?? [])]
  const historicalRows = analytics.isError ? [] : analytics.data ?? []
  const historicalMap = new Map(historicalRows.map(row => [row.provider, row]))
  const recentRows: RequestRecord[] = recent.isError ? [] : recent.data?.requests ?? []
  const columns: ProviderColumn[] = registered.map(name => ({
    name,
    circuit: circuits.isError ? undefined : circuits.data?.circuits[name],
    live: metrics.isError ? undefined : metrics.data?.providers[name],
    historical: historicalMap.get(name),
    observedModel: recentRows.find(row => row.provider === name && row.model)?.model,
    configuredModel: publicConfig?.providers[name],
    threshold: publicConfig?.circuit_breaker.failure_threshold,
    recoverySeconds: publicConfig?.circuit_breaker.recovery_timeout_seconds,
  }))
  const outsideRegistry = historicalRows.filter(row => !registered.includes(row.provider))
  const errors = [
    { title: 'Circuit states', query: circuits },
    { title: 'Live telemetry', query: metrics },
    { title: 'Historical provider analytics', query: analytics },
    { title: 'Recent models', query: recent },
    { title: 'Runtime settings', query: config },
  ].filter(item => item.query.isError)

  const circuitRows: ComparisonRow[] = [
    { label: 'Configured model', render: column => column.configuredModel ?? '—' },
    { label: 'Last observed model', render: column => column.observedModel ?? '—' },
    { label: 'Circuit state', render: column => <CircuitBadge circuit={column.circuit} /> },
    { label: 'Consecutive failures', render: column => column.circuit
      ? count(column.circuit.consecutive_failures) + (column.threshold == null ? '' : ' of ' + count(column.threshold))
      : '—' },
    { label: 'Recovery cooldown', render: column => column.recoverySeconds == null ? '—' : number(column.recoverySeconds) + ' s' },
    { label: 'Recovery ready', render: column => yesNo(column.circuit?.recovery_ready) },
    { label: 'Probe in progress', render: column => yesNo(column.circuit?.probe_in_progress) },
  ]

  const liveRows: ComparisonRow[] = [
    { label: 'Success rate', render: column => column.live?.total_requests ? rate(column.live.success_rate) : '—' },
    { label: 'Average provider latency', render: column => column.live?.total_requests ? latency(column.live.average_latency_ms) : '—' },
    { label: 'Total provider requests', render: column => count(column.live?.total_requests) },
    { label: 'Successful', render: column => count(column.live?.successful_requests) },
    { label: 'Failed', render: column => count(column.live?.failed_requests) },
  ]

  const historicalRowsConfig: ComparisonRow[] = [
    { label: 'Total requests', render: column => count(column.historical?.total_requests) },
    { label: 'Successful', render: column => count(column.historical?.successful_requests) },
    { label: 'Failed', render: column => count(column.historical?.failed_requests) },
    { label: 'Success rate', render: column => rate(column.historical?.success_rate) },
    { label: 'Average recorded latency', render: column => latency(column.historical?.average_latency_ms) },
    { label: 'Cache hits', render: column => count(column.historical?.cache_hits) },
    { label: 'Fallback responses', render: column => count(column.historical?.fallback_requests) },
    { label: 'Recorded tokens', render: column => count(column.historical?.total_tokens) },
    { label: `Recorded estimated cost (${currency})`, render: column => column.historical?.cost_recorded_requests ? formatCost(column.historical.total_estimated_cost) : '—' },
    { label: 'Requests with recorded cost', render: column => count(column.historical?.cost_recorded_requests) },
  ]

  return (
    <div className="providers-page">
      <header className="page-header">
        <div>
          <h1>Providers</h1>
          <p>Active upstream providers, circuit states, and recorded telemetry.</p>
        </div>
        <div className="header-actions">
          <div className="range-control">
            <CalendarDays size={15} aria-hidden="true" />
            <select value={days} aria-label="Historical date range" onChange={event => setDays(Number(event.target.value))}>
              <option value={1}>Last 24 hours</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
            </select>
            <ChevronDown size={13} aria-hidden="true" />
          </div>
          <button className="button" onClick={refresh} disabled={refreshing}>
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} />Refresh
          </button>
          <div className="desktop-theme"><ThemeSwitcher /></div>
        </div>
      </header>

      {registry.isError ? (
        <div className="panel"><ErrorState error={registry.error} retry={() => { void registry.refetch() }} /></div>
      ) : registry.isPending ? (
        <div className="panel"><LoadingState label="Loading registered providers…" /></div>
      ) : columns.length === 0 ? (
        <div className="panel"><EmptyState label="No upstream providers are registered." /></div>
      ) : (
        <>
          {errors.length > 0 && (
            <div className="providers-errors">
              {errors.map(({ title, query }) => (
                <div className="providers-inline-error" key={title} role="alert">
                  <AlertCircle size={16} aria-hidden="true" />
                  <span>{title}: {describeError(query.error)}</span>
                  <button type="button" className="text-link" onClick={() => { void query.refetch() }}>Retry</button>
                </div>
              ))}
            </div>
          )}

          <section className="panel providers-table-panel" aria-label="Provider comparison">
            <div className="providers-table-scroll">
              <table className="providers-table" style={{ minWidth: Math.max(600, 215 + columns.length * 190) }}>
                <thead>
                  <tr>
                    <th scope="col">Attribute</th>
                    {columns.map(column => <th scope="col" key={column.name}>{providerName(column.name)}</th>)}
                  </tr>
                </thead>
                <tbody>
                  <GroupHeading title="Routing & circuit breaker" count={columns.length}
                    loading={circuits.isPending || recent.isPending || config.isPending} unavailable={circuits.isError || recent.isError || config.isError} />
                  <ComparisonRows columns={columns} rows={circuitRows} />
                </tbody>
                <tbody>
                  <GroupHeading title="Live telemetry · current gateway session" count={columns.length}
                    loading={metrics.isPending} unavailable={metrics.isError} />
                  <ComparisonRows columns={columns} rows={liveRows} />
                </tbody>
                <tbody>
                  <GroupHeading title={'Historical requests · ' + (days === 1 ? 'last 24 hours' : 'last ' + days + ' days')}
                    count={columns.length} loading={analytics.isPending} unavailable={analytics.isError} />
                  <ComparisonRows columns={columns} rows={historicalRowsConfig} />
                </tbody>
              </table>
            </div>
          </section>

          {!metrics.isPending && !metrics.isError && columns.every(column => !column.live) && (
            <p className="providers-note">No live provider telemetry has been reported in this gateway session yet.</p>
          )}
          {!analytics.isPending && !analytics.isError && historicalRows.length === 0 && (
            <p className="providers-note">No historical provider requests for the selected date range.</p>
          )}

          {outsideRegistry.length > 0 && (
            <section className="panel excluded-provider-panel" aria-labelledby="excluded-provider-title">
              <h2 id="excluded-provider-title">Historical requests outside the active provider registry</h2>
              {outsideRegistry.map(row => (
                <div className="excluded-provider-row" key={row.provider}>
                  <span>{providerName(row.provider)}</span>
                  <span className="mono">{number(row.total_requests)} requests · {number(row.successful_requests)} successful · {number(row.failed_requests)} failed</span>
                </div>
              ))}
              <p className="providers-note">Unattributed requests have no recorded final provider; they are not assigned to Gemini or Groq.</p>
            </section>
          )}

          <div className="provider-data-notes">
            <p>Live statistics describe the gateway's current provider telemetry; historical statistics are grouped by the recorded final provider and include cache responses. They are not equivalent to provider-attempt reliability.</p>
            <p>Configured models and circuit thresholds come from the Settings endpoint. Last observed models come from the latest six historical requests. A dash means unavailable or not recorded. Per-provider P95 is not exposed.</p>
          </div>
        </>
      )}
    </div>
  )
}
