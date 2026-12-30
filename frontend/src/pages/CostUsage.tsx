import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronDown, RefreshCw, Info } from 'lucide-react'
import { fetchCostSummary } from '../api/costs'
import { fetchProviderAnalytics } from '../api/providerAnalytics'
import { fetchTimeseries } from '../api/timeseries'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { ErrorState, LoadingState, EmptyState } from '../components/common/PanelState'
import { UsageCharts } from '../components/costs/UsageCharts'
import type { CostSummaryResponse } from '../types/costs'
import type { ProviderAnalyticsRow } from '../types/providerAnalytics'
import { number, percent, providerName } from '../utils/formatters'
import { recordedCost } from '../utils/recordedCost'
import './cost-usage.css'

function CostSummary({ summary }: { summary: CostSummaryResponse }) {
  const coverage = summary.total_requests > 0 ? summary.cost_recorded_requests / summary.total_requests * 100 : null
  const covered = coverage === null ? 0 : Math.min(100, Math.max(0, coverage))
  return (
    <>
      <div className="panel usage-summary">
        <div className="usage-summary-cell">
          <span>Recorded estimated cost</span>
          <strong className="mono" title={summary.total_estimated_cost ?? undefined}>
            {summary.cost_recorded_requests > 0 ? recordedCost(summary.total_estimated_cost, summary.currency) : '—'}
          </strong>
          <small>{summary.currency} · Estimate only</small>
        </div>
        <div className="usage-summary-cell">
          <span>Recorded tokens</span>
          <strong className="mono">{number(summary.total_tokens)}</strong>
          <small>Input {number(summary.input_tokens)} · Output {number(summary.output_tokens)}</small>
        </div>
        <div className="usage-summary-cell">
          <span>Cost records</span>
          <strong className="mono">{number(summary.cost_recorded_requests)} of {number(summary.total_requests)}</strong>
          <small>Requests with estimates</small>
        </div>
        <div className="usage-summary-cell">
          <span>Cached requests</span>
          <strong className="mono">{number(summary.cache_hits)}</strong>
          <small>Recorded cache hits</small>
        </div>
      </div>
      <section className="panel usage-coverage" aria-labelledby="coverage-heading">
        <div className="usage-coverage-labels">
          <div>
            <h2 id="coverage-heading">Cost data coverage</h2>
            <span className="mono usage-coverage-rate">{coverage === null ? '—' : percent(coverage)}</span>
          </div>
          <span>{number(summary.cost_unknown_requests)} requests have unknown cost</span>
        </div>
        {coverage === null ?
          <div className="usage-coverage-track" aria-label="No requests recorded in this period" />
          : <div className="usage-coverage-track" role="progressbar" aria-label="Cost data coverage"
              aria-valuemin={0} aria-valuemax={100} aria-valuenow={covered}>
            <div className="usage-coverage-fill" style={{ width: covered + '%' }} />
          </div>}
      </section>
    </>
  )
}

function ProviderCosts({ rows, currency }: { rows: ProviderAnalyticsRow[]; currency?: string }) {
  return (
    <section className="panel usage-provider-panel" aria-label="Provider cost breakdown">
      <div className="table-scroll">
        <table className="usage-table usage-provider-table">
          <thead><tr><th scope="col">Provider</th><th scope="col">Requests</th>
            <th scope="col">Recorded tokens</th><th scope="col">Cost records</th>
            <th scope="col">Cache hits</th><th scope="col">Estimated cost</th></tr></thead>
          <tbody>{rows.map(row => (
            <tr key={row.provider}>
              <td>{providerName(row.provider)}</td>
              <td className="mono">{number(row.total_requests)}</td>
              <td className="mono">{number(row.total_tokens)}</td>
              <td className="mono">{number(row.cost_recorded_requests)} / {number(row.total_requests)}</td>
              <td className="mono">{number(row.cache_hits)}</td>
              <td className="mono" title={row.total_estimated_cost ?? 'Unknown cost'}>
                {row.cost_recorded_requests > 0 ? recordedCost(row.total_estimated_cost, currency) : '—'}
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p className="usage-provider-note">Grouped by recorded final provider, including unattributed requests. Per-provider input/output token counts are not exposed; total recorded tokens are shown instead.</p>
    </section>
  )
}

export default function CostUsage() {
  const [days, setDays] = useState(7)
  const summary = useQuery({
    queryKey: ['cost-summary', days],
    queryFn: ({ signal }) => fetchCostSummary(days, signal),
    refetchInterval: 30000,
  })
  const providers = useQuery({
    queryKey: ['provider-analytics', days],
    queryFn: ({ signal }) => fetchProviderAnalytics(days, signal),
    refetchInterval: 30000,
  })
  const timeseries = useQuery({
    queryKey: ['timeseries', days, 'day'],
    queryFn: ({ signal }) => fetchTimeseries(days, 'day', signal),
    refetchInterval: 30000,
  })
  const queries = [summary, providers, timeseries]
  const refreshing = queries.some(query => query.isFetching)
  const refresh = () => { void Promise.all(queries.map(query => query.refetch())) }
  const currency = summary.isError ? undefined : summary.data?.currency
  const pricingNote = summary.isError ? undefined : summary.data?.pricing_note

  return (
    <div className="usage-page">
      <header className="page-header">
        <div><h1>Cost &amp; Usage</h1><p>Token accounting, cost coverage, and provider breakdown.</p></div>
        <div className="header-actions">
          <div className="range-control">
            <CalendarDays size={15} aria-hidden="true" />
            <select aria-label="Cost and usage date range" value={days} onChange={event => setDays(Number(event.target.value))}>
              <option value={1}>Last 24 hours</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select><ChevronDown size={13} aria-hidden="true" />
          </div>
          <button className="button" type="button" onClick={refresh} disabled={refreshing}>
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} />Refresh
          </button>
          <div className="desktop-theme"><ThemeSwitcher /></div>
        </div>
      </header>

      {summary.isError ? <div className="panel"><ErrorState error={summary.error} retry={() => { void summary.refetch() }} /></div>
        : summary.isPending ? <div className="panel"><LoadingState label="Loading cost and token totals…" /></div>
        : <CostSummary summary={summary.data} />}

      {providers.isError ? <div className="panel"><ErrorState error={providers.error} retry={() => { void providers.refetch() }} /></div>
        : providers.isPending ? <div className="panel"><LoadingState label="Loading provider cost breakdown…" /></div>
        : providers.data.length === 0 ? <div className="panel"><EmptyState label="No provider cost or usage records for this range." /></div>
        : <ProviderCosts rows={providers.data} currency={currency} />}

      {timeseries.isError ? <div className="panel"><ErrorState error={timeseries.error} retry={() => { void timeseries.refetch() }} /></div>
        : timeseries.isPending ? <div className="panel"><LoadingState label="Loading historical cost and usage…" /></div>
        : timeseries.data.length === 0 ? <div className="panel"><EmptyState label="No daily usage records for this range." /></div>
        : <UsageCharts rows={timeseries.data} currency={currency} />}

      <div className="usage-pricing-note">
        <Info size={16} aria-hidden="true" />
        <p>{pricingNote ?? 'Recorded estimates only. Not provider billing.'}{!currency && ' Currency is unavailable until the cost summary loads.'}</p>
      </div>
    </div>
  )
}
