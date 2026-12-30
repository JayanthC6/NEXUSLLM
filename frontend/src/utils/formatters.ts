export const number = (value: number) => new Intl.NumberFormat('en-US').format(value)
export const percent = (value: number) => `${Number(value.toFixed(2))}%`
export function latency(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${value.toFixed(2)} ms`
}
export function cost(value: string | null | undefined): string {
  if (value == null || value.trim() === '') return '—'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '—'
  // Preserve tiny, nonzero estimates instead of rounding them to zero.
  return `$${amount > 0 && amount < 0.000001 ? amount.toFixed(10) : amount.toFixed(6)}`
}
export function providerName(value: string | null): string {
  if (!value) return '—'
  return value.charAt(0).toUpperCase() + value.slice(1)
}
export function utcTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? '—' : date.toISOString().slice(11, 23)
}
