import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type { ExperimentSummaryItem } from '../types'

const listExperiments = vi.fn()
vi.mock('../api', () => ({ listExperiments: (...args: unknown[]) => listExperiments(...args) }))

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
    vi.clearAllMocks()
    usePreferences().setLocale('en')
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

    await wrapper.get('button').trigger('click')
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
