/** Mirrors the explicit PublicSettingsResponse from app/api/settings.py. */
export interface RuntimeSettings {
  app_name: string
  app_version: string
  providers: Record<string, string>
  cache: {
    enabled: boolean
    ttl_seconds: number
  }
  rate_limiting: {
    enabled: boolean
    max_requests: number
    window_seconds: number
  }
  retry: {
    max_retries: number
    base_delay_seconds: number
  }
  circuit_breaker: {
    failure_threshold: number
    recovery_timeout_seconds: number
  }
  timeouts: {
    request_timeout_seconds: number
    provider_attempt_timeout_seconds: number
    gateway_timeout_seconds: number
  }
}
