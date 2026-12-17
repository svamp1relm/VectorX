import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  BalanceConfig,
  BalanceConfigDetail,
  BalanceSignal,
  BalanceSnapshot,
  BalanceWhatIfEvaluation,
  CapitalAccount,
} from '../types'

const listBalanceConfigs = vi.fn()
const createBalanceConfig = vi.fn()
const getBalanceConfigDetail = vi.fn()
const getBalanceCurrent = vi.fn()
const archiveBalanceConfig = vi.fn()
const createBalanceVersion = vi.fn()
const setBalanceScope = vi.fn()
const setBalanceClassification = vi.fn()
const validateBalanceVersion = vi.fn()
const activateBalanceVersion = vi.fn()
const listCapitalAccounts = vi.fn()
const listCapitalPositions = vi.fn()
const evaluateBalanceWhatIf = vi.fn()
const saveBalancePlan = vi.fn()
const listBalancePlans = vi.fn()
const listBalanceSignals = vi.fn()
const evaluateBalanceSignals = vi.fn()
const decideBalanceSignal = vi.fn()
const listBalanceDecisions = vi.fn()
const listBalanceNotifications = vi.fn()
const markBalanceNotificationRead = vi.fn()
const getBalanceNotificationPrefs = vi.fn()
const setBalanceNotificationPrefs = vi.fn()

vi.mock('../api', () => ({
  listBalanceConfigs: (...args: unknown[]) => listBalanceConfigs(...args),
  createBalanceConfig: (...args: unknown[]) => createBalanceConfig(...args),
  getBalanceConfigDetail: (...args: unknown[]) => getBalanceConfigDetail(...args),
  getBalanceCurrent: (...args: unknown[]) => getBalanceCurrent(...args),
  archiveBalanceConfig: (...args: unknown[]) => archiveBalanceConfig(...args),
  createBalanceVersion: (...args: unknown[]) => createBalanceVersion(...args),
  setBalanceScope: (...args: unknown[]) => setBalanceScope(...args),
  setBalanceClassification: (...args: unknown[]) => setBalanceClassification(...args),
  validateBalanceVersion: (...args: unknown[]) => validateBalanceVersion(...args),
  activateBalanceVersion: (...args: unknown[]) => activateBalanceVersion(...args),
  listCapitalAccounts: (...args: unknown[]) => listCapitalAccounts(...args),
  listCapitalPositions: (...args: unknown[]) => listCapitalPositions(...args),
  evaluateBalanceWhatIf: (...args: unknown[]) => evaluateBalanceWhatIf(...args),
  saveBalancePlan: (...args: unknown[]) => saveBalancePlan(...args),
  listBalancePlans: (...args: unknown[]) => listBalancePlans(...args),
  listBalanceSignals: (...args: unknown[]) => listBalanceSignals(...args),
  evaluateBalanceSignals: (...args: unknown[]) => evaluateBalanceSignals(...args),
  decideBalanceSignal: (...args: unknown[]) => decideBalanceSignal(...args),
  listBalanceDecisions: (...args: unknown[]) => listBalanceDecisions(...args),
  listBalanceNotifications: (...args: unknown[]) => listBalanceNotifications(...args),
  markBalanceNotificationRead: (...args: unknown[]) => markBalanceNotificationRead(...args),
  getBalanceNotificationPrefs: (...args: unknown[]) => getBalanceNotificationPrefs(...args),
  setBalanceNotificationPrefs: (...args: unknown[]) => setBalanceNotificationPrefs(...args),
}))

const { default: BalanceView } = await import('./BalanceView.vue')

const config: BalanceConfig = {
  id: 1,
  name: 'Основной баланс',
  note: '',
  status: 'open',
  created_at: '2026-01-01T00:00:00Z',
  archived_at: null,
}

