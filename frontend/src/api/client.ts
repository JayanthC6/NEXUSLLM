import axios from 'axios'

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:9000'
).replace(/\/+$/, '')

export const API_DOCS_URL =
  import.meta.env.VITE_API_DOCS_URL || API_BASE_URL + '/docs'

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: { Accept: 'application/json' },
})

export function describeError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response) {
      const detail: unknown = error.response.data?.detail
      return typeof detail === 'string'
        ? detail
        : `Gateway returned HTTP ${error.response.status}.`
    }
    return 'Cannot reach the gateway. Check FastAPI, CORS, and VITE_API_BASE_URL.'
  }
  return error instanceof Error ? error.message : 'An unexpected error occurred.'
}
