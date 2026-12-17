import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type { SavingsComparisonResponse } from '../types'

const compareSavingsPilot = vi.fn()
vi.mock('../api', () => ({
  compareSavingsPilot: (...args: unknown[]) => compareSavingsPilot(...args),
}))

const { default: SavingsView } = await import('./SavingsView.vue')

const response: SavingsComparisonResponse = {
  request: {
    amount: '100000',
    currency: 'RUB',
    opening_date: '2026-01-31',
    available_by: '2027-01-31',
    manual_offer_present: true,
  },
  method_id: 'MTH-SAV-CMP-001',
  method_version: '1.0.0',
  checked_at: '2026-01-15',
  groups: [
    {
      maturity_date: '2027-01-31',
      rank: null,
      rows: [
        {
          offer_key: 'deposit:1',
          source: 'catalog',
          bank_name: 'Bank A',
          product_name: 'Срочный вклад',
          variant_code: 'bank-a-standard-365',
          status: 'ok',
          reasons: ['TAX_NOT_CALCULATED'],
          comparable: true,
          maturity_date: '2027-01-31',
          funds_available_date: '2027-01-31',
          values: {
            ending_amount_before_tax: '118000.00',
            income_before_tax: '18000.00',
            fees: '0',
            tax_amount: null,
          },
          early_redemption_terms: { interest: 'lost', confirmed: true },
          explanation: {
            conditions: {
              amount: '100000',
              currency: 'RUB',
              opening_date: '2026-01-31',
              available_by: '2027-01-31',
              maturity_date: '2027-01-31',
              funds_available_date: '2027-01-31',
              tax_regime: 'не рассчитывается',
            },
            method_id: 'MTH-DEP-001',
            method_version: '1.1.0',
            costs: { fees: '0', tax: null, spread: null, total: null },
            assumptions: ['Simple ACT/365 interest.'],
            risks: ['Not a promise.'],
            provenance: {
              source_code: 'SRC-003',
              as_of: '2026-01-15T00:00:00+00:00',
              received_at: '2026-01-15T01:00:00+00:00',
              snapshot_version: 'abc123',
              normalization_version: '1.1.0',
            },
            provenance_complete: true,
            tax_rule_version: null,
            updated_at: '2026-01-15T01:00:00+00:00',
          },
          provenance: {
            source_code: 'SRC-003',
            as_of: '2026-01-15T00:00:00+00:00',
            received_at: '2026-01-15T01:00:00+00:00',
            snapshot_version: 'abc123',
            normalization_version: '1.1.0',
          },
          entered_by_user: false,
          checked_at: '2026-01-15',
        },
      ],
    },
  ],
  unavailable: [],
  notes: ['Налог не рассчитывается: основная цифра — сумма до налога.'],
}

async function submit(wrapper: ReturnType<typeof mount>) {
  const dates = wrapper.findAll('form input[type="date"]')
  await dates[0].setValue('2026-01-31')
  await dates[1].setValue('2027-01-31')
  await wrapper.find('[data-testid="savings-form"]').trigger('submit')
  await flushPromises()
}

describe('SavingsView', () => {
  const preferences = usePreferences()

  beforeEach(() => {
    vi.clearAllMocks()
    preferences.setLocale('ru')
  })

  it('submits canonical decimals and renders grouped backend results', async () => {
    compareSavingsPilot.mockResolvedValue(response)
    const wrapper = mount(SavingsView)
    await submit(wrapper)

    expect(compareSavingsPilot).toHaveBeenCalledOnce()
    expect(compareSavingsPilot.mock.calls[0][0]).toMatchObject({
      amount: '100000',
      opening_date: '2026-01-31',
      available_by: '2027-01-31',
      manual_offer: {
        annual_rate: '0.18',
        year_basis: 365,
        term_days: 365,
        fee_amount: '0',
      },
    })

    const group = wrapper.find('[data-testid="savings-group-2027-01-31"]')
    expect(group.exists()).toBe(true)
    expect(group.text()).toContain('Bank A — Срочный вклад')
    expect(group.text()).toContain('118')
    expect(group.text()).toContain('000,00')
    expect(group.text()).toContain('18')
    expect(group.text()).toContain('000,00')
    expect(group.text()).toContain('Налог не рассчитан')
    expect(group.text()).toContain('SRC-003')
    expect(group.find('[data-testid="savings-row-deposit:1"]').exists()).toBe(true)
  })

  it('keeps an invalid amount local and never calls the API', async () => {
    const wrapper = mount(SavingsView)
    await wrapper.find('form input[inputmode="decimal"]').setValue('abc')
    await submit(wrapper)

    expect(compareSavingsPilot).not.toHaveBeenCalled()
    expect(wrapper.find('[role="alert"]').text()).toContain('Введите сумму')
  })

  it('shows an API error instead of stale results', async () => {
    compareSavingsPilot.mockRejectedValue(new Error('INVALID_AMOUNT: amount must be positive'))
    const wrapper = mount(SavingsView)
    await submit(wrapper)

    expect(wrapper.find('[role="alert"]').text()).toContain('INVALID_AMOUNT')
    expect(wrapper.find('[data-testid="savings-group-2027-01-31"]').exists()).toBe(false)
  })
})
