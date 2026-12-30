import { number, providerName } from './formatters'

export const formatUtc = (value: string) => {
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? '—' : date.toISOString().replace('T', ' ').replace('Z', ' UTC')
}

export const providerLabel = (value: string | null) => value ? providerName(value) : 'Unattributed'
export const tokenCount = (value: number | null) => value == null ? '—' : number(value)
