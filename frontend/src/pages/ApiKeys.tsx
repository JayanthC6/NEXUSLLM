import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { KeyRound, LockKeyhole, Plus, RefreshCw, Copy, ShieldCheck } from 'lucide-react'
import { describeError } from '../api/client'
import { tenantApi } from '../api/tenants'
import type { Tenant, TenantKey, Usage } from '../api/tenants'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'
import { useCurrency } from '../context/currency-context'
import './api-keys.css'

export default function ApiKeys() {
  const fx = useCurrency()
  const [secret, setSecret] = useState('')
  const [unlocked, setUnlocked] = useState(false)
  const [tenants, setTenants] = useState<Tenant[]>([])
  const [selected, setSelected] = useState<Tenant | null>(null)
  const [keys, setKeys] = useState<TenantKey[]>([])
  const [usage, setUsage] = useState<Usage | null>(null)
  const [name, setName] = useState('')
  const [rpm, setRpm] = useState(10)
  const [tenantRpm, setTenantRpm] = useState(10)
  const [keyName, setKeyName] = useState('')
  const [token, setToken] = useState('')
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [offset, setOffset] = useState(0)
  const [keyOffset, setKeyOffset] = useState(0)
  const controller = useRef<AbortController | null>(null)
  const running = useRef(false)

  useEffect(() => () => { controller.current?.abort() }, [])

  async function run(action: (client: ReturnType<typeof tenantApi>) => Promise<void>) {
    if (running.current) return
    running.current = true
    const current = new AbortController()
    controller.current = current
    setBusy(true)
    setError('')
    try {
      await action(tenantApi(secret, current.signal))
    } catch (err) {
      if (!current.signal.aborted) setError(describeError(err))
    } finally {
      if (!current.signal.aborted) {
        running.current = false
        setBusy(false)
      }
    }
  }

  function lock() {
    controller.current?.abort()
    running.current = false
    setBusy(false)
    setSecret('')
    setUnlocked(false)
    setTenants([])
    setSelected(null)
    setKeys([])
    setUsage(null)
    setToken('')
    setCopied(false)
    setError('')
    setName('')
    setKeyName('')
    setOffset(0)
    setKeyOffset(0)
  }

  function unlock(event: FormEvent) {
    event.preventDefault()
    void run(async client => {
      const rows = await client.tenants()
      setTenants(rows)
      setOffset(0)
      setUnlocked(true)
    })
  }

  async function loadTenant(client: ReturnType<typeof tenantApi>, tenant: Tenant, page = 0) {
    const [nextKeys, nextUsage] = await Promise.all([client.keys(tenant.id, page), client.usage(tenant.id)])
    setSelected(tenant)
    setTenantRpm(tenant.rpm)
    setKeys(nextKeys)
    setKeyOffset(page)
    setUsage(nextUsage)
  }

  function selectTenant(tenant: Tenant) {
    setToken('')
    setCopied(false)
    void run(client => loadTenant(client, tenant))
  }

  function create(event: FormEvent) {
    event.preventDefault()
    void run(async client => {
      const tenant = await client.createTenant(name.trim(), rpm)
      setName('')
      setTenants(await client.tenants())
      setOffset(0)
      setToken('')
      await loadTenant(client, tenant)
    })
  }

  function update(active: boolean) {
    if (!selected) return
    if (!active && !window.confirm('Disable this tenant and all its API keys?')) return
    void run(async client => {
      const tenant = await client.settings(selected.id, tenantRpm, active)
      setSelected(tenant)
      setTenants(rows => rows.map(row => row.id === tenant.id ? tenant : row))
      setToken('')
    })
  }

  function issue(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    void run(async client => {
      const issued = await client.issue(selected.id, keyName.trim())
      setToken(issued.token)
      setCopied(false)
      setKeyName('')
      setKeys(rows => [issued.key, ...rows].slice(0, 100))
      setKeyOffset(0)
      setKeys(await client.keys(selected.id))
    })
  }

  function revoke(key: TenantKey) {
    if (!selected || !window.confirm('Revoke this key permanently?')) return
    void run(async client => {
      const updated = await client.revoke(selected.id, key.id)
      setKeys(rows => rows.map(row => row.id === updated.id ? updated : row))
      setToken('')
    })
  }

  function pageTenants(next: number) {
    void run(async client => { setTenants(await client.tenants(next)); setOffset(next) })
  }
  const metrics = usage ? [
    ['Requests', usage.requests.toLocaleString()], ['Successful', usage.successful.toLocaleString()],
    ['Rate limited', usage.rate_limited.toLocaleString()], ['Other failures', usage.failed.toLocaleString()],
    ['Cache hits', usage.cache_hits.toLocaleString()], ['Fallbacks', usage.fallbacks.toLocaleString()],
    ['Reported tokens', usage.reported_tokens.toLocaleString()], ['Known cost (' + fx.currency + ')', fx.formatCost(usage.estimated_cost_usd)],
  ] : []

  return (
    <div className="tenant-page">
      <header className="page-header">
        <div><h1>API Keys</h1><p>Manage tenant access, request quotas and isolated usage.</p></div>
        <div className="header-actions">
          {unlocked && <button className="button" onClick={lock}><LockKeyhole size={15}/> Lock</button>}
          <ThemeSwitcher/>
        </div>
      </header>
      {error && <div role="alert" className="tenant-error">{error}</div>}
      {!unlocked ? (
        <section className="panel tenant-lock">
          <div className="tenant-lock-icon"><ShieldCheck size={28}/></div>
          <h2>Administrator access</h2>
          <p>Enter the server's administrator key. Your credentials are not saved in browser storage.</p>
          <p>Tenant keys are issued by the administrator. Visitors can try the Playground without a tenant key when public demo mode is enabled.</p>
          <form onSubmit={unlock} className="tenant-form">
            <label>Administrator key<input type="password" autoComplete="off" value={secret} onChange={e => setSecret(e.target.value)} required minLength={32}/></label>
            <button className="button tenant-primary" disabled={busy || secret.length < 32}>{busy ? 'Verifying…' : 'Unlock'}</button>
          </form>
        </section>
      ) : (
        <div className="tenant-grid">
          <aside className="panel tenant-panel">
            <div className="tenant-heading"><h2>Tenants</h2><button className="button" aria-label="Refresh tenants" disabled={busy} onClick={() => pageTenants(offset)}><RefreshCw size={14}/></button></div>
            <form onSubmit={create} className="tenant-form">
              <label>Tenant name<input value={name} maxLength={120} onChange={e => setName(e.target.value)} required placeholder="e.g. Demo application"/></label>
              <label>Requests/minute<input type="number" value={rpm} min={1} max={120} required onChange={e => setRpm(Number(e.target.value))}/></label>
              <button className="button tenant-primary" disabled={busy || !name.trim()}><Plus size={15}/> Create tenant</button>
            </form>
            <div className="tenant-list">
              {tenants.length === 0 && <p>No tenants on this page.</p>}
              {tenants.map(tenant => <button key={tenant.id} className={'tenant-list-item' + (selected?.id === tenant.id ? ' selected' : '')} disabled={busy} onClick={() => selectTenant(tenant)}>
                <span><strong>{tenant.name}</strong><small>{tenant.rpm} requests/min</small></span>
                <span className={'status-badge ' + (tenant.active ? 'success' : 'warning')}>{tenant.active ? 'Active' : 'Disabled'}</span>
              </button>)}
            </div>
            <div className="tenant-pager">
              <button className="button" disabled={busy || offset === 0} onClick={() => pageTenants(Math.max(0, offset - 100))}>Previous</button>
              <button className="button" disabled={busy || tenants.length < 100} onClick={() => pageTenants(offset + 100)}>Next</button>
            </div>
          </aside>
          <div className="tenant-detail">
            {!selected ? <section className="panel tenant-empty"><KeyRound size={28}/><h2>Select or create a tenant</h2><p>Each tenant has separate credentials, cache entries and usage records.</p></section> : <>
              <section className="panel tenant-panel">
                <div className="tenant-heading"><div><h2>{selected.name}</h2><p className="mono tenant-id">{selected.id}</p></div><button className="button" disabled={busy} onClick={() => void run(client => loadTenant(client, selected, keyOffset))}><RefreshCw size={14}/> Refresh</button></div>
                <form className="tenant-inline-form" onSubmit={e => { e.preventDefault(); update(selected.active) }}>
                  <label>Requests/minute<input type="number" min={1} max={120} required value={tenantRpm} onChange={e => setTenantRpm(Number(e.target.value))}/></label>
                  <button className="button" disabled={busy || tenantRpm === selected.rpm}>Save quota</button>
                  <button type="button" className="button" disabled={busy} onClick={() => update(!selected.active)}>{selected.active ? 'Disable tenant' : 'Enable tenant'}</button>
                </form>
              </section>
              <section className="panel tenant-panel">
                <div className="tenant-heading"><h2>API keys</h2><span className="count-label">Raw keys are shown once</span></div>
                <form onSubmit={issue} className="tenant-inline-form">
                  <label>Key name<input required maxLength={120} value={keyName} onChange={e => setKeyName(e.target.value)} placeholder="e.g. Local SDK"/></label>
                  <button className="button tenant-primary" disabled={busy || !selected.active || !keyName.trim()}><Plus size={15}/> Issue key</button>
                </form>
                {token && <div className="tenant-issued">
                  <strong>Copy your new API key now</strong><p>You cannot retrieve this secret again.</p>
                  <code className="mono">{token}</code>
                  <div className="tenant-pager"><button className="button" onClick={async () => { try { await navigator.clipboard.writeText(token); setCopied(true) } catch { setError('Clipboard unavailable. Select and copy the key manually.') } }}><Copy size={14}/>{copied ? 'Copied' : 'Copy key'}</button><button className="button" onClick={() => { setToken(''); setCopied(false) }}>Dismiss</button></div>
                </div>}
                <div className="table-scroll"><table className="tenant-table"><thead><tr><th>Name</th><th>Prefix</th><th>Status</th><th>Action</th></tr></thead><tbody>
                  {keys.map(key => <tr key={key.id}><td>{key.name}</td><td className="mono">{key.prefix}…</td><td><span className={'status-badge ' + (key.revoked_at ? 'error' : 'success')}>{key.revoked_at ? 'Revoked' : 'Issued'}</span></td><td><button className="button" disabled={busy || !!key.revoked_at} onClick={() => revoke(key)}>Revoke</button></td></tr>)}
                  {!keys.length && <tr><td colSpan={4}>No keys on this page.</td></tr>}
                </tbody></table></div>
                <div className="tenant-pager"><button className="button" disabled={busy || keyOffset === 0} onClick={() => void run(client => loadTenant(client, selected, keyOffset - 100))}>Previous</button><button className="button" disabled={busy || keys.length < 100} onClick={() => void run(client => loadTenant(client, selected, keyOffset + 100))}>Next</button></div>
              </section>
              <section className="panel tenant-panel">
                <div className="tenant-heading"><h2>Usage</h2><span className="count-label">Last 7 days (UTC)</span></div>
                <div className="tenant-metrics">{metrics.map(([label, value]) => <div className="metric-cell" key={label}><span className="metric-label">{label}</span><span className="metric-value mono">{value}</span></div>)}</div>
                <p className="tenant-note">Recorded authenticated chat requests only. Cost is an estimate, not an invoice. {fx.status === 'ready' ? 'Converted from USD using the reference rate dated ' + fx.date + '. ' : fx.preferred !== 'USD' ? 'Preferred currency rate unavailable or loading; showing USD. ' : ''}Unknown-cost successes: {usage?.unknown_cost_successes ?? 0}. Cached requests do not report model tokens.</p>
              </section>
            </>}
          </div>
        </div>
      )}
    </div>
  )
}
