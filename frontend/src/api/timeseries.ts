import { api } from './client'
import type { TimeseriesBucket, TimeseriesInterval, TimeseriesPayload } from '../types/timeseries'

export async function fetchTimeseries(days: number, interval: TimeseriesInterval, signal?: AbortSignal): Promise<TimeseriesBucket[]> {
  const { data } = await api.get<TimeseriesPayload>('/api/v1/analytics/timeseries', {
    params: { days, interval }, signal,
  })
  const rows = Array.isArray(data) ? data : data?.value
  if (!Array.isArray(rows) || rows.some(row =>
    !row || typeof row.timestamp !== 'string' || !Number.isFinite(Date.parse(row.timestamp)) ||
    ![row.total_requests, row.successful_requests, row.failed_requests, row.cache_hits, row.total_tokens]
      .every(value => typeof value === 'number' && Number.isFinite(value) && value >= 0) ||
    (row.average_latency_ms !== null && (!Number.isFinite(row.average_latency_ms) || row.average_latency_ms < 0))
  )) {
    throw new Error('The time-series endpoint returned an unexpected response.')
  }
  return [...rows].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp))
}
