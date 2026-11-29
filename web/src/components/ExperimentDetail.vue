<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { exportUrl, getAnalysis, getEquity, getExperiment, getResults } from '../api'
import { formatDate, formatNumber, formatPercent, formatR } from '../format'
import type {
  AnalysisResult,
  EquityPoint,
  ExperimentDetail as ExperimentDetailType,
  RunResult,
} from '../types'
import EquityChart from './EquityChart.vue'
import ExpectancyComparison from './ExpectancyComparison.vue'
import HistogramChart from './HistogramChart.vue'
import InfoNote from './InfoNote.vue'
import MetricCard from './MetricCard.vue'
import RunsTable from './RunsTable.vue'
import { usePreferences } from '../preferences'

const props = defineProps<{ id: number }>()
const emit = defineEmits<{
  back: []
  'open-check': [check: 'oos' | 'robustness', name: string]
}>()
const { locale, t } = usePreferences()

const detail = ref<ExperimentDetailType | null>(null)
const results = ref<RunResult[]>([])
const equity = ref<EquityPoint[]>([])
const analysis = ref<AnalysisResult | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const resultsError = ref<string | null>(null)
const equityError = ref<string | null>(null)
const analysisError = ref<string | null>(null)

const runZeroFinalCapital = computed(() => equity.value.at(-1)?.equity ?? null)
const runZeroMaxDrawdown = computed(() => results.value[0]?.metrics.max_drawdown ?? null)
const meanFinalCapital = computed(() => {
  const initialCapital = detail.value?.spec.portfolio.initial_capital
  const meanTotalReturn = detail.value?.summary.mean_total_return
  if (initialCapital === undefined || meanTotalReturn === undefined) return null
  return initialCapital * (1 + meanTotalReturn)
})
const totalTrades = computed(() => results.value.reduce((total, run) => total + run.metrics.trades, 0))
const hasCagr = computed(() => detail.value?.summary.mean_cagr != null)
const periodDescription = computed(() => {
  const metrics = results.value[0]?.metrics
  if (metrics?.period_start && metrics.period_end) {
    const dates = `${formatDate(metrics.period_start, locale.value)} – ${formatDate(metrics.period_end, locale.value)}`
    if (metrics.period_years == null) return dates
    return `${dates} · ${t('detail.periodYears')}: ${formatNumber(metrics.period_years, locale.value, 2)}`
  }
  const spec = detail.value?.spec
  if (spec?.type === 'monte_carlo' && spec.horizon_months != null) {
    return `${formatNumber(spec.horizon_months, locale.value, 0)} ${t('detail.months')}`
  }
  return undefined
})
const hasNoTrades = computed(
  () =>
    detail.value?.spec.type === 'historical_backtest' &&
    resultsError.value === null &&
    results.value.length > 0 &&
    totalTrades.value === 0,
)

const historicalParamEntries = computed(() => {
  const spec = detail.value?.spec
  if (!spec || spec.type !== 'historical_backtest') return []
  return [
    ...Object.entries(spec.data).map(([key, value]) => [`data.${key}`, value] as const),
    ...Object.entries(spec.strategy).map(([key, value]) => [`strategy.${key}`, value] as const),
    ...Object.entries(spec.portfolio).map(([key, value]) => [`portfolio.${key}`, value] as const),
  ]
})

function parameterLabel(key: string) {
  return t(`param.${key}`)
}

function errorMessage(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason)
}

function openCheck(check: 'oos' | 'robustness') {
  if (detail.value) emit('open-check', check, detail.value.name)
}

async function load(id: number) {
  loading.value = true
  error.value = null
  resultsError.value = null
  equityError.value = null
  analysisError.value = null
  results.value = []
  equity.value = []
  analysis.value = null
  const [detailResult, resultsResult, equityResult, analysisResult] = await Promise.allSettled([
    getExperiment(id),
    getResults(id),
    getEquity(id),
    getAnalysis(id),
  ])

  if (detailResult.status === 'rejected') {
    error.value = errorMessage(detailResult.reason)
    loading.value = false
    return
  }
  detail.value = detailResult.value
  if (resultsResult.status === 'fulfilled') {
    results.value = resultsResult.value
  } else {
    resultsError.value = errorMessage(resultsResult.reason)
  }
  if (equityResult.status === 'fulfilled') {
    equity.value = equityResult.value
  } else {
    equityError.value = errorMessage(equityResult.reason)
  }
  if (analysisResult.status === 'fulfilled') {
    analysis.value = analysisResult.value
  } else {
    const message = errorMessage(analysisResult.reason)
    if (!message.includes('store_trades') && !message.includes('no raw trades')) {
      analysisError.value = message
    }
  }
  loading.value = false
}

