/** Display the backend's decimal string without rounding small estimates. */
export function decimalCost(value: string | null | undefined): string | null {
  if (value == null || !value.trim()) return null
  const trimmed = value.trim()
  const match = /^(\+?)(\d+)(?:\.(\d+))?$/.exec(trimmed)
  if (match) {
    const whole = match[2].replace(/^0+(?=\d)/, '')
    const fraction = (match[3] ?? '').replace(/0+$/, '')
    return fraction ? whole + '.' + fraction : whole
  }
  // PostgreSQL Decimal values can serialize zero as 0E-10.
  if (/^[+-]?\d+(?:\.\d+)?[eE][+-]?\d+$/.test(trimmed) && Number.isFinite(Number(trimmed))) {
    if (Number(trimmed) === 0) return '0'
    return trimmed
  }
  return null
}

export function recordedCost(value: string | null | undefined, currency?: string): string {
  const decimal = decimalCost(value)
  if (decimal === null) return '—'
  return currency === 'USD' ? '$' + decimal : currency ? currency + ' ' + decimal : decimal
}

export function numericCost(value: string | null | undefined): number | null {
  const decimal = decimalCost(value)
  if (decimal === null) return null
  const result = Number(decimal)
  return Number.isFinite(result) && result >= 0 ? result : null
}
