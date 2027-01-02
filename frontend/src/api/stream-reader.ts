import type { ChatRequest, ChatResponse, ChatResult } from '../types/chat'

export type StreamProgress = {
  text: string
  provider?: string
  model?: string
  ttftMs?: number
  fallback?: boolean
}

export class StreamError extends Error {
  status?: number
  constructor(message: string, status?: number) {
    super(message)
    this.name = 'StreamError'
    this.status = status
  }
}

export async function readStream(
  response: Response, request: ChatRequest,
  onProgress: (progress: StreamProgress) => void,
): Promise<ChatResult> {
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    const message = typeof detail === 'string' ? detail
      : typeof detail?.message === 'string' ? detail.message : 'Gateway returned HTTP ' + response.status
    const retryAfter = response.headers.get('Retry-After')
    throw new StreamError(message + (retryAfter ? ' Retry after ' + retryAfter + ' seconds.' : ''), response.status)
  }
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new StreamError('Expected a streaming response from the gateway.')
  }

  // SSE frames can span network chunks (including multibyte UTF-8 characters).
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let progress: StreamProgress = { text: '' }
  let result: ChatResult | undefined
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      let boundary: RegExpExecArray | null
      while ((boundary = /\r?\n\r?\n/.exec(buffer)) !== null) {
        const frame = buffer.slice(0, boundary.index)
        buffer = buffer.slice(boundary.index + boundary[0].length)
        const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).replace(/^ /, '')).join('\n')
        if (!data) continue
        const event = JSON.parse(data)
        if (result) throw new StreamError('Unexpected event after stream completion.')
        if (event.type === 'start') {
          progress = { ...progress, provider: event.provider, model: event.model,
            ttftMs: event.ttft_ms, fallback: event.fallback_used }
          onProgress(progress)
        } else if (event.type === 'delta' && typeof event.text === 'string') {
          progress = { ...progress, text: progress.text + event.text }
          onProgress(progress)
        } else if (event.type === 'done') {
          const completed: ChatResponse = { ...event.response, content: progress.text, ttft_ms: event.ttft_ms }
          result = { status: response.status, response: completed, request }
        } else if (event.type === 'error') {
          throw new StreamError(event.message || 'Provider stream failed.', event.status)
        } else {
          throw new StreamError('Unrecognized gateway stream event.')
        }
      }
      if (buffer.length > 1_000_000) throw new StreamError('Invalid oversized stream frame.')
      if (done) break
    }
    if (!result || buffer.trim()) throw new StreamError('Stream ended before completion. Partial output is not a successful response.')
    return result
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
