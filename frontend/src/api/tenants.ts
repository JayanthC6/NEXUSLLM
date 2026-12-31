import { api } from './client'

export type Tenant = { id: string; name: string; rpm: number; active: boolean; created_at: string }
export type TenantKey = { id: string; name: string; prefix: string; created_at: string; revoked_at: string | null }
export type Usage = {
  tenant_id: string; days: number; requests: number; successful: number; rate_limited: number
  failed: number; cache_hits: number; fallbacks: number; reported_tokens: number
  estimated_cost_usd: string; unknown_cost_successes: number
}
type IssuedKey = { key: TenantKey; token: string }
const root = '/api/v1/admin/tenants'
export function tenantApi(secret: string, signal: AbortSignal) {
  const config = { headers: { 'X-Nexus-Admin-Key': secret }, signal }
  return {
    tenants: async (offset = 0) => (await api.get<Tenant[]>(root, { ...config, params: { offset } })).data,
    createTenant: async (name: string, rpm: number) => (await api.post<Tenant>(root, { name, rpm }, config)).data,
    settings: async (id: string, rpm: number, active: boolean) => (await api.post<Tenant>(root + '/' + id + '/settings', { rpm, active }, config)).data,
    keys: async (id: string, offset = 0) => (await api.get<TenantKey[]>(root + '/' + id + '/keys', { ...config, params: { offset } })).data,
    issue: async (id: string, name: string) => (await api.post<IssuedKey>(root + '/' + id + '/keys', { name }, config)).data,
    revoke: async (id: string, key: string) => (await api.post<TenantKey>(root + '/' + id + '/keys/' + key + '/revoke', {}, config)).data,
    usage: async (id: string) => (await api.get<Usage>(root + '/' + id + '/usage', config)).data,
  }
}
