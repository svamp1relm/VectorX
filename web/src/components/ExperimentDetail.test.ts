import { flushPromises, shallowMount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreferences } from '../preferences'
import type { EquityPoint, ExperimentDetail as ExperimentDetailType, RunResult } from '../types'

const getExperiment = vi.fn()
const getResults = vi.fn()
const getEquity = vi.fn()
const getAnalysis = vi.fn()
vi.mock('../api', () => ({
  getExperiment: (...args: unknown[]) => getExperiment(...args),
  getResults: (...args: unknown[]) => getResults(...args),
  getEquity: (...args: unknown[]) => getEquity(...args),
  getAnalysis: (...args: unknown[]) => getAnalysis(...args),
  exportUrl: (id: number, format: string) => `http://example.com/experiments/${id}/export?format=${format}`,
}))

const { default: ExperimentDetail } = await import('./ExperimentDetail.vue')

const detail: ExperimentDetailType = {
  id: 1,
  name: 'baseline_expectancy',
  seed: 42,
  runs: 2,
  status: 'completed',
  created_at: '2026-09-22T00:00:00Z',
  duration: 0.01,
  experiment_version: 1,
  code_version: 'unknown',
  data_version: null,
  spec: {
    type: 'monte_carlo',
    name: 'baseline_expectancy',
    seed: 42,
    runs: 2,
    horizon_months: null,
    model: {
      p_win: 0.55,
      win_r: 2.0,
      loss_r: -1.0,
      n_trades: 20,
      risk_unit_fraction: 0.01,
    },
    portfolio: { initial_capital: 10_000, risk_per_trade: 0.01, commission: 0, slippage: 0 },
    storage: { store_trades: false },
  },
  summary: {
    runs: 2,
    mean_total_return: 0.2,
    median_total_return: 0.2,
    stdev_total_return: 0.05,
    mean_cagr: null,
    median_cagr: null,
    stdev_cagr: null,
    mean_monthly_return_equivalent: null,
    median_monthly_return_equivalent: null,
    stdev_monthly_return_equivalent: null,
    p_negative: 0.0,
    p_ruined: 0.0,
    total_return_histogram: { edges: [0, 1], counts: [2] },
    r_multiple_histogram: { edges: [-1, 2], counts: [1, 1] },
    expectancy: null,
  },
}

const historicalDetail: ExperimentDetailType = {
  ...detail,
  name: 'ma_crossover_btc_1h',
  spec: {
    type: 'historical_backtest',
    name: 'ma_crossover_btc_1h',
    seed: 0,
    runs: 1,
    data: { source: 'csv', path: 'data.csv', symbol: 'BTCUSDT', timeframe: '1h', snapshot_id: null },
    strategy: {
      type: 'moving_average_crossover',
      version: 1,
      fast_period: 10,
      slow_period: 30,
      stop_loss_pct: 0.01,
    },
    portfolio: { initial_capital: 10_000, risk_per_trade: 0.01, commission: 0, slippage: 0 },
    storage: { store_trades: false },
  },
}

const results: RunResult[] = [
  {
    run_index: 0,
    derived_seed: 1,
    metrics: {
      trades: 20,
      wins: 11,
      losses: 9,
      win_rate: 0.55,
      avg_win: 2,
      avg_loss: -1,
      expectancy_theoretical: 0.65,
      expectancy_sample: 0.6,
      total_return: 0.2,
      period_start: null,
      period_end: null,
      period_years: null,
      cagr: null,
      monthly_return_equivalent: null,
      avg_trade: 5,
      variance: 2,
      stdev: 1.4,
      max_drawdown: 0.03,
      profit_factor: 2.2,
      ruined: false,
    },
  },
]

const equity: EquityPoint[] = [{ index: 0, equity: 10_000, drawdown: 0 }]

