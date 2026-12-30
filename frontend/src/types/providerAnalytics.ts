/** Observed GET /api/v1/analytics/providers response row. */
export interface ProviderAnalyticsRow {
  provider: string
  total_requests: number
  successful_requests: number
  failed_requests: number
  success_rate: number
  cache_hits: number
  fallback_requests: number
  average_latency_ms: number | null
  total_tokens: number
  total_estimated_cost: string | null
  cost_recorded_requests: number
}

/** Handle the array and the value/Count envelope seen in PowerShell output. */
export type ProviderAnalyticsPayload =
  | ProviderAnalyticsRow[]
  | { value: ProviderAnalyticsRow[]; Count: number }
