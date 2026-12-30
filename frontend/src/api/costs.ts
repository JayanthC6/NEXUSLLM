import { api } from './client'
import type { CostSummaryResponse } from '../types/costs'

export async function fetchCostSummary(days: number, signal?: AbortSignal): Promise<CostSummaryResponse> {
  const { data } = await api.get<CostSummaryResponse>('/api/v1/analytics/costs', {
    params: { days }, signal,
  })
  if (!data || typeof data.currency !== 'string' || typeof data.pricing_note !== 'string' ||
      ![data.total_requests, data.input_tokens, data.output_tokens, data.total_tokens,
        data.cost_recorded_requests, data.cost_unknown_requests, data.cache_hits]
        .every(value => Number.isInteger(value) && value >= 0) ||
      (data.total_estimated_cost !== null &&
        (typeof data.total_estimated_cost !== 'string' ||
          !data.total_estimated_cost.trim() || !Number.isFinite(Number(data.total_estimated_cost))))) {
    throw new Error('The cost summary endpoint returned an unexpected response.')
  }
  return data
}
