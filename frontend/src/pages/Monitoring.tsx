import { useState } from 'react'
import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronDown, RefreshCw } from 'lucide-react'
import { gatewayApi } from '../api/gateway'
import { fetchTimeseries } from '../api/timeseries'
import { fetchRuntimeSettings } from '../api/settings'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { ErrorState, EmptyState, LoadingState } from '../components/common/PanelState'
import { TimeseriesCharts } from '../components/monitoring/TimeseriesCharts'
import type { TimeseriesInterval } from '../types/timeseries'
import type { CircuitInfo } from '../types/gateway'
import { number, percent, providerName } from '../utils/formatters'
import './monitoring.css'

const count = (value: number | undefined | null) => value == null ? '—' : number(value)
const retry = (query: { refetch: () => Promise<unknown> }) => () => { void query.refetch() }

function StatusBadge({ tone, children }: { tone: 'success' | 'warning' | 'error'; children: ReactNode }) {
  return <span className={'status-badge mono ' + tone}><i className="status-dot" aria-hidden="true" />{children}</span>
}

function CircuitStatus({ circuit }: { circuit?: CircuitInfo }) {
  if (!circuit) return <span className="monitoring-muted">Unknown</span>
  if (circuit.state === 'closed') return <StatusBadge tone="success">Closed</StatusBadge>
  if (circuit.state === 'half_open') return <StatusBadge tone="warning">Half-open</StatusBadge>
  if (circuit.state === 'open') return <StatusBadge tone="error">Open</StatusBadge>
  return <span className="monitoring-muted">Unknown</span>
}

function probeStatus(circuit?: CircuitInfo) {
  if (!circuit) return '—'
  if (circuit.probe_in_progress) return 'In progress'
  if (circuit.state === 'closed') return 'Not needed'
  return circuit.recovery_ready ? 'Ready' : 'Not ready'
}

function CounterCard({ title, description, rows, id }: {
  title: string
  description: string
  rows: { label: string; value: ReactNode }[]
  id: string
}) {
  return (
    <section className="panel monitoring-counter-card" aria-labelledby={id}>
      <div className="monitoring-table-heading">
        <h3 id={id}>{title}</h3>
        <span className="mono">{description}</span>
      </div>
      <dl>{rows.map(row => (
        <div className="monitoring-counter-row" key={row.label}>
          <dt>{row.label}</dt><dd className="mono">{row.value}</dd>
        </div>
      ))}</dl>
    </section>
  )
}

