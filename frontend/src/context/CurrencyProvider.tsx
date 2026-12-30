import { useEffect, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fetchExchangeRate } from '../api/exchangeRates'
import { convertUsdCost, formatUsdCost, isDisplayCurrency, type DisplayCurrency } from '../utils/currency'
import { CurrencyContext, type CurrencyPreferences } from './currency-context'

const STORAGE_KEY = 'nexusllm-currency'
const DAY = 24 * 60 * 60 * 1000

export function CurrencyProvider({ children }: { children: ReactNode }) {
  const [preferred, setPreferred] = useState<DisplayCurrency>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      return isDisplayCurrency(saved) ? saved : 'USD'
    } catch {
      return 'USD'
    }
  })

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, preferred) } catch { /* storage unavailable */ }
  }, [preferred])

  const exchange = useQuery({
    queryKey: ['usd-reference-rate', preferred],
    enabled: preferred !== 'USD',
    queryFn: ({ signal }) => {
      if (preferred === 'USD') throw new Error('USD does not require an exchange rate.')
      return fetchExchangeRate(preferred, signal)
    },
    staleTime: DAY,
    gcTime: DAY,
    refetchInterval: DAY,
    retry: false,
    networkMode: 'always',
  })

  // Never display USD numbers with a non-USD label, or use a rate for another currency.
  const valid = preferred !== 'USD' && !exchange.isError && exchange.data?.quote === preferred
    ? exchange.data : undefined
  const currency = valid ? preferred : 'USD'
  const rate = valid?.rate ?? 1
  const status: CurrencyPreferences['status'] = preferred === 'USD' ? 'usd'
    : valid ? 'ready' : exchange.isError ? 'unavailable' : 'loading'

  const value: CurrencyPreferences = {
    preferred, setPreferred, currency, rate,
    date: valid?.date,
    status,
    refreshing: preferred !== 'USD' && exchange.isFetching,
    refresh: () => { if (preferred !== 'USD') void exchange.refetch() },
    formatCost: amount => formatUsdCost(amount, currency, rate),
    convertCost: amount => convertUsdCost(amount, rate),
  }

  return <CurrencyContext.Provider value={value}>{children}</CurrencyContext.Provider>
}
