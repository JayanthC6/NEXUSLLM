/** Verified GET /api/v1/analytics/costs response. */
export interface CostSummaryResponse {
  currency: string
  total_requests: number
  input_tokens: number
  output_tokens: number
  total_tokens: number
  total_estimated_cost: string | null
  cost_recorded_requests: number
  cost_unknown_requests: number
  cache_hits: number
  pricing_note: string
}