export default function Monitoring() {
  const [days, setDays] = useState(7)
  const [interval, setIntervalChoice] = useState<TimeseriesInterval>('day')
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => gatewayApi.health(signal), refetchInterval: 10000 })
  const registry = useQuery({ queryKey: ['providers'], queryFn: ({ signal }) => gatewayApi.providers(signal), refetchInterval: 30000 })
  const circuits = useQuery({ queryKey: ['circuits'], queryFn: ({ signal }) => gatewayApi.circuits(signal), refetchInterval: 10000 })
  const metrics = useQuery({ queryKey: ['live-metrics'], queryFn: ({ signal }) => gatewayApi.metrics(signal), refetchInterval: 10000 })
  const overview = useQuery({ queryKey: ['overview', days], queryFn: ({ signal }) => gatewayApi.overview(days, signal), refetchInterval: 30000 })
  const recent = useQuery({ queryKey: ['recent-requests', days], queryFn: ({ signal }) => gatewayApi.requests(days, signal), refetchInterval: 30000 })
  const timeseries = useQuery({ queryKey: ['timeseries', days, interval], queryFn: ({ signal }) => fetchTimeseries(days, interval, signal), refetchInterval: 30000 })
  const config = useQuery({ queryKey: ['runtime-settings'], queryFn: ({ signal }) => fetchRuntimeSettings(signal), staleTime: 30000 })
  const publicConfig = config.isError ? undefined : config.data
  const threshold = publicConfig?.circuit_breaker.failure_threshold
  const queries = [health, registry, circuits, metrics, overview, recent, timeseries, config]
  const refreshing = queries.some(query => query.isFetching)
  const refresh = () => { void Promise.all(queries.map(query => query.refetch())) }

  const registered = [...new Set(registry.data?.providers ?? [])]
  const cache = metrics.data?.cache
  const limits = metrics.data?.rate_limiting
  const history = overview.data
  const rangeLabel = days === 1 ? 'last 24 hours' : 'last ' + days + ' days'
  const lastModel = (name: string) => recent.isError ? undefined : recent.data?.requests.find(row => row.provider === name && row.model)?.model

  return (
    <div className="monitoring-page">
      <header className="page-header">
        <div><h1>Live Monitoring</h1><p>Gateway health, circuit breakers, cache counters, and historical trends.</p></div>
        <div className="header-actions">
          <span className="monitoring-auto mono"><i className="status-dot ok" aria-hidden="true" />Live refresh: 10 s</span>
          <button type="button" className="button" onClick={refresh} disabled={refreshing}>
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} />Refresh
          </button>
          <div className="desktop-theme"><ThemeSwitcher /></div>
        </div>
      </header>

      <section className="monitoring-section" aria-labelledby="live-title">
        <h2 id="live-title">Live (since gateway start)</h2>
        <div className="panel monitoring-health">
          <span>Gateway status</span>
          {health.isPending ? <span className="monitoring-muted">Checking…</span>
            : health.isError ? <StatusBadge tone="error">Unreachable</StatusBadge>
            : health.data.status === 'healthy' ? <StatusBadge tone="success">Alive</StatusBadge>
            : <StatusBadge tone="warning">{health.data.status}</StatusBadge>}
        </div>
        {registry.isError ? <div className="panel"><ErrorState error={registry.error} retry={retry(registry)} /></div>
          : registry.isPending ? <div className="panel"><LoadingState label="Loading providers…" /></div>
          : registered.length === 0 ? <div className="panel"><EmptyState label="No upstream providers are registered." /></div>
          : (
            <>
              <section className="panel" aria-label="Circuit breakers">
                {circuits.isError ? <ErrorState error={circuits.error} retry={retry(circuits)} />
                  : circuits.isPending ? <LoadingState label="Loading circuit states…" />
                  : <div className="table-scroll"><table className="monitoring-table monitoring-circuits">
                    <thead><tr><th scope="col">Circuit breakers</th><th scope="col">State</th><th scope="col">Consecutive failures</th><th scope="col">Recovery probe</th></tr></thead>
                    <tbody>{registered.map(name => {
                      const circuit = circuits.data?.circuits[name]
                      const configuredModel = publicConfig?.providers[name]
                      const model = configuredModel ?? lastModel(name)
                      return <tr key={name}>
                        <td><strong>{providerName(name)}</strong>{model && <span className="monitoring-model mono" title={configuredModel ? 'Configured model' : 'Last observed model in recent requests'}>{model}</span>}</td>
                        <td><CircuitStatus circuit={circuit} /></td>
                        <td className="mono">{circuit ? count(circuit.consecutive_failures) + (threshold == null ? '' : ' of ' + count(threshold)) : '—'}</td>
                        <td>{probeStatus(circuit)}</td>
                      </tr>
                    })}</tbody>
                  </table></div>}
              </section>
              <section className="panel" aria-label="Live provider telemetry">
                {metrics.isError ? <ErrorState error={metrics.error} retry={retry(metrics)} />
                  : metrics.isPending ? <LoadingState label="Loading provider metrics…" />
                  : <div className="table-scroll"><table className="monitoring-table monitoring-attempts">
                    <thead><tr><th scope="col">Provider</th><th scope="col">Successful requests</th><th scope="col">Failed requests</th></tr></thead>
                    <tbody>{registered.map(name => {
                      const provider = metrics.data?.providers[name]
                      return <tr key={name}>
                        <td>{providerName(name)}</td>
                        <td className="mono">{count(provider?.successful_requests)}</td>
                        <td className="mono">{count(provider?.failed_requests)}</td>
                      </tr>
                    })}</tbody>
                  </table></div>}
              </section>
            </>
          )}

        {!metrics.isError && !metrics.isPending && cache && limits && (
          <div className="monitoring-counters">
            <CounterCard id="cache-title" title="Redis cache"
              description={cache.cache_enabled ? 'TTL ' + number(cache.ttl_seconds) + ' s' : 'Disabled'}
              rows={[
                { label: 'Hits', value: count(cache.cache_hits) },
                { label: 'Misses', value: count(cache.cache_misses) },
                { label: 'Bypasses', value: count(cache.cache_bypasses) },
                { label: 'Total cache lookups', value: count(cache.total_cache_lookups) },
                { label: 'Cache hit rate', value: cache.total_cache_lookups > 0 ? percent(cache.cache_hit_rate) : '—' },
              ]} />
            <CounterCard id="rate-title" title="Rate limiting"
              description={limits.enabled ? 'Limit ' + number(limits.max_requests) + ' requests per ' + number(limits.window_seconds) + ' s' : 'Disabled'}
              rows={[
                { label: 'Allowed', value: count(limits.allowed_requests) },
                { label: 'Blocked', value: count(limits.blocked_requests) },
                { label: 'Redis errors', value: count(limits.redis_errors) },
              ]} />
          </div>
        )}
        {!metrics.isError && !metrics.isPending && registered.length > 0 && registered.every(name => !metrics.data?.providers[name]) &&
          <p className="monitoring-note">No provider telemetry reported in this gateway session yet.</p>}
        {config.isError && <p className="monitoring-note" role="alert">Runtime settings unavailable. <button type="button" className="text-link" onClick={retry(config)}>Retry</button></p>}
        <p className="monitoring-note">Live counters reset when the gateway restarts. Configured models and failure thresholds are from Settings; when configuration is unavailable, model labels may use recent logs.</p>
      </section>

      <section className="monitoring-section monitoring-history" aria-labelledby="history-title">
        <div className="monitoring-history-heading">
          <h2 id="history-title">Historical ({rangeLabel})</h2>
          <div className="header-actions">
            <div className="range-control">
              <CalendarDays size={15} aria-hidden="true" />
              <select aria-label="Historical date range" value={days} onChange={event => setDays(Number(event.target.value))}>
                <option value={1}>Last 24 hours</option>
                <option value={7}>Last 7 days</option>
                <option value={30}>Last 30 days</option>
                <option value={90}>Last 90 days</option>
              </select><ChevronDown size={13} aria-hidden="true" />
            </div>
            <div className="range-control">
              <select aria-label="Time-series interval" value={interval} onChange={event => setIntervalChoice(event.target.value === 'hour' ? 'hour' : 'day')}>
                <option value="day">Daily</option><option value="hour">Hourly</option>
              </select><ChevronDown size={13} aria-hidden="true" />
            </div>
          </div>
        </div>
        {overview.isError ? <div className="panel"><ErrorState error={overview.error} retry={retry(overview)} /></div>
          : overview.isPending || !history ? <div className="panel"><LoadingState label="Loading historical totals…" /></div>
          : <div className="panel monitoring-history-totals">
            {[
              { label: 'Cache hits', value: history.cache_hits },
              { label: 'Rate limited', value: history.rate_limited_requests },
              { label: 'Fallback requests', value: history.fallback_requests },
              { label: 'Retries', value: history.total_retries },
            ].map(item => <div className="monitoring-total" key={item.label}><span>{item.label}</span><strong className="mono">{count(item.value)}</strong></div>)}
          </div>}

        {timeseries.isError ? <div className="panel"><ErrorState error={timeseries.error} retry={retry(timeseries)} /></div>
          : timeseries.isPending ? <div className="panel"><LoadingState label="Loading time-series data…" /></div>
          : timeseries.data.length === 0 ? <div className="panel"><EmptyState label="No requests recorded for this date range." /></div>
          : <TimeseriesCharts rows={timeseries.data} interval={interval} />}
        <p className="monitoring-note">Historical data refreshes every 30 seconds. Historical latency and final request counts are not live provider-attempt metrics.</p>
      </section>
    </div>
  )
}
