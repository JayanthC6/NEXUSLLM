import { parseExchangeRate, type DisplayCurrency, type ExchangeRate } from '../utils/currency'

/** Public reference rate. Never send prompts, credentials or usage data. */
export async function fetchExchangeRate(
  currency: Exclude<DisplayCurrency, 'USD'>,
  signal?: AbortSignal,
): Promise<ExchangeRate> {
  const url = new URL('https://api.frankfurter.dev/v2/rate/usd/' + currency.toLowerCase())
  url.searchParams.set('providers', 'ecb')

  const timeout = AbortSignal.timeout(8000)
  const response = await fetch(url, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
  })

  if (!response.ok) throw new Error('Exchange rate service returned HTTP ' + response.status + '.')
  return parseExchangeRate(await response.json(), currency)
}
