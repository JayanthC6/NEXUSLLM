import axios from 'axios'
import { StreamError } from './stream'
import { api } from './client'
import { readRequestIdentifiers } from '../utils/developer-tools'
import type { ChatRequest, ChatResponse, ChatResult, RequestIdentifiers } from '../types/chat'

/** Send one request only; the backend owns retry and fallback policy. */
export async function generateChat(
  request: ChatRequest,
  onIdentifiers: (ids: RequestIdentifiers) => void,
): Promise<ChatResult> {
  try {
    const result = await api.post<ChatResponse>('/api/v1/chat', request, {
      timeout: 35000,
    })
    onIdentifiers(readRequestIdentifiers(name => result.headers[name]))
    return { status: result.status, response: result.data, request }
  } catch (error) {
    if (axios.isAxiosError(error) && error.response) {
      onIdentifiers(readRequestIdentifiers(name => error.response?.headers[name]))
    }
    throw error
  }
}

export function chatError(error: unknown): { status?: number; message: string } {
  if (error instanceof StreamError) return { status: error.status, message: error.message }
  if (!axios.isAxiosError(error)) {
    return { message: error instanceof Error ? error.message : 'Unexpected request error.' }
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return { message: 'The browser timed out waiting for the gateway. The server may still have processed the request. Check Request Logs or Overview before submitting again.' }
  }
  if (!error.response) {
    return { message: 'Cannot reach FastAPI. Check the backend, CORS, and VITE_API_BASE_URL.' }
  }

  const status = error.response.status
  const detail: unknown = error.response.data?.detail
  let message = typeof detail === 'string' ? detail : ''
  if (Array.isArray(detail)) {
    message = detail.map(item =>
      typeof item?.msg === 'string' ? item.msg : 'Invalid request field'
    ).join('; ')
  } else if (detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string') {
    message = detail.message
  }

  if (status === 429) {
    const retryAfter = error.response.headers['retry-after']
    const retryText = retryAfter ? ' Retry-After: ' + String(retryAfter) + '.' : ''
    return { status, message: (message || 'Rate limit reached. Wait before generating again.') + retryText }
  }
  if (status === 422) return { status, message: message || 'The gateway rejected one or more input fields.' }
  if (status === 503) return { status, message: message || 'The gateway could not complete the request. Check the provider circuit states.' }
  if (status === 504) return { status, message: message || 'The gateway deadline was exceeded.' }
  return { status, message: message || 'Gateway returned HTTP ' + status + '.' }
}
