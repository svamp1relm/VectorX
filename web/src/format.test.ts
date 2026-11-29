import { describe, expect, it } from 'vitest'
import { dateTimeLocalToUtc, formatDate, formatNumber, formatPercent, formatR } from './format'

describe('research value formatting', () => {
  it('formats ratios as locale-aware percentages without changing their scale in code', () => {
    expect(formatPercent(0.2, 'en')).toBe('20%')
    expect(formatPercent(0, 'en')).toBe('0%')
    expect(formatPercent(null, 'en')).toBe('—')
  })

  it('formats numbers and R values with explicit units', () => {
    expect(formatNumber(10000, 'en', 2)).toBe('10,000')
    expect(formatR(0.6, 'en')).toBe('0.6 R')
    expect(formatR(null, 'en')).toBe('—')
  })

  it('uses Intl for dates and preserves an invalid source string', () => {
    expect(formatDate('2026-09-22T00:00:00Z', 'en')).toContain('2026')
    expect(formatDate('not-a-date', 'en')).toBe('not-a-date')
  })
})


describe('datetime-local form values', () => {
  it('converts the device-local date and time to an explicit UTC timestamp', () => {
    const value = '2024-01-01T03:30'

    expect(dateTimeLocalToUtc(value)).toBe(new Date(value).toISOString())
    expect(dateTimeLocalToUtc(value)).toMatch(/Z$/)
  })

  it('preserves an invalid value for normal request error handling', () => {
    expect(dateTimeLocalToUtc('not-a-date')).toBe('not-a-date')
  })
})
