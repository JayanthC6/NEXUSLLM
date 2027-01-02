import { API_BASE_URL } from './client'
import type { ChatRequest, ChatResult } from '../types/chat'
import { readStream, type StreamProgress } from './stream-reader'
export { StreamError, type StreamProgress } from './stream-reader'

export async function streamChat(
  request: ChatRequest, signal: AbortSignal,
  onProgress: (progress: StreamProgress) => void,
): Promise<ChatResult> {
  const response = await fetch(API_BASE_URL + '/api/v1/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ ...request, use_cache: false }),
    signal,
  })
  return readStream(response, request, onProgress)
}
