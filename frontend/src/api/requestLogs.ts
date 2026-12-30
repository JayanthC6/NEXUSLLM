import { api } from './client'
import type { RequestHistoryResponse } from '../types/gateway'

export type RequestProviderFilter = '' | 'gemini' | 'groq' | 'unattributed'

export interface RequestLogFilters {
  days: number
  provider: RequestProviderFilter
  statusCode: number | null
  page: number
  pageSize: number
}

export async function fetchRequestLogs(filters: RequestLogFilters, signal?: AbortSignal): Promise<RequestHistoryResponse> {
  const { data } = await api.get<RequestHistoryResponse>('/api/v1/analytics/requests', {
    signal,
    params: {
      days: filters.days,
      page: filters.page,
      page_size: filters.pageSize,
      ...(filters.provider ? { provider: filters.provider } : {}),
      ...(filters.statusCode !== null ? { status_code: filters.statusCode } : {}),
    },
  })
  if (!data || !Array.isArray(data.requests) ||
      !Number.isInteger(data.total) || data.total < 0 ||
      !Number.isInteger(data.page) || data.page < 1 ||
      !Number.isInteger(data.page_size) || data.page_size < 1 ||
      !Number.isInteger(data.total_pages) || data.total_pages < 0 ||
      data.requests.some(row => !row || typeof row.id !== 'string' ||
        typeof row.created_at !== 'string' || !Array.isArray(row.attempted_providers) ||
        !Array.isArray(row.skipped_providers))) {
    throw new Error('The request history endpoint returned an unexpected response.')
  }
  return data
}
