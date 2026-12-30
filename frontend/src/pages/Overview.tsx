import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronDown, RefreshCw } from 'lucide-react'
import { gatewayApi } from '../api/gateway'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { ErrorState, EmptyState, LoadingState } from '../components/common/PanelState'
import { MetricsStrip } from '../components/overview/MetricsStrip'
import { RoutingOrbit } from '../components/overview/RoutingOrbit'
import { RecentRequests } from '../components/overview/RecentRequests'

export default function Overview() {
  const [days, setDays] = useState(7)
  const overview = useQuery({ queryKey: ['overview', days], queryFn: ({ signal }) => gatewayApi.overview(days, signal), refetchInterval: 30000 })
  const history = useQuery({ queryKey: ['recent-requests', days], queryFn: ({ signal }) => gatewayApi.requests(days, signal), refetchInterval: 30000 })
  const providers = useQuery({ queryKey: ['providers'], queryFn: ({ signal }) => gatewayApi.providers(signal), refetchInterval: 30000 })
  const circuits = useQuery({ queryKey: ['circuits'], queryFn: ({ signal }) => gatewayApi.circuits(signal), refetchInterval: 10000 })
  const metrics = useQuery({ queryKey: ['live-metrics'], queryFn: ({ signal }) => gatewayApi.metrics(signal), refetchInterval: 10000 })
  const queries = [overview, history, providers, circuits, metrics]
  const refreshing = queries.some(query => query.isFetching)
  const refresh = () => { void Promise.all(queries.map(query => query.refetch())) }

  return (
    <div className="overview-page">
      <header className="page-header">
        <div>
          <h1>Overview</h1>
          <p>Gateway telemetry, circuit states, and active model routing.</p>
        </div>
        <div className="header-actions">
          <div className="range-control">
            <CalendarDays size={15} aria-hidden="true" />
            <select aria-label="Historical date range" value={days} onChange={event => setDays(Number(event.target.value))}>
              <option value={1}>Last 24 hours</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
            </select>
            <ChevronDown size={13} aria-hidden="true" />
          </div>
          <button className="button" onClick={refresh} disabled={refreshing}><RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} />Refresh</button>
          <div className="desktop-theme"><ThemeSwitcher /></div>
        </div>
      </header>

      {overview.isError ? <div className="panel"><ErrorState error={overview.error} retry={() => { void overview.refetch() }} /></div>
        : overview.isPending ? <div className="panel metrics-loading"><LoadingState label="Loading historical metrics…" /></div>
        : <MetricsStrip data={overview.data} />}

      <section className="panel orbit-panel" aria-labelledby="routing-title">
        <div className="panel-heading">
          <h2 id="routing-title">Live routing</h2>
          <div className="orbit-legend mono" aria-label="Circuit state legend">
            <span><i className="legend-line closed" />Closed</span>
            <span><i className="legend-line half_open" />Half-open</span>
            <span><i className="legend-line open" />Open</span>
          </div>
        </div>
        {providers.isError || circuits.isError
          ? <ErrorState error={providers.error ?? circuits.error} retry={() => { void providers.refetch(); void circuits.refetch() }} />
          : providers.isPending || circuits.isPending
            ? <LoadingState label="Loading provider circuit states…" />
            : providers.data.providers.length === 0
              ? <EmptyState label="No providers are registered with the gateway." />
              : <RoutingOrbit providers={providers.data.providers} circuits={circuits.data}
                  history={history.isError ? undefined : history.data}
                  metrics={metrics.isError ? undefined : metrics.data} />}
        {metrics.isError && <div className="inline-warning">Live cache metrics unavailable. <button className="text-link" onClick={() => { void metrics.refetch() }}>Retry</button></div>}
      </section>

      <section className="recent-section" aria-labelledby="recent-title">
        <div className="section-heading">
          <h2 id="recent-title">Recent requests</h2>
          {history.data && !history.isError && <span className="mono count-label">Showing {history.data.requests.length} of {history.data.total}</span>}
        </div>
        <div className="panel requests-panel">
          {history.isError ? <ErrorState error={history.error} retry={() => { void history.refetch() }} />
            : history.isPending ? <LoadingState label="Loading request history…" />
            : <RecentRequests data={history.data} />}
        </div>
      </section>
    </div>
  )
}
