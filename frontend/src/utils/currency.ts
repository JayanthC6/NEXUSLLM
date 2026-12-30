import { numericCost, recordedCost } from './recordedCost'

export const CURRENCIES = {
  USD: 'US Dollar',
  INR: 'Indian Rupee',
  EUR: 'Euro',
  GBP: 'British Pound',
  JPY: 'Japanese Yen',
  CAD: 'Canadian Dollar',
  AUD: 'Australian Dollar',
} as const

export type DisplayCurrency = keyof typeof CURRENCIES

export function isDisplayCurrency(value: unknown): value is DisplayCurrency {
  return typeof value === 'string' &&
    Object.prototype.hasOwnProperty.call(CURRENCIES, value)
}

export interface ExchangeRate {
  base: 'USD'
  quote: Exclude<DisplayCurrency, 'USD'>
  date: string
  rate: number
}

export function parseExchangeRate(data: unknown, currency: Exclude<DisplayCurrency, 'USD'>): ExchangeRate {
  if (!data || typeof data !== 'object') throw new Error('Invalid exchange rate response.')
  const row = data as Record<string, unknown>
  if (row.base !== 'USD' || row.quote !== currency ||
      typeof row.rate !== 'number' || !Number.isFinite(row.rate) || row.rate <= 0 ||
      typeof row.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(row.date) ||
      !Number.isFinite(Date.parse(row.date)) ||
      new Date(row.date).toISOString().slice(0, 10) !== row.date) {
    throw new Error('Invalid USD exchange rate response.')
  }
  return { base: 'USD', quote: currency, date: row.date, rate: row.rate }
}

/** Source values stay in USD; unknown amounts remain null. */
export function convertUsdCost(value: string | null | undefined, rate: number): number | null {
  const amount = numericCost(value)
  if (amount === null || !Number.isFinite(rate) || rate <= 0) return null
  const converted = amount * rate
  return Number.isFinite(converted) ? converted : null
}

export function formatUsdCost(value: string | null | undefined, currency: DisplayCurrency, rate: number): string {
  const converted = convertUsdCost(value, rate)
  if (converted === null) return '—'
  // Keep exact backend decimal formatting in the original currency.
  if (currency === 'USD') return recordedCost(value, 'USD')
  // Token costs can be much smaller than a cent. Do not round to two decimal places.
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
    maximumSignificantDigits: 7,
  }).format(converted)
}
