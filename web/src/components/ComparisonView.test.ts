import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import type { ComparisonResponse, ComparisonRow } from '../types'

const compareInstruments = vi.fn()
const earlyExitScenario = vi.fn()
vi.mock('../api', () => ({
  compareInstruments: (...args: unknown[]) => compareInstruments(...args),
  earlyExitScenario: (...args: unknown[]) => earlyExitScenario(...args),
}))

const { default: ComparisonView } = await import('./ComparisonView.vue')

function makeRow(overrides: Partial<ComparisonRow>): ComparisonRow {
  return {
    rank: 1,
    instrument_key: 'deposit:1',
    kind: 'deposit',
    title: 'Savings 12M',
    status: 'ok',
    reasons: [],
    horizon_days: 365,
    scenario: false,
    values: { net_return: '0.042', real_return: null, net_result: '4200' },
    guaranteed: { principal: '100000' },
    inflation_kind: null,
    explanation: {
      conditions: {
        amount: '100000',
        currency: 'RUB',
        start_date: '2026-01-15',
        end_date: '2027-01-15',
        tax_regime: 'RU-2026-ndfl',
      },
      method_id: 'MTH-DEP-001',
      method_version: '1.0.0',
      costs: { fees: '0', tax: '7800', spread: null, total: '7800' },
      assumptions: ['Simple ACT/365 interest.'],
      risks: ['Not a promise of future returns.'],
      provenance: {
        source_code: 'SRC-010',
        as_of: '2026-01-15T00:00:00+00:00',
        received_at: '2026-01-15T01:00:00+00:00',
        snapshot_version: 'abc123',
        normalization_version: '1.0.0',
      },
      provenance_complete: true,
      tax_rule_version: 'RU-2026-ndfl',
      updated_at: '2026-01-15T01:00:00+00:00',
    },
    ...overrides,
  }
}

const response: ComparisonResponse = {
  request: {
    amount: '100000',
    currency: 'RUB',
    start_date: '2026-01-15',
    end_date: '2027-01-15',
    kinds: ['deposit', 'metal', 'ofz'],
    inflation_rate: null,
    inflation_kind: null,
  },
  metric: 'net_return',
  ranked: [makeRow({})],
  insufficient: [
    makeRow({
      rank: null,
      instrument_key: 'ofz:10',
      kind: 'ofz',
      title: 'ОФЗ #10',
      status: 'unavailable',
      reasons: ['FIELD_REQUIRED'],
      values: {},
      guaranteed: {},
    }),
  ],
}

async function submitForm(wrapper: ReturnType<typeof mount>) {
  const inputs = wrapper.findAll('form input[type="date"]')
  await inputs[0].setValue('2026-01-15')
  await inputs[1].setValue('2027-01-15')
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

describe('ComparisonView', () => {
  it('renders backend order, null real yield as dash with reason, and explanation', async () => {
    compareInstruments.mockResolvedValue(response)
    const wrapper = mount(ComparisonView)
    await submitForm(wrapper)

    expect(compareInstruments).toHaveBeenCalledOnce()
    const payload = compareInstruments.mock.calls[0][0]
    expect(payload).toMatchObject({
      amount: '100000',
      start_date: '2026-01-15',
      end_date: '2027-01-15',
      metric: 'net_return',
    })
    expect(payload.inflation_rate).toBeUndefined()

    const ranked = wrapper.find('[data-testid="ranked-deposit:1"]')
    expect(ranked.exists()).toBe(true)
    expect(ranked.text()).toContain('Savings 12M')
    // Null real yield renders as `—` with the machine reason, never as 0.
    expect(ranked.text()).toContain('—')
    expect(ranked.text()).not.toContain('0.00%')

    const explanation = wrapper.find('[data-testid="explanation-deposit:1"]')
    expect(explanation.text()).toContain('MTH-DEP-001')
    expect(explanation.text()).toContain('RU-2026-ndfl')
    expect(explanation.text()).toContain('SRC-010')
    expect(explanation.text()).toContain('abc123')

    const insufficient = wrapper.find('[data-testid="insufficient-ofz:10"]')
    expect(insufficient.exists()).toBe(true)
    expect(insufficient.text()).toContain('FIELD_REQUIRED')
  })

  it('marks scenario rows and shows forecast inflation as forecast', async () => {
    compareInstruments.mockResolvedValue({
      ...response,
      ranked: [
        makeRow({
          instrument_key: 'metal:1',
          kind: 'metal',
          scenario: true,
          inflation_kind: 'forecast',
          values: { net_return: '-0.02', real_return: '-0.06', net_result: '-2000' },
        }),
      ],
      insufficient: [],
    })
    const wrapper = mount(ComparisonView)
    await submitForm(wrapper)
    const row = wrapper.find('[data-testid="ranked-metal:1"]')
    expect(row.text()).toContain('scenario')
    const forecastLabels = row.findAll('.reason-text')
    expect(forecastLabels.length).toBeGreaterThan(0)
  })

  it('shows API errors instead of stale results', async () => {
    compareInstruments.mockRejectedValue(new Error('INVALID_AMOUNT: amount must be positive'))
    const wrapper = mount(ComparisonView)
    await submitForm(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toContain('INVALID_AMOUNT')
    expect(wrapper.find('[data-testid="ranked-deposit:1"]').exists()).toBe(false)
  })

  it('runs the early-exit scenario and shows the machine reason for missing inputs', async () => {
    earlyExitScenario.mockResolvedValue({
      scenario: true,
      method_id: 'MTH-DEP-003',
      method_version: '1.0.0',
      status: 'error',
      reason: 'FIELD_REQUIRED',
      field: 'early_redemption_amount',
      values: {},
    })
    const wrapper = mount(ComparisonView)
    const form = wrapper.find('[data-testid="early-exit-form"]')
    await form.find('input').setValue('100000')
    await form.trigger('submit')
    await flushPromises()

    expect(earlyExitScenario).toHaveBeenCalledOnce()
    expect(earlyExitScenario.mock.calls[0][0]).toMatchObject({
      kind: 'deposit',
      principal: '100000',
    })
    const result = wrapper.find('[data-testid="early-exit-result"]')
    expect(result.text()).toContain('FIELD_REQUIRED')
    expect(result.text()).toContain('early_redemption_amount')
  })
})
