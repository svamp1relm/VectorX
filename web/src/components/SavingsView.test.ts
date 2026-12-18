import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type {
  SavingsComparisonResponse,
  SavingsDeposit,
  SavingsComparisonRow,
  SavingsNotification,
} from '../types'

const compareSavingsPilot = vi.fn()
const listSavingsDeposits = vi.fn()
const createSavingsDeposit = vi.fn()
const correctSavingsDeposit = vi.fn()
const closeSavingsDeposit = vi.fn()
const extendSavingsDeposit = vi.fn()
const getSavingsNotificationPreference = vi.fn()
const listSavingsNotifications = vi.fn()
const markSavingsNotificationRead = vi.fn()
const setSavingsNotificationPreference = vi.fn()
vi.mock('../api', () => ({
  compareSavingsPilot: (...args: unknown[]) => compareSavingsPilot(...args),
  listSavingsDeposits: (...args: unknown[]) => listSavingsDeposits(...args),
  createSavingsDeposit: (...args: unknown[]) => createSavingsDeposit(...args),
  correctSavingsDeposit: (...args: unknown[]) => correctSavingsDeposit(...args),
  closeSavingsDeposit: (...args: unknown[]) => closeSavingsDeposit(...args),
  extendSavingsDeposit: (...args: unknown[]) => extendSavingsDeposit(...args),
  getSavingsNotificationPreference: (...args: unknown[]) =>
    getSavingsNotificationPreference(...args),
  listSavingsNotifications: (...args: unknown[]) => listSavingsNotifications(...args),
  markSavingsNotificationRead: (...args: unknown[]) =>
    markSavingsNotificationRead(...args),
  setSavingsNotificationPreference: (...args: unknown[]) =>
    setSavingsNotificationPreference(...args),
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
          deposit_terms_id: 1,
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
          early_redemption_terms: {
            interest: 'lost',
            principal: 'returned',
            confirmed: true,
          },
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

const unavailableRow: SavingsComparisonRow = {
  ...response.groups[0].rows[0],
  offer_key: 'deposit:stale',
  status: 'unavailable',
  comparable: false,
  reasons: ['STALE', 'FIELD_REQUIRED'],
  maturity_date: null,
  funds_available_date: null,
  values: {
    ending_amount_before_tax: null,
    income_before_tax: null,
    fees: null,
    tax_amount: null,
  },
}

const unknownCalculationResponse: SavingsComparisonResponse = {
  ...response,
  groups: [
    {
      ...response.groups[0],
      rows: [
        {
          ...response.groups[0].rows[0],
          offer_key: 'deposit:unknown-calculation',
          reasons: ['TAX_NOT_CALCULATED', 'FIELD_REQUIRED'],
          values: {
            ending_amount_before_tax: null,
            income_before_tax: null,
            fees: null,
            tax_amount: null,
          },
        },
      ],
    },
  ],
  unavailable: [unavailableRow],
}

const deposits: SavingsDeposit[] = [
  {
    id: 12,
    bank_name: 'Bank A',
    product_name: 'Срочный вклад',
    amount: '100000.00',
    currency: 'RUB',
    opening_date: '2025-12-20',
    maturity_date: '2026-02-01',
    status: 'active',
    maturity_state: 'overdue',
    deposit_terms_id: 1,
    account_id: 30,
    position_id: 40,
    closed_at: null,
    closed_on: null,
    closed_reason: null,
    created_at: '2025-12-20T10:00:00Z',
    updated_at: '2025-12-20T10:00:00Z',
  },
]

const notificationDeposit: SavingsDeposit = {
  ...deposits[0],
  id: 13,
  maturity_date: '2999-12-31',
  maturity_state: 'upcoming',
}

const notification: SavingsNotification = {
  id: 7,
  owner_id: null,
  deposit_id: 13,
  maturity_date: '2999-12-31',
  status: 'active',
  reason: '',
  created_at: '2999-12-25T08:00:00Z',
  read_at: null,
  deactivated_at: null,
  deposit: notificationDeposit,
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
    listSavingsDeposits.mockResolvedValue([])
    getSavingsNotificationPreference.mockResolvedValue({
      enabled: false,
      updated_at: null,
    })
    listSavingsNotifications.mockResolvedValue([])
    setSavingsNotificationPreference.mockResolvedValue({
      enabled: true,
      updated_at: '2999-12-25T08:00:00Z',
    })
    markSavingsNotificationRead.mockResolvedValue({
      ...notification,
      status: 'read',
      read_at: '2999-12-25T09:00:00Z',
    })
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
    expect(group.text()).toContain(
      'Проценты теряются, основная сумма возвращается (условие подтверждено)',
    )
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

  it('shows loading states while backend requests are pending', () => {
    listSavingsDeposits.mockReturnValue(new Promise(() => {}))
    getSavingsNotificationPreference.mockReturnValue(new Promise(() => {}))
    const wrapper = mount(SavingsView)

    expect(wrapper.text()).toContain('Загрузка вкладов…')
    expect(wrapper.text()).toContain('Загрузка напоминаний…')
  })

  it('shows a calculation loading state and then an empty result', async () => {
    let resolveComparison!: (value: SavingsComparisonResponse) => void
    compareSavingsPilot.mockReturnValueOnce(
      new Promise<SavingsComparisonResponse>((resolve) => {
        resolveComparison = resolve
      }),
    )
    const wrapper = mount(SavingsView)
    await submit(wrapper)

    const submitButton = wrapper
      .find('[data-testid="savings-form"]')
      .find('button[type="submit"]')
    expect(submitButton.text()).toContain('Расчёт…')

    resolveComparison({ ...response, groups: [], unavailable: [], notes: [] })
    await flushPromises()

    expect(submitButton.text()).toContain('Сравнить вклады')
    expect(wrapper.text()).toContain('Для этого запроса нет сопоставимых предложений.')
  })

  it('explains unavailable, stale, and unknown calculation values', async () => {
    compareSavingsPilot.mockResolvedValue(unknownCalculationResponse)
    const wrapper = mount(SavingsView)
    await submit(wrapper)

    const row = wrapper.find('[data-testid="savings-row-deposit:unknown-calculation"]')
    expect(row.text()).toContain('—')
    expect(row.text()).toContain('Недостаточно данных')

    const unavailable = wrapper.find('.savings-unavailable')
    expect(unavailable.text()).toContain('Данные просрочены')
    expect(unavailable.text()).toContain('Недостаточно данных')
  })

  it('loads recorded deposits and shows overdue maturity separately', async () => {
    listSavingsDeposits.mockResolvedValue(deposits)
    const wrapper = mount(SavingsView)
    await flushPromises()

    expect(listSavingsDeposits).toHaveBeenCalledWith(true)
    expect(wrapper.find('[data-testid="deposit-12"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="deposit-12"]').text()).toContain('Bank A — Срочный вклад')
    expect(wrapper.find('[data-testid="deposit-12"]').text()).toContain('100 000,00')
    expect(wrapper.find('[data-testid="deposit-12"]').text()).toContain(
      'Дата окончания прошла',
    )
  })

  it('shows a reminder and opens comparison without putting money in the URL', async () => {
    getSavingsNotificationPreference.mockResolvedValue({
      enabled: true,
      updated_at: '2999-12-25T08:00:00Z',
    })
    listSavingsNotifications.mockResolvedValue([notification])
    const wrapper = mount(SavingsView)
    await flushPromises()

    const reminder = wrapper.find('[data-testid="savings-notification-7"]')
    expect(reminder.exists()).toBe(true)
    expect(reminder.text()).toContain('Вклад скоро заканчивается')
    expect(reminder.text()).toContain('31.12.2999')

    await reminder.find('[data-testid="open-notification-7"]').trigger('click')
    const amountInput = wrapper.find('[data-testid="savings-form"] input[inputmode="decimal"]')
    expect((amountInput.element as HTMLInputElement).value).toBe('100000.00')
    expect(window.location.hash).not.toContain('100000')
    expect(wrapper.find('[data-testid="savings-notification-7"]').exists()).toBe(true)
  })

  it('records a deposit from a comparison result after confirmation', async () => {
    compareSavingsPilot.mockResolvedValue(response)
    const wrapper = mount(SavingsView)
    await submit(wrapper)

    await wrapper.find('[data-testid="record-deposit:1"]').trigger('click')
    await wrapper.find('[data-testid="savings-deposit-form"]').trigger('submit')
    await flushPromises()

    expect(createSavingsDeposit).toHaveBeenCalledOnce()
    expect(createSavingsDeposit.mock.calls[0][0]).toMatchObject({
      bank_name: 'Bank A',
      product_name: 'Срочный вклад',
      amount: '100000',
      opening_date: '2026-01-31',
      maturity_date: '2027-01-31',
      deposit_terms_id: 1,
    })
    expect(typeof createSavingsDeposit.mock.calls[0][0].request_key).toBe('string')
  })

  it('sends a correction from the edit form', async () => {
    listSavingsDeposits.mockResolvedValue(deposits)
    const wrapper = mount(SavingsView)
    await flushPromises()

    await wrapper.findAll('button').find((button) => button.text() === 'Исправить')!.trigger('click')
    await wrapper.find('[data-testid="savings-deposit-form"] input[inputmode="decimal"]').setValue('95 000,50')
    await wrapper.find('[data-testid="savings-deposit-form"]').trigger('submit')
    await flushPromises()

    expect(correctSavingsDeposit).toHaveBeenCalledWith(12, expect.objectContaining({
      amount: '95000.50',
      bank_name: 'Bank A',
      maturity_date: '2026-02-01',
    }))
  })
})
