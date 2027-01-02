import { API_BASE_URL } from './client'
import type { ChatRequest, ChatResult, RequestIdentifiers } from '../types/chat'
import { readRequestIdentifiers } from '../utils/developer-tools'
import { readStream, type StreamProgress } from './stream-reader'
export { StreamError, type StreamProgress } from './stream-reader'

export async function streamChat(
  request: ChatRequest, signal: AbortSignal,
  onProgress: (progress: StreamProgress) => void,
  onIdentifiers: (ids: RequestIdentifiers) => void,
): Promise<ChatResult> {
  const response = await fetch(API_BASE_URL + '/api/v1/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ ...request, use_cache: false }),
    signal,
  })
  onIdentifiers(readRequestIdentifiers(name => response.headers.get(name)))
  return readStream(response, request, onProgress)
}
