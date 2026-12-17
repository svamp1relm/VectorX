import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type { ExperimentDetail, ResearchStrategySelection } from '../types'

const listResearchMarkets = vi.fn()
const listResearchStrategies = vi.fn()
const listResearchMarketData = vi.fn()
const getLatestResearchStrategySelection = vi.fn()
const createResearchMarketData = vi.fn()
const createExperiment = vi.fn()
const selectResearchStrategyVersion = vi.fn()

vi.mock('../api', () => ({
  listResearchMarkets: (...args: unknown[]) => listResearchMarkets(...args),
  listResearchStrategies: (...args: unknown[]) => listResearchStrategies(...args),
  listResearchMarketData: (...args: unknown[]) => listResearchMarketData(...args),
  getLatestResearchStrategySelection: (...args: unknown[]) =>
    getLatestResearchStrategySelection(...args),
  createResearchMarketData: (...args: unknown[]) => createResearchMarketData(...args),
  createExperiment: (...args: unknown[]) => createExperiment(...args),
  selectResearchStrategyVersion: (...args: unknown[]) =>
    selectResearchStrategyVersion(...args),
}))

const { default: ResearchWorkspace } = await import('./ResearchWorkspace.vue')

const strategies = [
  {
    strategy_type: 'moving_average_crossover',
    version: 1,
    title: 'Moving Average Crossover',
    logic: 'Fast MA crosses slow MA.',
    parameters: ['fast_period', 'slow_period', 'stop_loss_pct'],
    restrictions: ['slow_period > fast_period'],
    supported_markets: ['equities', 'crypto'],
    costs: 'Explicit portfolio inputs.',
    benchmark: false,
    risks: ['Historical result only'],
  },
]

const snapshot = {
  id: 12,
  symbol: 'BTCUSDT',
  timeframe: '1h',
  market: 'crypto' as const,
  source_code: 'SRC-010',
  calendar_id: '24x7',
  content_hash: 'a'.repeat(64),
  as_of: '2026-12-01T00:00:00Z',
  created_at: '2026-12-01T00:00:00Z',
  candle_count: 3,
  start: '2026-11-01T00:00:00Z',
  end: '2026-11-01T02:00:00Z',
  note: '',
}

const selection: ResearchStrategySelection = {
  id: 4,
  strategy_type: 'moving_average_crossover',
  strategy_version: 1,
  selected_at: '2026-12-15T00:00:00Z',
  automation_authorized: false,
  note: 'Selection is a research preference only.',
}

describe('ResearchWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    usePreferences().setLocale('en')
    listResearchMarkets.mockResolvedValue([
      {
        market: 'crypto',
        calendar_ids: ['24x7', 'user-managed'],
        source_codes: ['SRC-010', 'SRC-011'],
        experimental: true,
        risks: ['Experimental crypto contour'],
      },
      {
        market: 'equities',
        calendar_ids: ['MOEX', 'user-managed'],
        source_codes: ['SRC-010', 'SRC-011'],
        experimental: false,
        risks: ['Calendar must be confirmed'],
      },
    ])
    listResearchStrategies.mockResolvedValue({ catalog_version: 1, strategies })
    listResearchMarketData.mockResolvedValue([snapshot])
    getLatestResearchStrategySelection.mockResolvedValue(null)
  })

  it('renders the non-forecast warning and strategy catalog', async () => {
    const wrapper = mount(ResearchWorkspace)
    await flushPromises()

    expect(wrapper.get('[data-testid="research-workspace"]').text()).toContain(
      'not a forecast or promise',
    )
    expect(wrapper.get('[data-testid="research-strategy-table"]').text()).toContain(
      'Moving Average Crossover',
    )
    expect(wrapper.get('[data-testid="research-snapshot-table"]').text()).toContain(
      'BTCUSDT',
    )
  })

  it('creates a historical experiment from an explicit snapshot and strategy version', async () => {
    createExperiment.mockResolvedValue({ id: 55 } as ExperimentDetail)
    const wrapper = mount(ResearchWorkspace)
    await flushPromises()

    await wrapper.get('[data-testid="experiment-name"]').setValue('snapshot study')
    await wrapper.get('[data-testid="research-run"]').trigger('click')
    await flushPromises()

    expect(createExperiment).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'historical_backtest',
        data: expect.objectContaining({
          source: 'snapshot',
          snapshot_id: 12,
          symbol: 'BTCUSDT',
          timeframe: '1h',
        }),
        strategy: expect.objectContaining({
          type: 'moving_average_crossover',
          version: 1,
        }),
      }),
    )
    expect(wrapper.emitted('select')).toEqual([[55]])
  })

  it('imports market data with explicit source and calendar metadata', async () => {
    createResearchMarketData.mockResolvedValue(snapshot)
    listResearchMarketData.mockResolvedValue([])
    const wrapper = mount(ResearchWorkspace)
    await flushPromises()

    await wrapper.get('[data-testid="research-as-of"]').setValue('2026-12-01T10:00')
    await wrapper
      .get('[data-testid="research-market-content"]')
      .setValue('timestamp,open,high,low,close,volume\n2026-11-01T00:00:00+00:00,1,2,1,2,3\n')
    await wrapper.get('[data-testid="market-data-form"]').trigger('submit')
    await flushPromises()

    expect(createResearchMarketData).toHaveBeenCalledWith(
      expect.objectContaining({
        market: 'crypto',
        source_code: 'SRC-010',
        calendar_id: '24x7',
        symbol: 'BTCUSDT',
        timeframe: '1h',
      }),
    )
    expect(wrapper.get('[data-testid="research-status"]').text()).toContain(
      'Snapshot imported.',
    )
  })

  it('requires explicit confirmation before selecting a strategy version', async () => {
    const wrapper = mount(ResearchWorkspace)
    await flushPromises()

    await wrapper.get('[data-testid="strategy-selection-form"]').trigger('submit')
    await flushPromises()
    expect(selectResearchStrategyVersion).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="research-error"]').text()).toContain(
      'Confirm the exact strategy version',
    )

    selectResearchStrategyVersion.mockResolvedValue(selection)
    await wrapper.get('[data-testid="strategy-selection-confirm"]').setValue(true)
    await wrapper.get('[data-testid="strategy-selection-form"]').trigger('submit')
    await flushPromises()

    expect(selectResearchStrategyVersion).toHaveBeenCalledWith({
      strategy_type: 'moving_average_crossover',
      strategy_version: 1,
      confirm: true,
    })
    expect(wrapper.get('[data-testid="strategy-selection-note"]').text()).toContain(
      'automation is not authorized',
    )
  })
})
