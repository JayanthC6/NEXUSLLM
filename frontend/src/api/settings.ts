import { api } from './client'
import type { RuntimeSettings } from '../types/settings'

export async function fetchRuntimeSettings(signal?: AbortSignal): Promise<RuntimeSettings> {
  const { data } = await api.get<RuntimeSettings>('/api/v1/settings', { signal })
  if (!data || typeof data.app_name !== 'string' || typeof data.app_version !== 'string' ||
      !data.providers || typeof data.providers !== 'object' || Array.isArray(data.providers) ||
      !Object.values(data.providers).every(value => typeof value === 'string') ||
      !data.cache || !data.rate_limiting || !data.retry || !data.circuit_breaker || !data.timeouts ||
      typeof data.cache.enabled !== 'boolean' || typeof data.rate_limiting.enabled !== 'boolean' ||
      ![data.cache.ttl_seconds, data.rate_limiting.max_requests, data.rate_limiting.window_seconds,
        data.retry.max_retries, data.retry.base_delay_seconds, data.circuit_breaker.failure_threshold,
        data.circuit_breaker.recovery_timeout_seconds, data.timeouts.request_timeout_seconds,
        data.timeouts.provider_attempt_timeout_seconds, data.timeouts.gateway_timeout_seconds]
        .every(value => Number.isFinite(value) && value >= 0)) {
    throw new Error('The settings endpoint returned an unexpected response.')
  }
  return data
}