onMounted(() => load(props.id))
watch(() => props.id, load)
</script>

<template>
  <div class="experiment-detail">
    <button type="button" class="back-button" data-testid="back-button" @click="emit('back')">
      &larr; {{ t('actions.backToList') }}
    </button>
    <p v-if="loading" role="status">{{ t('state.loading') }}</p>
    <div v-else-if="error" class="error-state" role="alert">
      <p>{{ error }}</p>
      <button type="button" @click="load(props.id)">{{ t('actions.retry') }}</button>
    </div>
    <template v-else-if="detail">
      <header class="detail-heading">
        <p class="eyebrow">{{ t(`type.${detail.spec.type}`) }}</p>
        <h1>{{ detail.name }}</h1>
        <p>{{ t('detail.createdAt') }}: {{ formatDate(detail.created_at, locale) }}</p>
      </header>

      <nav class="section-nav">
        <a href="#overview">{{ t('detail.overview') }}</a>
        <a href="#checks">{{ t('detail.checks') }}</a>
        <a href="#comparison">{{ t('detail.comparison') }}</a>
        <a href="#parameters">{{ t('detail.parameters') }}</a>
        <a href="#export">{{ t('detail.export') }}</a>
      </nav>

      <section id="overview" class="overview-section">
        <h2>{{ t('detail.whatTested') }}</h2>
        <InfoNote
          :title="t(`type.${detail.spec.type}`)"
          :text="t(`detail.${detail.spec.type === 'historical_backtest' ? 'historicalDescription' : 'monteCarloDescription'}`)"
        />
        <dl class="context-list">
          <template v-if="detail.spec.type === 'historical_backtest'">
            <dt>{{ t('param.data.symbol') }}</dt>
            <dd>{{ detail.spec.data.symbol }}</dd>
            <dt>{{ t('param.data.timeframe') }}</dt>
            <dd>{{ detail.spec.data.timeframe }}</dd>
            <dt>{{ t('param.strategy.type') }}</dt>
            <dd>{{ detail.spec.strategy.type }}</dd>
          </template>
          <template v-else>
            <dt>{{ t('detail.pWin') }}</dt>
            <dd>{{ formatPercent(detail.spec.model.p_win, locale) }}</dd>
            <dt>{{ t('detail.winR') }} / {{ t('detail.lossR') }}</dt>
            <dd>
              {{ formatR(detail.spec.model.win_r, locale) }} /
              {{ formatR(detail.spec.model.loss_r, locale) }}
            </dd>
            <dt>{{ t('detail.nTrades') }}</dt>
            <dd>{{ formatNumber(detail.spec.model.n_trades, locale, 0) }}</dd>
            <dt>{{ t('detail.horizon') }}</dt>
            <dd>
              <template v-if="detail.spec.horizon_months !== null">
                {{ formatNumber(detail.spec.horizon_months, locale, 0) }} {{ t('detail.months') }}
              </template>
              <template v-else>{{ t('detail.noHorizon') }}</template>
            </dd>
          </template>
        </dl>
      </section>

      <section aria-labelledby="key-results-heading">
        <h2 id="key-results-heading">{{ t('detail.keyResults') }}</h2>
        <div class="metric-grid">
          <MetricCard
            :label="t(hasCagr ? 'detail.meanCagr' : 'detail.meanReturn')"
            :value="formatPercent(hasCagr ? detail.summary.mean_cagr : detail.summary.mean_total_return, locale)"
            :help="hasCagr ? t('detail.cagrHelp') : undefined"
            data-testid="primary-return-value"
          />
          <MetricCard
            v-if="hasCagr"
            :label="t('detail.meanReturn')"
            :value="formatPercent(detail.summary.mean_total_return, locale)"
            :help="periodDescription"
            data-testid="total-return-value"
          />
          <MetricCard
            v-if="hasCagr"
            :label="t('detail.meanMonthlyReturn')"
            :value="formatPercent(detail.summary.mean_monthly_return_equivalent, locale)"
            :help="t('detail.monthlyReturnHelp')"
            data-testid="monthly-return-value"
          />
          <MetricCard
            :label="t('detail.totalTrades')"
            :value="resultsError ? '—' : formatNumber(totalTrades, locale, 0)"
            data-testid="total-trades-value"
          />
          <MetricCard
            :label="t('detail.maxDrawdown')"
            :value="resultsError ? '—' : formatPercent(runZeroMaxDrawdown, locale)"
            :help="t('guide.drawdownTitle')"
          />
          <MetricCard
            v-if="detail.spec.type === 'monte_carlo'"
            :label="t('list.lossProbability')"
            :value="formatPercent(detail.summary.p_negative, locale)"
          />
          <MetricCard
            v-else
            :label="t('detail.finalCapital')"
            :value="formatNumber(runZeroFinalCapital, locale, 2)"
          />
        </div>
        <InfoNote
          v-if="hasNoTrades"
          :title="t('detail.noTradesTitle')"
          :text="t('detail.noTradesText')"
          data-testid="no-trades-note"
        />
      </section>

      <section id="checks" class="next-steps">
        <h2>{{ t('detail.nextSteps') }}</h2>
        <p>{{ t('detail.nextStepsText') }}</p>
        <div class="next-steps__actions">
          <button
            v-if="detail.spec.type === 'historical_backtest'"
            type="button"
            class="primary-action"
            data-testid="open-oos"
            @click="openCheck('oos')"
          >
            {{ t('detail.openOos') }}
          </button>
          <button type="button" data-testid="open-robustness" @click="openCheck('robustness')">
            {{ t('detail.openRobustness') }}
          </button>
        </div>
      </section>

      <section>
        <h2>{{ t('detail.equity') }}</h2>
        <p v-if="equityError" role="alert" data-testid="equity-error">{{ equityError }}</p>
        <EquityChart v-else :points="equity" />
      </section>

      <section>
        <details class="advanced-section">
          <summary>{{ t('detail.summaryDetails') }}</summary>
          <dl>
            <dt>{{ t('detail.runs') }}</dt>
            <dd>{{ formatNumber(detail.summary.runs, locale, 0) }}</dd>
            <dt>{{ t('detail.runZeroFinalCapital') }}</dt>
            <dd>{{ formatNumber(runZeroFinalCapital, locale, 2) }}</dd>
            <dt>{{ t('detail.meanFinalCapital') }}</dt>
            <dd>{{ formatNumber(meanFinalCapital, locale, 2) }}</dd>
            <dt>{{ t('detail.totalTrades') }}</dt>
            <dd>{{ resultsError ? '—' : formatNumber(totalTrades, locale, 0) }}</dd>
            <dt>{{ t('detail.meanReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.mean_total_return, locale) }}</dd>
            <dt>{{ t('detail.medianReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.median_total_return, locale) }}</dd>
            <dt>{{ t('detail.stdevReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.stdev_total_return, locale) }}</dd>
            <dt>{{ t('detail.meanCagr') }}</dt>
            <dd>{{ formatPercent(detail.summary.mean_cagr, locale) }}</dd>
            <dt>{{ t('detail.medianCagr') }}</dt>
            <dd>{{ formatPercent(detail.summary.median_cagr, locale) }}</dd>
            <dt>{{ t('detail.stdevCagr') }}</dt>
            <dd>{{ formatPercent(detail.summary.stdev_cagr, locale) }}</dd>
            <dt>{{ t('detail.meanMonthlyReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.mean_monthly_return_equivalent, locale) }}</dd>
            <dt>{{ t('detail.medianMonthlyReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.median_monthly_return_equivalent, locale) }}</dd>
            <dt>{{ t('detail.stdevMonthlyReturn') }}</dt>
            <dd>{{ formatPercent(detail.summary.stdev_monthly_return_equivalent, locale) }}</dd>
            <dt>{{ t('detail.negativeProbability') }}</dt>
            <dd>{{ formatPercent(detail.summary.p_negative, locale) }}</dd>
            <dt>{{ t('detail.ruinedProbability') }}</dt>
            <dd>{{ formatPercent(detail.summary.p_ruined, locale) }}</dd>
          </dl>
        </details>
        <p v-if="resultsError" role="alert" data-testid="results-error">{{ resultsError }}</p>
      </section>

      <section v-if="analysis" data-testid="analysis-section">
        <details class="advanced-section">
          <summary>{{ t('detail.analysis') }}</summary>
          <dl>
            <dt>{{ t('detail.expectancyCi') }}</dt>
            <dd>
              {{ formatR(analysis.confidence_interval.point_estimate, locale) }}
              ({{ formatNumber(analysis.confidence_interval.lower, locale) }} &ndash;
              {{ formatNumber(analysis.confidence_interval.upper, locale) }})
            </dd>
            <dt>{{ t('detail.significantVsZero') }}</dt>
            <dd>{{ t(analysis.significance_vs_zero.significant ? 'common.yes' : 'common.no') }}</dd>
            <dt>{{ t('detail.sharpeGross') }}</dt>
            <dd>{{ formatNumber(analysis.risk_adjusted.sharpe, locale) }}</dd>
            <dt>{{ t('detail.sortinoGross') }}</dt>
            <dd>{{ formatNumber(analysis.risk_adjusted.sortino, locale) }}</dd>
            <dt>{{ t('detail.calmar') }}</dt>
            <dd>{{ formatNumber(analysis.risk_adjusted.calmar, locale) }}</dd>
            <template v-if="analysis.risk_adjusted_net">
              <dt>{{ t('detail.sharpeNet') }}</dt>
              <dd>{{ formatNumber(analysis.risk_adjusted_net.sharpe, locale) }}</dd>
              <dt>{{ t('detail.sortinoNet') }}</dt>
              <dd>{{ formatNumber(analysis.risk_adjusted_net.sortino, locale) }}</dd>
            </template>
            <template v-if="analysis.confidence_interval_net">
              <dt>{{ t('detail.expectancyCiNet') }}</dt>
              <dd>
                {{ formatR(analysis.confidence_interval_net.point_estimate, locale) }}
                ({{ formatNumber(analysis.confidence_interval_net.lower, locale) }} &ndash;
                {{ formatNumber(analysis.confidence_interval_net.upper, locale) }})
              </dd>
            </template>
          </dl>
        </details>
      </section>
      <p v-if="analysisError" role="alert" data-testid="analysis-error">{{ analysisError }}</p>

      <ExpectancyComparison id="comparison" :detail="detail" />

      <section>
        <h2>{{ t('detail.totalReturnDistribution') }}</h2>
        <HistogramChart :bins="detail.summary.total_return_histogram" />
      </section>

      <section>
        <h2>{{ t('detail.rMultipleDistribution') }}</h2>
        <HistogramChart :bins="detail.summary.r_multiple_histogram" />
      </section>

      <section>
        <h2>{{ t('detail.runs') }}</h2>
        <p v-if="detail.spec.type === 'historical_backtest'" data-testid="historical-run-note">
          {{ t('detail.historicalRunNote') }}
        </p>
        <RunsTable :results="results" />
      </section>

      <section id="parameters">
        <details class="advanced-section">
          <summary>{{ t('detail.parameters') }}</summary>
          <p>{{ t('detail.parametersHint') }}</p>
          <dl v-if="detail.spec.type === 'monte_carlo'">
            <dt>{{ t('detail.seed') }}</dt>
            <dd>{{ detail.seed }}</dd>
            <dt>{{ t('detail.pWin') }}</dt>
            <dd>{{ formatPercent(detail.spec.model.p_win, locale) }}</dd>
            <dt>{{ t('detail.winR') }}</dt>
            <dd>{{ formatR(detail.spec.model.win_r, locale) }}</dd>
            <dt>{{ t('detail.lossR') }}</dt>
            <dd>{{ formatR(detail.spec.model.loss_r, locale) }}</dd>
            <dt>{{ t('detail.nTrades') }}</dt>
            <dd>{{ formatNumber(detail.spec.model.n_trades, locale, 0) }}</dd>
            <dt>{{ t('detail.riskUnitFraction') }}</dt>
            <dd>{{ formatPercent(detail.spec.model.risk_unit_fraction, locale) }}</dd>
            <dt>{{ t('detail.initialCapital') }}</dt>
            <dd>{{ formatNumber(detail.spec.portfolio.initial_capital, locale, 2) }}</dd>
            <dt>{{ t('detail.riskPerTrade') }}</dt>
            <dd>{{ formatPercent(detail.spec.portfolio.risk_per_trade, locale) }}</dd>
            <dt>{{ t('detail.commission') }}</dt>
            <dd>{{ formatR(detail.spec.portfolio.commission, locale) }}</dd>
            <dt>{{ t('detail.slippage') }}</dt>
            <dd>{{ formatR(detail.spec.portfolio.slippage, locale) }}</dd>
          </dl>
          <dl v-else>
            <dt>{{ t('detail.type') }}</dt>
            <dd>{{ t(`type.${detail.spec.type}`) }}</dd>
            <template v-for="[key, value] in historicalParamEntries" :key="key">
              <dt>{{ parameterLabel(key) }}</dt>
              <dd>{{ value }}</dd>
            </template>
          </dl>
        </details>
      </section>

      <section id="export" class="export-section">
        <h2>{{ t('detail.exportTitle') }}</h2>
        <p>{{ t('detail.exportText') }}</p>
        <div class="export-actions">
          <a :href="exportUrl(props.id, 'json')" target="_blank" rel="noopener" data-testid="export-json-link">
            {{ t('detail.exportJson') }}
          </a>
          <a
            :href="exportUrl(props.id, 'markdown')"
            target="_blank"
            rel="noopener"
            data-testid="export-markdown-link"
          >
            {{ t('detail.exportMarkdown') }}
          </a>
        </div>
      </section>
    </template>
  </div>
</template>
