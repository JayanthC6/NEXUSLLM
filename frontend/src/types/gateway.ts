export interface OverviewResponse {
  total_requests: number
  successful_requests: number
  failed_requests: number
  rate_limited_requests: number
  success_rate: number
  cache_hits: number
  cache_hit_percentage: number
  fallback_requests: number
  total_retries: number
  average_latency_ms: number | null
  p95_latency_ms: number | null
  total_tokens: number
  total_estimated_cost: string | null
  cost_recorded_requests: number
  cost_unknown_requests: number
}

export interface CircuitInfo {
  state: 'closed' | 'half_open' | 'open'
  consecutive_failures: number
  recovery_ready: boolean
  probe_in_progress: boolean
}
export interface CircuitsResponse {
  circuits: Record<string, CircuitInfo>
}
export interface ProvidersResponse {
  providers: string[]
}
export interface RequestRecord {
  id: string
  requested_provider: string
  provider: string | null
  model: string | null
  status_code: number
  success: boolean
  cache_hit: boolean
  fallback_used: boolean
  retry_count: number
  latency_ms: number | null
  gateway_latency_ms: number | null
  input_tokens: number | null
  output_tokens: number | null
  total_tokens: number | null
  estimated_cost: string | null
  attempted_providers: string[]
  skipped_providers: string[]
  error_type: string | null
  created_at: string
}
export interface RequestHistoryResponse {
  total: number
  page: number
  page_size: number
  total_pages: number
  requests: RequestRecord[]
}
export interface LiveProviderMetrics {
  total_requests: number
  successful_requests: number
  failed_requests: number
  average_latency_ms: number
  success_rate: number
}
export interface LiveMetrics {
  providers: Record<string, LiveProviderMetrics>
  cache: {
    cache_enabled: boolean
    cache_hits: number
    cache_misses: number
    cache_bypasses: number
    total_cache_lookups: number
    cache_hit_rate: number
    ttl_seconds: number
  }
  rate_limiting: {
    enabled: boolean
    max_requests: number
    window_seconds: number
    allowed_requests: number
    blocked_requests: number
    redis_errors: number
  }
}
export interface DemoLimits {
  max_prompt_chars: number
  max_tokens: number
  requests_per_24h: number
  requests_per_minute: number
  client_requests_per_minute: number
}
export interface GatewayInfo {
  service: string
  version: string
  message: string
  public_demo?: boolean
  demo_limits?: DemoLimits | null
}
export interface HealthResponse {
  status: string
}
