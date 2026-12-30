import { api } from './client'
import type { ProviderAnalyticsPayload, ProviderAnalyticsRow } from '../types/providerAnalytics'

export async function fetchProviderAnalytics(days: number, signal?: AbortSignal): Promise<ProviderAnalyticsRow[]> {
  const { data } = await api.get<ProviderAnalyticsPayload>('/api/v1/analytics/providers', {
    params: { days }, signal,
  })
  const rows = Array.isArray(data) ? data : data?.value
  if (!Array.isArray(rows) || rows.some(row => !row || typeof row.provider !== 'string')) {
    throw new Error('The provider analytics endpoint returned an unexpected response.')
  }
  return rows
}
