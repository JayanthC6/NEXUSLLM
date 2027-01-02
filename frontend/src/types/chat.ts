/** Current FastAPI chat request and observed response contract. */
export interface ChatRequest {
  prompt: string
  temperature: number
  max_tokens: number
  provider: string
  use_cache: boolean
}

export interface ChatResponse {
  provider: string
  model: string
  content: string
  latency_ms: number
  fallback_used: boolean
  cache_hit: boolean
  attempted_providers: string[]
  skipped_providers: string[]
  retry_count: number
  gateway_latency_ms: number | null
  input_tokens: number | null
  output_tokens: number | null
  total_tokens: number | null
  ttft_ms?: number
  finish_reason?: 'stop' | 'length' | null
}

export interface ChatResult {
  status: number
  response: ChatResponse
  request: ChatRequest
}

export interface RequestIdentifiers {
  traceId?: string
  requestId?: string
}