describe('ExperimentDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    usePreferences().setLocale('en')
  })

  it('loads all result views and renders context, formatted parameters and summary', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    expect(getExperiment).toHaveBeenCalledWith(1)
    expect(getResults).toHaveBeenCalledWith(1)
    expect(getEquity).toHaveBeenCalledWith(1)
    expect(wrapper.text()).toContain('baseline_expectancy')
    expect(wrapper.text()).toContain('55%')
    expect(wrapper.text()).toContain('10,000')
    expect(wrapper.text()).toContain('Run 0 final capital')
    expect(wrapper.text()).toContain('Total trades')
    const tradesMetric = wrapper.findAllComponents({ name: 'MetricCard' }).find(
      (metric) => metric.props('label') === 'Total trades',
    )
    expect(tradesMetric?.props('value')).toBe('20')
  })

  it('passes the equity curve and histograms down to the chart components', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    const equityChart = wrapper.findComponent({ name: 'EquityChart' })
    expect(equityChart.props('points')).toEqual(equity)
    const histogramCharts = wrapper.findAllComponents({ name: 'HistogramChart' })
    expect(histogramCharts).toHaveLength(2)
  })

  it('emits back when the back button is clicked', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()
    await wrapper.find('[data-testid="back-button"]').trigger('click')

    expect(wrapper.emitted('back')).toBeTruthy()
  })

  it('opens contextual checks with the experiment name', async () => {
    getExperiment.mockResolvedValueOnce(historicalDetail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 2 } })
    await flushPromises()
    await wrapper.get('[data-testid="open-oos"]').trigger('click')
    await wrapper.get('[data-testid="open-robustness"]').trigger('click')

    expect(wrapper.emitted('open-check')).toEqual([
      ['oos', 'ma_crossover_btc_1h'],
      ['robustness', 'ma_crossover_btc_1h'],
    ])
  })

  it('shows an error message and retry action when loading fails', async () => {
    getExperiment.mockRejectedValueOnce(new Error('boom'))
    getResults.mockResolvedValueOnce([])
    getEquity.mockResolvedValueOnce([])

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    expect(wrapper.text()).toContain('boom')
    expect(wrapper.text()).toContain('Try again')
  })

  it('renders the analysis section when the analysis endpoint resolves', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)
    getAnalysis.mockResolvedValueOnce({
      analysis_version: 1,
      confidence_interval: { point_estimate: 0.6, lower: 0.2, upper: 1.0, confidence: 0.95, n_resamples: 2000 },
      risk_adjusted: { sharpe: 0.5, sortino: 0.7, calmar: 2.0 },
      significance_vs_zero: {
        ci: { point_estimate: 0.6, lower: 0.2, upper: 1.0, confidence: 0.95, n_resamples: 2000 },
        significant: true,
      },
    })

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    const analysisSection = wrapper.find('[data-testid="analysis-section"]')
    expect(analysisSection.exists()).toBe(true)
    expect(analysisSection.text()).toContain('0.6 R')
    expect(analysisSection.text()).toContain('Yes')
  })

  it('omits the analysis section when the analysis endpoint is unavailable', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)
    getAnalysis.mockRejectedValueOnce(new Error('store_trades=false'))

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    expect(wrapper.find('[data-testid="analysis-section"]').exists()).toBe(false)
  })

  it('renders a historical backtest with context and a plain-language run explanation', async () => {
    const historicalResults: RunResult[] = [
      { ...results[0], metrics: { ...results[0].metrics, expectancy_theoretical: null } },
    ]
    getExperiment.mockResolvedValueOnce(historicalDetail)
    getResults.mockResolvedValueOnce(historicalResults)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 2 } })
    await flushPromises()

    expect(wrapper.text()).toContain('ma_crossover_btc_1h')
    expect(wrapper.text()).toContain('Historical backtest')
    expect(wrapper.text()).toContain('BTCUSDT')
    expect(wrapper.text()).toContain('moving_average_crossover')
    expect(wrapper.find('[data-testid="historical-run-note"]').text()).toContain(
      'one deterministic run',
    )
  })

  it('explains a valid historical result with zero trades', async () => {
    const emptyResults: RunResult[] = [
      {
        ...results[0],
        metrics: {
          ...results[0].metrics,
          trades: 0,
          wins: 0,
          losses: 0,
          win_rate: null,
          expectancy_sample: null,
          total_return: 0,
          max_drawdown: 0,
          profit_factor: null,
        },
      },
    ]
    getExperiment.mockResolvedValueOnce(historicalDetail)
    getResults.mockResolvedValueOnce(emptyResults)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 2 } })
    await flushPromises()

    const note = wrapper.find('[data-testid="no-trades-note"]')
    expect(note.exists()).toBe(true)
    expect(note.attributes('text')).toContain('trade-derived metrics are unavailable')
    const tradesMetric = wrapper.findAllComponents({ name: 'MetricCard' }).find(
      (metric) => metric.props('label') === 'Total trades',
    )
    expect(tradesMetric?.props('value')).toBe('0')
  })

  it('surfaces required request failures instead of showing empty results', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockRejectedValueOnce(new Error('results failed'))
    getEquity.mockRejectedValueOnce(new Error('equity failed'))
    getAnalysis.mockRejectedValueOnce(new Error('analysis failed'))

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    expect(wrapper.get('[data-testid="results-error"]').text()).toContain('results failed')
    expect(wrapper.get('[data-testid="equity-error"]').text()).toContain('equity failed')
    expect(wrapper.get('[data-testid="analysis-error"]').text()).toContain('analysis failed')
    const tradesMetric = wrapper.findAllComponents({ name: 'MetricCard' }).find(
      (metric) => metric.props('label') === 'Total trades',
    )
    expect(tradesMetric?.props('value')).toBe('—')
  })
})


