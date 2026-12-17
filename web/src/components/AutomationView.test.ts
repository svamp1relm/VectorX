import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  AutomationCommandResult,
  AutomationConfig,
  AutomationEvent,
  AutomationOrder,
  AutomationReadiness,
  ResearchMarketDataSnapshot,
  ResearchStrategySelection,
} from '../types'

const getAutomationReadiness = vi.fn()
const listAutomationConfigs = vi.fn()
const createAutomationConfig = vi.fn()
const activateAutomationConfig = vi.fn()
const pauseAutomationConfig = vi.fn()
const resumeAutomationConfig = vi.fn()
const stopAutomationConfig = vi.fn()
const setAutomationGlobalStop = vi.fn()
const listAutomationOrders = vi.fn()
const submitAutomationCommand = vi.fn()
const reconcileAutomationOrder = vi.fn()
const cancelAutomationOrder = vi.fn()
const listAutomationJournal = vi.fn()
const listResearchMarketData = vi.fn()
const getLatestResearchStrategySelection = vi.fn()

vi.mock('../api', () => ({
  getAutomationReadiness: (...args: unknown[]) => getAutomationReadiness(...args),
  listAutomationConfigs: (...args: unknown[]) => listAutomationConfigs(...args),
  createAutomationConfig: (...args: unknown[]) => createAutomationConfig(...args),
  activateAutomationConfig: (...args: unknown[]) => activateAutomationConfig(...args),
  pauseAutomationConfig: (...args: unknown[]) => pauseAutomationConfig(...args),
  resumeAutomationConfig: (...args: unknown[]) => resumeAutomationConfig(...args),
  stopAutomationConfig: (...args: unknown[]) => stopAutomationConfig(...args),
  setAutomationGlobalStop: (...args: unknown[]) => setAutomationGlobalStop(...args),
  listAutomationOrders: (...args: unknown[]) => listAutomationOrders(...args),
  submitAutomationCommand: (...args: unknown[]) => submitAutomationCommand(...args),
  reconcileAutomationOrder: (...args: unknown[]) => reconcileAutomationOrder(...args),
  cancelAutomationOrder: (...args: unknown[]) => cancelAutomationOrder(...args),
  listAutomationJournal: (...args: unknown[]) => listAutomationJournal(...args),
  listResearchMarketData: (...args: unknown[]) => listResearchMarketData(...args),
  getLatestResearchStrategySelection: (...args: unknown[]) =>
    getLatestResearchStrategySelection(...args),
}))

const { default: AutomationView } = await import('./AutomationView.vue')

const readiness: AutomationReadiness = {
  provider: 'sandbox',
  sandbox_available: true,
  production_available: false,
  global_stop_active: false,
  gates: [
    { kind: 'product', status: 'approved', detail: 'Sandbox approved.' },
    { kind: 'security', status: 'sandbox_only', detail: 'Review pending.' },
  ],
  risks: ['No real orders'],
  note: 'Sandbox only: no real order.',
}

const snapshot: ResearchMarketDataSnapshot = {
  id: 11,
  symbol: 'BTCUSDT',
  timeframe: '1h',
  market: 'crypto',
  source_code: 'SRC-010',
  calendar_id: '24x7',
  content_hash: 'a'.repeat(64),
  as_of: '2026-12-16T00:00:00Z',
  created_at: '2026-12-16T00:00:00Z',
  candle_count: 5,
  start: '2024-01-01T00:00:00Z',
  end: '2024-01-01T04:00:00Z',
  note: '',
}

const selection: ResearchStrategySelection = {
  id: 1,
  strategy_type: 'moving_average_crossover',
  strategy_version: 1,
  selected_at: '2026-12-16T00:00:00Z',
  automation_authorized: false,
  note: '',
}

const config: AutomationConfig = {
  id: 21,
  name: 'Sandbox MA',
  provider: 'sandbox',
  account_ref: 'sandbox:local',
  status: 'draft',
  strategy_type: 'moving_average_crossover',
  strategy_version: 1,
  strategy: {
    type: 'moving_average_crossover',
    version: 1,
    fast_period: 2,
    slow_period: 3,
    stop_loss_pct: 0.01,
  },
  snapshot_id: 11,
  allowed_symbols: ['BTCUSDT'],
  limits: {
    order_quantity: '2',
    max_order_notional: '1000',
    daily_notional_limit: '1000',
    gross_exposure_limit: '1000',
    daily_order_limit: 3,
    max_data_age_minutes: 60,
  },
  created_at: '2026-12-16T00:00:00Z',
  activated_at: null,
  stopped_at: null,
  sandbox_only: true,
  real_orders_enabled: false,
}

const order: AutomationOrder = {
  id: 31,
  config_id: 21,
  idempotency_key: 'stable',
  signal_id: 'signal',
  symbol: 'BTCUSDT',
  side: 'buy',
  quantity: '2',
  price: '110',
  notional: '220',
  status: 'filled',
  external_order_id: 'sandbox:stable',
  filled_quantity: '2',
  average_price: '110',
  signal: {
    signal_id: 'signal',
    config_id: 21,
    strategy_type: 'moving_average_crossover',
    strategy_version: 1,
    symbol: 'BTCUSDT',
    side: 'buy',
    signal_timestamp: '2024-01-01T03:00:00Z',
    execution_timestamp: '2024-01-01T04:00:00Z',
    execution_price: '110',
    source_data_version: snapshot.content_hash,
    reason: 'fixture',
  },
  created_at: '2026-12-16T00:00:00Z',
  updated_at: '2026-12-16T00:00:00Z',
  reconciled_at: null,
  sandbox_only: true,
}

const commandResult: AutomationCommandResult = {
  config,
  signal: order.signal,
  order,
  command_created: true,
  reason: 'sandbox command submitted',
}