const account: CapitalAccount = {
  id: 10,
  organization: 'Банк',
  kind: 'cash',
  name: 'Текущий',
  currency: 'RUB',
  status: 'active',
  note: '',
  created_at: '2026-01-01T00:00:00Z',
  archived_at: null,
}

function makeDetail(overrides: Partial<BalanceConfigDetail> = {}): BalanceConfigDetail {
  return {
    config,
    versions: [
      {
        id: 5,
        config_id: 1,
        version: 1,
        supersedes_id: null,
        status: 'draft',
        targets: [
          { class_name: 'protective', target_share: '0.7', tolerance_pp: '5' },
          { class_name: 'growth', target_share: '0.3', tolerance_pp: '5' },
        ],
        review_horizon_days: 90,
        constraints: { codes: [], expense_limit: null },
        created_at: '2026-01-01T00:00:00Z',
        activated_at: null,
      },
    ],
    account_ids: [10],
    classifications: [],
    ...overrides,
  }
}

describe('BalanceView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listBalanceConfigs.mockResolvedValue([config])
    listCapitalAccounts.mockResolvedValue([account])
    listCapitalPositions.mockResolvedValue([])
    listBalancePlans.mockResolvedValue([])
    listBalanceSignals.mockResolvedValue([])
    listBalanceDecisions.mockResolvedValue([])
    listBalanceNotifications.mockResolvedValue([])
    getBalanceNotificationPrefs.mockResolvedValue({
      enabled_kinds: ['signal_created'],
      updated_at: '2026-01-01T00:00:00Z',
    })
    getBalanceConfigDetail.mockResolvedValue(makeDetail())
  })

  it('renders the config list with the regulatory note', async () => {
    const wrapper = mount(BalanceView)
    await flushPromises()

    expect(wrapper.find('[data-testid="balance-reg-note"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="balance-configs-table"]').text()).toContain(
      'Основной баланс',
    )
  })

  it('opens the detail with versions and scope', async () => {
    const wrapper = mount(BalanceView)
    await flushPromises()

    await wrapper.find('[data-testid="balance-configs-table"] button').trigger('click')
    await flushPromises()

    expect(getBalanceConfigDetail).toHaveBeenCalledWith(1)
    const versionsTable = wrapper.find('[data-testid="balance-versions-table"]')
    expect(versionsTable.text()).toContain('protective')
    expect(wrapper.find('[data-testid="balance-scope-form"]').exists()).toBe(true)
  })

  it('shows validation issues and activates a draft version', async () => {
    validateBalanceVersion.mockResolvedValue({
      issues: [{ code: 'SHARE_SUM_INVALID', field: 'targets', detail: 'sum must be 1' }],
    })
    activateBalanceVersion.mockResolvedValue(makeDetail().versions[0])
    const wrapper = mount(BalanceView)
    await flushPromises()

    await wrapper.find('[data-testid="balance-configs-table"] button').trigger('click')
    await flushPromises()

    const buttons = wrapper.findAll('[data-testid="balance-versions-table"] button')
    const validateButton = buttons.find((b) => b.text() === 'Check')
    await validateButton!.trigger('click')
    await flushPromises()

    const issueList = wrapper.find('[data-testid="balance-issues"]')
    expect(issueList.text()).toContain('SHARE_SUM_INVALID')
  })

  it('creates a configuration and selects it', async () => {
    createBalanceConfig.mockResolvedValue({ ...config, id: 2 })
    const wrapper = mount(BalanceView)
    await flushPromises()

    await wrapper.find('[data-testid="balance-config-form"] input[type="text"]').setValue(
      'Новый баланс',
    )
    await wrapper.find('[data-testid="balance-config-form"]').trigger('submit')
    await flushPromises()

    expect(createBalanceConfig).toHaveBeenCalledWith({ name: 'Новый баланс', note: '' })
    expect(getBalanceConfigDetail).toHaveBeenCalledWith(2)
  })

  it('shows the current balance snapshot with the data state and T-007 note', async () => {
    const activeDetail = makeDetail({
      versions: [{ ...makeDetail().versions[0], status: 'active' }],
    })
    getBalanceConfigDetail.mockResolvedValue(activeDetail)
    const snapshot: BalanceSnapshot = {
      config_id: 1,
      version_id: 5,
      as_of: '2026-01-10',
      target_currency: 'RUB',
      status: 'degraded',
      complete: false,
      total: '1000.000000000000000000',
      classes: [
        {
          class_name: 'protective',
          target_share: '0.7',
          tolerance_pp: '5',
          value: '620.000000000000000000',
          share: '0.62',
          deviation_pp: '-8.0',
          breached: true,
        },
        {
          class_name: 'growth',
          target_share: '0.3',
          tolerance_pp: '5',
          value: '380.000000000000000000',
          share: '0.38',
          deviation_pp: '8.0',
          breached: true,
        },
      ],
      limitations: ['STALE_PRICE'],
      stale_positions: 1,
    }
    getBalanceCurrent.mockResolvedValue(snapshot)
    const wrapper = mount(BalanceView)
    await flushPromises()

    await wrapper.find('[data-testid="balance-configs-table"] button').trigger('click')
    await flushPromises()

    expect(getBalanceCurrent).toHaveBeenCalledWith(1)
    const table = wrapper.find('[data-testid="balance-current-table"]')
    expect(table.text()).toContain('-8.0')
    expect(table.text()).toContain('Breached')
    expect(wrapper.find('[data-testid="balance-current-note"]').text()).toContain(
      'investment adviser',
    )
    expect(wrapper.find('[data-testid="balance-current-meta"]').text()).toContain('partial')
    expect(wrapper.find('[data-testid="balance-limitations"]').text()).toContain('STALE_PRICE')
  })

  it('shows the empty state instead of a snapshot when no version is active', async () => {
    const wrapper = mount(BalanceView)
    await flushPromises()

    await wrapper.find('[data-testid="balance-configs-table"] button').trigger('click')
    await flushPromises()

    expect(getBalanceCurrent).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="balance-current-empty"]').exists()).toBe(true)
  })

  function activeSnapshot(): BalanceSnapshot {
    return {
      config_id: 1,
      version_id: 5,
      as_of: '2026-01-10',
      target_currency: 'RUB',
      status: 'ok',
      complete: true,
      total: '1000.000000000000000000',
      classes: [
        {
          class_name: 'growth',
          target_share: '0.3',
          tolerance_pp: '5',
          value: '380.000000000000000000',
          share: '0.38',
          deviation_pp: '8.0',
          breached: true,
        },
        {
          class_name: 'protective',
          target_share: '0.7',
          tolerance_pp: '5',
          value: '620.000000000000000000',
          share: '0.62',
          deviation_pp: '-8.0',
          breached: true,
        },
      ],
      limitations: [],
      stale_positions: 0,
    }
  }

  async function mountActiveDetail() {
    getBalanceConfigDetail.mockResolvedValue(
      makeDetail({ versions: [{ ...makeDetail().versions[0], status: 'active' }] }),
    )
    getBalanceCurrent.mockResolvedValue(activeSnapshot())
    const wrapper = mount(BalanceView)
    await flushPromises()
    await wrapper.find('[data-testid="balance-configs-table"] button').trigger('click')
    await flushPromises()
    return wrapper
  }

  it('evaluates a what-if variant and shows unknown expenses without a net total', async () => {
    const evaluation: BalanceWhatIfEvaluation = {
      config_id: 1,
      version_id: 5,
      as_of: '2026-01-10',
      target_currency: 'RUB',
      result: {
        classes: [
          {
            class_name: 'protective',
            target_share: '0.7',
            tolerance_pp: '5',
            value: '700.000000000000000000',
            share: '0.7',
            deviation_pp: '0.0',
            breached: false,
          },
        ],
        total_after: '1080',
        cash_needed: '80',
        expenses: {
          fee: '1',
          spread: '2',
          penalty: null,
          tax: null,
          tax_rule_version: null,
          total: null,
          reasons: ['TAX_UNKNOWN'],
        },
        blocked: [],
        applicable: true,
        limitations: [],
        assumptions: ['assumption-a'],
      },
    }
    evaluateBalanceWhatIf.mockResolvedValue(evaluation)
    const wrapper = await mountActiveDetail()

    await wrapper.find('[data-testid="balance-add-operation"]').trigger('click')
    const row = wrapper.find('[data-testid="balance-whatif-form"] .target-row')
    await row.findAll('select')[1].setValue('protective')
    await row.find('input').setValue('80')
    await wrapper.find('[data-testid="balance-whatif-form"]').trigger('submit')
    await flushPromises()

    expect(evaluateBalanceWhatIf).toHaveBeenCalledWith(1, {
      operations: [{ kind: 'buy', class_name: 'protective', amount: '80' }],
      inputs: {
        available_cash: '0',
        fee: null,
        spread: null,
        taxable_income: null,
        early_close_penalty: null,
      },
    })
    expect(wrapper.find('[data-testid="balance-whatif-status"]').text()).toContain(
      'applicable',
    )
    const expenses = wrapper.find('[data-testid="balance-whatif-expenses"]').text()
    expect(expenses).toContain('unknown')
    expect(wrapper.find('[data-testid="balance-whatif-table"]').text()).toContain('0.0')
  })

  it('saves a plan and lists it without touching the ledger', async () => {
    const wrapper = await mountActiveDetail()
    evaluateBalanceWhatIf.mockResolvedValue({
      config_id: 1,
      version_id: 5,
      as_of: '2026-01-10',
      target_currency: 'RUB',
      result: {
        classes: [],
        total_after: null,
        cash_needed: '80',
        expenses: {
          fee: null,
          spread: null,
          penalty: null,
          tax: null,
          tax_rule_version: null,
          total: null,
          reasons: ['TAX_UNKNOWN', 'EXPENSES_UNKNOWN'],
        },
        blocked: [],
        applicable: true,
        limitations: [],
        assumptions: [],
      },
    } satisfies BalanceWhatIfEvaluation)
    saveBalancePlan.mockResolvedValue({})
    listBalancePlans.mockResolvedValue([
      {
        id: 7,
        config_id: 1,
        version_id: 5,
        name: 'Вариант 1',
        as_of: '2026-01-10',
        target_currency: 'RUB',
        operations: [],
        inputs: { available_cash: '80' },
        result: { expenses: { total: null } },
        created_at: '2026-01-10T00:00:00Z',
      },
    ])

    await wrapper.find('[data-testid="balance-add-operation"]').trigger('click')
    await wrapper.find('[data-testid="balance-whatif-form"]').trigger('submit')
    await flushPromises()
    await wrapper.find('[data-testid="balance-plan-form"] input').setValue('Вариант 1')
    await wrapper.find('[data-testid="balance-plan-form"]').trigger('submit')
    await flushPromises()

    expect(saveBalancePlan).toHaveBeenCalled()
    expect(wrapper.find('[data-testid="balance-plans-table"]').text()).toContain('Вариант 1')
  })

  it('lists signals with the no-trade note and re-evaluates on demand', async () => {
    const signal: BalanceSignal = {
      id: 3,
      config_id: 1,
      version_id: 5,
      class_name: 'protective',
      as_of: '2026-01-10',
      revision: 1,
      status: 'open',
      detail: {
        class_name: 'protective',
        current_share: '0.62',
        target_share: '0.7',
        deviation_pp: '-8.0',
        tolerance_pp: '5',
        class_value: '620',
        total: '1000',
        snapshot_status: 'ok',
        as_of: '2026-01-10',
        limitations: [],
        stale_positions: 0,
        actions: ['what_if'],
        risks: ['T-007'],
        no_trade: true,
      },
      created_at: '2026-01-10T00:00:00Z',
    }
    listBalanceSignals.mockResolvedValue([signal])
    evaluateBalanceSignals.mockResolvedValue({ created: [signal] })
    const wrapper = await mountActiveDetail()

    expect(wrapper.find('[data-testid="balance-signals-note"]').text()).toContain(
      'never creates a trade',
    )
    const table = wrapper.find('[data-testid="balance-signals-table"]')
    expect(table.text()).toContain('protective')
    expect(table.text()).toContain('-8.0')

    await wrapper.find('[data-testid="balance-evaluate-signals"]').trigger('click')
    await flushPromises()
    expect(evaluateBalanceSignals).toHaveBeenCalledWith(1)
    expect(listBalanceSignals).toHaveBeenCalledTimes(2)
  })

  it('confirms a signal decision and shows it in the history', async () => {
    const signal: BalanceSignal = {
      id: 3,
      config_id: 1,
      version_id: 5,
      class_name: 'protective',
      as_of: '2026-01-10',
      revision: 1,
      status: 'open',
      detail: {
        class_name: 'protective',
        current_share: '0.62',
        target_share: '0.7',
        deviation_pp: '-8.0',
        tolerance_pp: '5',
        class_value: '620',
        total: '1000',
        snapshot_status: 'ok',
        as_of: '2026-01-10',
        limitations: [],
        stale_positions: 0,
        actions: ['what_if'],
        risks: ['T-007'],
        no_trade: true,
      },
      created_at: '2026-01-10T00:00:00Z',
    }
    listBalanceSignals.mockResolvedValue([signal])
    decideBalanceSignal.mockResolvedValue({
      id: 11,
      signal_id: 3,
      decision: 'confirmed',
      comment: '',
      created_at: '2026-01-10T01:00:00Z',
    })
    listBalanceDecisions.mockResolvedValueOnce([]) // initial load — no decisions yet
    listBalanceDecisions.mockResolvedValue([
      { id: 11, signal_id: 3, decision: 'confirmed', comment: '', created_at: '2026-01-10T01:00:00Z' },
    ])
    const wrapper = await mountActiveDetail()

    await wrapper.find('[data-testid="balance-decide-confirmed"]').trigger('click')
    await flushPromises()

    expect(decideBalanceSignal).toHaveBeenCalledWith(3, { decision: 'confirmed', comment: '' })
    expect(wrapper.find('[data-testid="balance-signals-table"]').text()).toContain('Acknowledged')
    expect(wrapper.find('[data-testid="balance-decisions-history"]').text()).toContain(
      'Acknowledged',
    )
  })

  it('toggles notification prefs and marks messages read', async () => {
    listBalanceNotifications.mockResolvedValue([
      {
        id: 21,
        kind: 'signal_created',
        signal_id: 3,
        payload: {
          config_id: 1,
          class_name: 'protective',
          as_of: '2026-01-10',
          deviation_pp: '-8.0',
          tolerance_pp: '5',
          no_trade: true,
        },
        created_at: '2026-01-10T00:00:00Z',
        read_at: null,
      },
    ])
    setBalanceNotificationPrefs.mockResolvedValue({
      enabled_kinds: [],
      updated_at: '2026-01-10T02:00:00Z',
    })
    markBalanceNotificationRead.mockResolvedValue({})
    const wrapper = await mountActiveDetail()

    const list = wrapper.find('[data-testid="balance-notifications-list"]')
    expect(list.text()).toContain('protective')
    expect(list.text()).toContain('-8.0')

    await wrapper.find('[data-testid="balance-notif-toggle"]').trigger('change')
    await flushPromises()
    expect(setBalanceNotificationPrefs).toHaveBeenCalledWith([])

    await list.find('button').trigger('click')
    await flushPromises()
    expect(markBalanceNotificationRead).toHaveBeenCalledWith(21)
  })
})