describe('ExperimentDetail time-based returns', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    usePreferences().setLocale('en')
  })

  it('shows CAGR as primary and keeps total return with its period and monthly equivalent', async () => {
    getExperiment.mockResolvedValueOnce({
      ...historicalDetail,
      summary: {
        ...historicalDetail.summary,
        mean_cagr: 0.05,
        median_cagr: 0.05,
        stdev_cagr: 0,
        mean_monthly_return_equivalent: 0.004,
        median_monthly_return_equivalent: 0.004,
        stdev_monthly_return_equivalent: 0,
      },
    })
    getResults.mockResolvedValueOnce([
      {
        ...results[0],
        metrics: {
          ...results[0].metrics,
          period_start: '2024-01-01T00:00:00+00:00',
          period_end: '2025-01-01T00:00:00+00:00',
          period_years: 1,
          cagr: 0.05,
          monthly_return_equivalent: 0.004,
        },
      },
    ])
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 2 } })
    await flushPromises()

    const cards = wrapper.findAllComponents({ name: 'MetricCard' })
    const totalCard = cards.find((card) => card.attributes('data-testid') === 'total-return-value')
    expect(cards.find((card) => card.attributes('data-testid') === 'primary-return-value')?.props('value')).toBe('5%')
    expect(totalCard?.props('value')).toBe('20%')
    expect(totalCard?.props('help')).toContain('Period (years): 1')
    expect(cards.find((card) => card.attributes('data-testid') === 'monthly-return-value')?.props('value')).toBe('0.4%')
    expect(wrapper.text()).toContain('Mean annual return (CAGR)')
  })

  it('does not invent calendar returns for Monte Carlo without a horizon', async () => {
    getExperiment.mockResolvedValueOnce(detail)
    getResults.mockResolvedValueOnce(results)
    getEquity.mockResolvedValueOnce(equity)

    const wrapper = shallowMount(ExperimentDetail, { props: { id: 1 } })
    await flushPromises()

    const primaryCard = wrapper.findAllComponents({ name: 'MetricCard' }).find(
      (card) => card.attributes('data-testid') === 'primary-return-value',
    )
    expect(primaryCard?.props('value')).toBe('20%')
    expect(wrapper.find('[data-testid="monthly-return-value"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Not set; annual/monthly returns unavailable')
  })
})