const journal: AutomationEvent[] = [
  {
    id: 1,
    config_id: 21,
    order_id: null,
    kind: 'config_created',
    payload: {},
    created_at: '2026-12-16T00:00:00Z',
  },
]

describe('AutomationView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getAutomationReadiness.mockResolvedValue(readiness)
    listResearchMarketData.mockResolvedValue([snapshot])
    getLatestResearchStrategySelection.mockResolvedValue(selection)
    listAutomationConfigs.mockResolvedValue([])
    listAutomationOrders.mockResolvedValue([])
    listAutomationJournal.mockResolvedValue([])
  })

  it('renders the sandbox boundary and gate statuses', async () => {
    const wrapper = mount(AutomationView)
    await flushPromises()

    expect(wrapper.find('[data-testid="automation-view"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('Sandbox only — no real orders')
    const rows = wrapper.find('[data-testid="automation-gates-table"]').findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[1].text()).toContain('Review pending')
    expect(wrapper.find('[data-testid="automation-risks"]').text()).toContain('No real orders')
  })

  it('creates a draft with explicit snapshot and strategy version', async () => {
    createAutomationConfig.mockResolvedValue(config)
    const wrapper = mount(AutomationView)
    await flushPromises()

    await wrapper.find('[data-testid="automation-config-name"]').setValue('Sandbox MA')
    await wrapper.find('[data-testid="automation-config-form"]').trigger('submit')
    await flushPromises()

    expect(createAutomationConfig).toHaveBeenCalledWith({
      name: 'Sandbox MA',
      provider: 'sandbox',
      account_ref: 'sandbox:local',
      strategy: {
        type: 'moving_average_crossover',
        version: 1,
        fast_period: 2,
        slow_period: 3,
        stop_loss_pct: 0.01,
      },
      snapshot_id: 11,
      allowed_symbols: ['BTCUSDT'],
      order_quantity: '1',
      max_order_notional: '1000',
      daily_notional_limit: '1000',
      gross_exposure_limit: '1000',
      daily_order_limit: 3,
      max_data_age_minutes: 60,
    })
    expect(wrapper.text()).toContain('Sandbox configuration created as a draft.')
    expect(wrapper.find('[data-testid="automation-config-table"]').text()).toContain('Sandbox MA')
  })

  it('requires explicit confirmation before activation', async () => {
    listAutomationConfigs.mockResolvedValue([config])
    const wrapper = mount(AutomationView)
    await flushPromises()

    await wrapper.find('[data-testid="automation-activation-form"]').trigger('submit')
    await flushPromises()

    expect(activateAutomationConfig).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Confirm explicit sandbox activation first')

    await wrapper.find('[data-testid="automation-activation-confirm"]').setValue(true)
    activateAutomationConfig.mockResolvedValue({ ...config, status: 'active' })
    await wrapper.find('[data-testid="automation-activation-form"]').trigger('submit')
    await flushPromises()

    expect(activateAutomationConfig).toHaveBeenCalledWith(21)
    expect(wrapper.find('[data-testid="automation-selected-meta"]').text()).toContain('Active')
  })

  it('submits the backend command and renders the sandbox order state', async () => {
    listAutomationConfigs.mockResolvedValue([{ ...config, status: 'active' }])
    submitAutomationCommand.mockResolvedValue(commandResult)
    cancelAutomationOrder.mockResolvedValue({ ...order, status: 'canceled' })
    listAutomationOrders.mockResolvedValue([order])
    listAutomationJournal.mockResolvedValue(journal)
    const wrapper = mount(AutomationView)
    await flushPromises()

    await wrapper.find('[data-testid="automation-idempotency-key"]').setValue('stable')
    await wrapper.find('[data-testid="automation-command-form"]').trigger('submit')
    await flushPromises()

    expect(submitAutomationCommand).toHaveBeenCalledWith(21, 'stable')
    expect(wrapper.find('[data-testid="automation-command-result"]').text()).toContain('filled')
    expect(wrapper.find('[data-testid="automation-orders-table"]').text()).toContain(
      'sandbox:stable',
    )
    expect(wrapper.find('[data-testid="automation-journal-table"]').text()).toContain(
      'config_created',
    )

    await wrapper
      .find('[data-testid="automation-orders-table"]')
      .findAll('button')[1]
      .trigger('click')
    await flushPromises()

    expect(cancelAutomationOrder).toHaveBeenCalledWith(31)
    expect(wrapper.find('[data-testid="automation-orders-table"]').text()).toContain('Canceled')
  })

  it('supports a personal stop and an explicit global stop', async () => {
    listAutomationConfigs.mockResolvedValue([{ ...config, status: 'active' }])
    stopAutomationConfig.mockResolvedValue({ ...config, status: 'stopped' })
    setAutomationGlobalStop.mockResolvedValue({
      active: true,
      changed: true,
      new_commands_blocked: true,
      note: '',
    })
    const wrapper = mount(AutomationView)
    await flushPromises()

    await wrapper.find('[data-testid="automation-config-actions"]').findAll('button')[2].trigger('click')
    await flushPromises()
    expect(stopAutomationConfig).toHaveBeenCalledWith(21)
    expect(wrapper.find('[data-testid="automation-selected-meta"]').text()).toContain('Stopped')

    await wrapper.find('[data-testid="automation-global-stop-form"]').trigger('submit')
    await flushPromises()
    expect(setAutomationGlobalStop).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Confirm the global stop first')

    await wrapper.find('[data-testid="automation-global-stop-confirm"]').setValue(true)
    await wrapper.find('[data-testid="automation-global-stop-form"]').trigger('submit')
    await flushPromises()
    expect(setAutomationGlobalStop).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Global stop is active: new commands are blocked.')
  })
})
