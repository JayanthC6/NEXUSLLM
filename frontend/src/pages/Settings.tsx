import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, LockKeyhole, RefreshCw } from 'lucide-react'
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

export default function Settings() {
  const config = useQuery({
    queryKey: ['runtime-settings'],
    queryFn: ({ signal }) => fetchRuntimeSettings(signal),
    staleTime: 30000,
  })
  return (
    <div className="settings-page">
      <header className="page-header">
        <div><h1>Settings</h1><p>Gateway runtime configuration and console appearance.</p></div>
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
            <h2 className="settings-card-heading">Appearance</h2>
            <span>Editable</span>
          </div>
          <div className="settings-theme-row">
            <div><h3>Theme</h3><p>Choose Light, Dark, or follow your system theme.</p></div>
            <ThemeSwitcher />
          </div>
        </section>
      </div>
    </div>
  )
}
