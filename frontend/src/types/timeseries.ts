export type TimeseriesInterval = 'hour' | 'day'

/** Actual analytics/timeseries response fields. */
export interface TimeseriesBucket {
  timestamp: string
  total_requests: number
  successful_requests: number
  failed_requests: number
  cache_hits: number
  average_latency_ms: number | null
  total_tokens: number
  estimated_cost: string | null
}

export type TimeseriesPayload =
  | TimeseriesBucket[]
  | { value: TimeseriesBucket[]; Count: number }
