import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type { ExperimentSummaryItem } from '../types'

const listExperiments = vi.fn()
const createExperiment = vi.fn()
const listResearchMarkets = vi.fn()
const listResearchStrategies = vi.fn()
const listResearchMarketData = vi.fn()
const getLatestResearchStrategySelection = vi.fn()

vi.mock('../api', () => ({
  listExperiments: (...args: unknown[]) => listExperiments(...args),
  createExperiment: (...args: unknown[]) => createExperiment(...args),
  listResearchMarkets: (...args: unknown[]) => listResearchMarkets(...args),
  listResearchStrategies: (...args: unknown[]) => listResearchStrategies(...args),
  listResearchMarketData: (...args: unknown[]) => listResearchMarketData(...args),
  getLatestResearchStrategySelection: (...args: unknown[]) =>
    getLatestResearchStrategySelection(...args),
}))

const { default: ExperimentsList } = await import('./ExperimentsList.vue')

const items: ExperimentSummaryItem[] = [
  {
    id: 1,
    name: 'baseline_expectancy',
    spec_type: 'monte_carlo',
    seed: 42,
    runs: 100,
    status: 'completed',
    created_at: '2026-09-22T00:00:00Z',
    experiment_version: 1,
    code_version: 'unknown',
    mean_total_return: 0.3,
    median_total_return: 0.28,
    stdev_total_return: 0.1,
    mean_cagr: null,
    mean_monthly_return_equivalent: null,
    p_negative: 0.0,
    p_ruined: 0.0,
  },
]

describe('ExperimentsList', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    usePreferences().setLocale('en')
    listResearchMarkets.mockResolvedValue([])
    listResearchStrategies.mockResolvedValue({ catalog_version: 1, strategies: [] })
    listResearchMarketData.mockResolvedValue([])
    getLatestResearchStrategySelection.mockResolvedValue(null)
  })

  it('fetches experiments and renders their type and formatted key metrics', async () => {
    listExperiments.mockResolvedValueOnce(items)

    const wrapper = mount(ExperimentsList)
    await flushPromises()

    expect(listExperiments).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('baseline_expectancy')
    expect(wrapper.text()).toContain('Monte Carlo')
    expect(wrapper.text()).toContain('30%')
    expect(wrapper.text()).toContain('100')
    expect(wrapper.text()).not.toContain('Seed42')
  })

  it('uses a native button to emit select with the experiment id', async () => {
    listExperiments.mockResolvedValueOnce(items)

    const wrapper = mount(ExperimentsList)
    await flushPromises()
    const openButton = wrapper.get('[data-testid="experiment-row-1"]')
    expect(openButton.element.tagName).toBe('BUTTON')
    await openButton.trigger('click')

    expect(wrapper.emitted('select')).toEqual([[1]])
  })

  it('forwards a newly created research experiment to the app', async () => {
    listExperiments.mockResolvedValueOnce(items)
    listResearchMarketData.mockResolvedValueOnce([
      {
        id: 12,
        symbol: 'BTCUSDT',
        timeframe: '1h',
        market: 'crypto',
        source_code: 'SRC-010',
        calendar_id: '24x7',
        content_hash: 'a'.repeat(64),
        as_of: '2026-12-01T00:00:00Z',
        created_at: '2026-12-01T00:00:00Z',
        candle_count: 3,
        start: '2026-11-01T00:00:00Z',
        end: '2026-11-01T02:00:00Z',
        note: '',
      },
    ])
    createExperiment.mockResolvedValueOnce({ id: 77 })
    const wrapper = mount(ExperimentsList)
    await flushPromises()

    await wrapper.get('[data-testid="experiment-name"]').setValue('new study')
    await wrapper.get('[data-testid="experiment-form"]').trigger('submit')
    await flushPromises()

    expect(wrapper.emitted('select')).toEqual([[77]])
  })

  it('shows a getting-started state with real next steps', async () => {
    listExperiments.mockResolvedValueOnce([])

    const wrapper = mount(ExperimentsList)
    await flushPromises()

    expect(wrapper.text()).toContain('Start with a research example')
    expect(wrapper.text()).toContain('./scripts/seed_demo.sh')
    expect(wrapper.text()).toContain('vectorx run')
  })

  it('allows a failed list request to be retried', async () => {
    listExperiments.mockRejectedValueOnce(new Error('API unavailable')).mockResolvedValueOnce(items)

    const wrapper = mount(ExperimentsList)
    await flushPromises()
    expect(wrapper.text()).toContain('API unavailable')

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()

    expect(listExperiments).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('baseline_expectancy')
  })
})


describe('ExperimentsList time-based returns', () => {
  it('uses CAGR instead of an unlabeled total return when it is available', async () => {
    usePreferences().setLocale('en')
    listExperiments.mockResolvedValueOnce([
      {
        ...items[0],
        spec_type: 'historical_backtest' as const,
        mean_cagr: 0.05,
        mean_monthly_return_equivalent: 0.004,
      },
    ])

    const wrapper = mount(ExperimentsList)
    await flushPromises()

    expect(wrapper.text()).toContain('Mean annual return (CAGR)')
    expect(wrapper.text()).toContain('5%')
    expect(wrapper.text()).not.toContain('30%')
  })
})
