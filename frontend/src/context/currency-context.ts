import { createContext, useContext } from 'react'
import type { DisplayCurrency } from '../utils/currency'

export interface CurrencyPreferences {
  preferred: DisplayCurrency
  setPreferred: (currency: DisplayCurrency) => void
  currency: DisplayCurrency
  rate: number
  date?: string
  status: 'usd' | 'loading' | 'ready' | 'unavailable'
  refreshing: boolean
  refresh: () => void
  formatCost: (value: string | null | undefined) => string
  convertCost: (value: string | null | undefined) => number | null
}

export const CurrencyContext = createContext<CurrencyPreferences | null>(null)

export function useCurrency() {
  const context = useContext(CurrencyContext)
  if (!context) throw new Error('CurrencyProvider is required')
  return context
}
