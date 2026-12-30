import type { ReactNode } from 'react'
import { useCurrency } from '../context/currency-context'
import { CURRENCIES, isDisplayCurrency } from '../utils/currency'
import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, ChevronDown, LockKeyhole, RefreshCw } from 'lucide-react'
import { fetchRuntimeSettings } from '../api/settings'
import { API_BASE_URL, API_DOCS_URL } from '../api/client'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { ErrorState, LoadingState } from '../components/common/PanelState'
import { number, providerName } from '../utils/formatters'
import type { RuntimeSettings } from '../types/settings'
import './settings.css'

type SettingRow = { label: string; value: ReactNode }

const seconds = (value: number | undefined) => value == null ? '—' : number(value) + ' s'
const count = (value: number | undefined) => value == null ? '—' : number(value)

function EnabledBadge({ value }: { value?: boolean }) {
  if (value === undefined) return <>—</>
  return <span className={'status-badge mono ' + (value ? 'success' : 'warning')}>
    <i className="status-dot" aria-hidden="true" />{value ? 'Enabled' : 'Disabled'}
  </span>
}

function SettingsCard({ title, rows }: { title: string; rows: SettingRow[] }) {
  return (
    <section className="panel settings-card">
      <h2 className="settings-card-heading">{title}</h2>
      <dl className="settings-list">
        {rows.map(row => (
          <div key={row.label} className="settings-row">
            <dt>{row.label}</dt><dd className="mono">{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function RuntimeCards({ config }: { config: RuntimeSettings }) {
  const providerRows = Object.entries(config.providers).map(([name, model]) => ({
    label: providerName(name), value: model,
  }))
  return <>
    <SettingsCard title="General" rows={[
      { label: 'Application', value: config.app_name },
      { label: 'Version', value: config.app_version },
    ]} />
    <SettingsCard title="Providers" rows={providerRows.length ? providerRows : [
      { label: 'Configured models', value: 'None reported' },
    ]} />
    <SettingsCard title="Caching" rows={[
      { label: 'Status', value: <EnabledBadge value={config.cache.enabled} /> },
      { label: 'TTL', value: seconds(config.cache.ttl_seconds) },
    ]} />
    <SettingsCard title="Rate limiting" rows={[
      { label: 'Status', value: <EnabledBadge value={config.rate_limiting.enabled} /> },
      { label: 'Request limit', value: count(config.rate_limiting.max_requests) },
      { label: 'Window', value: seconds(config.rate_limiting.window_seconds) },
    ]} />
    <SettingsCard title="Retry policy" rows={[
      { label: 'Maximum retries', value: count(config.retry.max_retries) },
      { label: 'Base retry delay', value: seconds(config.retry.base_delay_seconds) },
    ]} />
    <SettingsCard title="Circuit breaker" rows={[
      { label: 'Failure threshold', value: count(config.circuit_breaker.failure_threshold) },
      { label: 'Recovery cooldown', value: seconds(config.circuit_breaker.recovery_timeout_seconds) },
    ]} />
    <SettingsCard title="Timeouts" rows={[
      { label: 'HTTP request timeout', value: seconds(config.timeouts.request_timeout_seconds) },
      { label: 'Provider attempt timeout', value: seconds(config.timeouts.provider_attempt_timeout_seconds) },
      { label: 'Gateway deadline', value: seconds(config.timeouts.gateway_timeout_seconds) },
    ]} />
  </>
}

function ApiCard() {
  return <SettingsCard title="API" rows={[
    { label: 'Base URL', value: API_BASE_URL },
    { label: 'Documentation', value: <a className="settings-doc-link" href={API_DOCS_URL} target="_blank" rel="noopener noreferrer">
      API Documentation <ArrowUpRight size={14} aria-hidden="true" />
    </a> },
  ]} />
}

function CurrencySettings() {
  const fx = useCurrency()

  return <>
    <div className="settings-theme-row currency-setting-row">
      <div>
        <h3><label htmlFor="display-currency">Display currency</label></h3>
        <p>Convert estimated API costs throughout the console.</p>
      </div>
      <div className="currency-setting-controls">
        <div className="range-control">
          <select id="display-currency" value={fx.preferred} onChange={event => {
            const value = event.target.value
            if (isDisplayCurrency(value)) fx.setPreferred(value)
          }}>
            {Object.entries(CURRENCIES).map(([code, name]) =>
              <option key={code} value={code}>{code} — {name}</option>
            )}
          </select>
        </div>
        {fx.preferred !== 'USD' && (
          <button type="button" className="button" disabled={fx.refreshing} onClick={fx.refresh}>
            <RefreshCw size={14} className={fx.refreshing ? 'animate-spin' : ''} />
            {fx.refreshing ? 'Updating…' : 'Refresh rate'}
          </button>
        )}
      </div>
    </div>
    <div className="currency-rate-info" role="status">
      <p>{fx.status === 'usd' ? 'Showing original USD estimates. No exchange rate required.'
        : fx.status === 'loading' ? `Loading ${fx.preferred} reference rate. Showing USD until available.`
        : fx.status === 'unavailable' ? `Could not retrieve the ${fx.preferred} reference rate. Showing USD; retry above.`
        : `1 USD = ${fx.rate.toLocaleString('en-US', { maximumSignificantDigits: 10 })} ${fx.currency} · Rate date: ${fx.date}`}
      </p>
      {fx.preferred !== 'USD' && <p>
        Source: <a href="https://frankfurter.dev/" target="_blank" rel="noopener noreferrer">Frankfurter (ECB reference rates)</a>.
        Rates are cached for one day in the current app session. All historical costs use the selected reference rate, not historical FX rates.
      </p>}
      <p>Storage currency: USD. Converted costs are display estimates, not actual bills.</p>
    </div>
  </>
}

export default function Settings() {
  const config = useQuery({
    queryKey: ['runtime-settings'],
    queryFn: ({ signal }) => fetchRuntimeSettings(signal),
    staleTime: 30000,
  })
  return (
    <div className="settings-page">
      <header className="page-header">
        <div><h1>Settings</h1><p>Gateway runtime configuration and console preferences.</p></div>
        <div className="header-actions">
          <button type="button" className="button" onClick={() => { void config.refetch() }} disabled={config.isFetching}>
            <RefreshCw size={14} className={config.isFetching ? 'animate-spin' : ''} />Refresh
          </button>
          <div className="desktop-theme"><ThemeSwitcher /></div>
        </div>
      </header>
      <div className="settings-readonly">
        <LockKeyhole size={16} aria-hidden="true" />
        <span>Backend configuration is read-only. Credentials and connection secrets are not exposed.</span>
      </div>
      <div className="settings-grid">
        {config.isError ? <div className="panel settings-wide"><ErrorState error={config.error} retry={() => { void config.refetch() }} /></div>
          : config.isPending ? <div className="panel settings-wide"><LoadingState label="Loading runtime configuration…" /></div>
          : <RuntimeCards config={config.data} />}
        <ApiCard />
        <section className="panel settings-appearance settings-wide">
          <div className="settings-appearance-heading">
            <h2 className="settings-card-heading">Display preferences</h2>
            <span>Editable</span>
          </div>
          <div className="settings-theme-row">
            <div><h3>Theme</h3><p>Choose Light, Dark, or follow your system theme.</p></div>
            <ThemeSwitcher />
          </div>
          <CurrencySettings />
        </section>
      </div>
    </div>
  )
}
