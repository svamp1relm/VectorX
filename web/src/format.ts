import type { Locale } from './preferences'

function intlLocale(locale: Locale): string {
  return locale === 'ru' ? 'ru-RU' : 'en-US'
}

export function formatNumber(
  value: number | string | null | undefined,
  locale: Locale,
  maximumFractionDigits = 4,
): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  if (!Number.isFinite(value)) return String(value)
  return new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits }).format(value)
}

export function formatPercent(value: number | null | undefined, locale: Locale): string {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat(intlLocale(locale), {
    style: 'percent',
    maximumFractionDigits: 2,
  }).format(value)
}

export function formatR(value: number | null | undefined, locale: Locale): string {
  if (value === null || value === undefined) return '—'
  return `${formatNumber(value, locale)} R`
}

export function dateTimeLocalToUtc(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toISOString()
}

export function formatDate(value: string, locale: Locale): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(intlLocale(locale), {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}
