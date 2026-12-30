import { api } from './client'
import type {
  OverviewResponse, CircuitsResponse, ProvidersResponse, RequestHistoryResponse,
  LiveMetrics, GatewayInfo, HealthResponse,
} from '../types/gateway'

export const gatewayApi = {
  overview: async (days: number, signal?: AbortSignal) =>
    (await api.get<OverviewResponse>('/api/v1/analytics/overview', { params: { days }, signal })).data,
  requests: async (days: number, signal?: AbortSignal) =>
    (await api.get<RequestHistoryResponse>('/api/v1/analytics/requests', {
      params: { days, page: 1, page_size: 6 }, signal,
    })).data,
  circuits: async (signal?: AbortSignal) =>
    (await api.get<CircuitsResponse>('/api/v1/circuits', { signal })).data,
  providers: async (signal?: AbortSignal) =>
    (await api.get<ProvidersResponse>('/api/v1/providers', { signal })).data,
  metrics: async (signal?: AbortSignal) =>
    (await api.get<LiveMetrics>('/api/v1/metrics', { signal })).data,
  info: async (signal?: AbortSignal) =>
    (await api.get<GatewayInfo>('/', { signal })).data,
  health: async (signal?: AbortSignal) =>
    (await api.get<HealthResponse>('/health', { signal })).data,
}
