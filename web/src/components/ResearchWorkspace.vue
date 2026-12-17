<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  createExperiment,
  createResearchMarketData,
  getLatestResearchStrategySelection,
  listResearchMarketData,
  listResearchMarkets,
  listResearchStrategies,
  selectResearchStrategyVersion,
} from '../api'
import { dateTimeLocalToUtc, formatDate, formatNumber } from '../format'
import { usePreferences } from '../preferences'
import InfoNote from './InfoNote.vue'
import type {
  ExperimentSpec,
  HistoricalStrategySpec,
  ResearchMarketProfile,
  ResearchMarketDataSnapshot,
  ResearchStrategySelection,
  ResearchStrategyVersion,
} from '../types'

const emit = defineEmits<{ select: [id: number] }>()
const { locale, t } = usePreferences()

const markets = ref<ResearchMarketProfile[]>([])
const strategies = ref<ResearchStrategyVersion[]>([])
const snapshots = ref<ResearchMarketDataSnapshot[]>([])
const latestSelection = ref<ResearchStrategySelection | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const actionError = ref<string | null>(null)
const status = ref<string | null>(null)
const submitting = ref(false)

const selectedMarket = ref<'equities' | 'crypto'>('crypto')
const symbol = ref('BTCUSDT')
const timeframe = ref('1h')
const sourceCode = ref('SRC-010')
const calendarId = ref('24x7')
const snapshotAsOf = ref('')
const snapshotNote = ref('')
const snapshotContent = ref('')

const experimentType = ref<'historical_backtest' | 'monte_carlo'>('historical_backtest')
const experimentName = ref('')
const seed = ref(7)
const selectedSnapshotId = ref<number | null>(null)
const selectedStrategyType = ref('moving_average_crossover')
const fastPeriod = ref(10)
const slowPeriod = ref(30)
const stopLossPct = ref(0.01)
const entryLookback = ref(20)
const exitLookback = ref(10)
const entryProbability = ref(0.1)
const exitProbability = ref(0.1)
const initialCapital = ref(10000)
const riskPerTrade = ref(0.01)
const commission = ref(0)
const slippage = ref(0)
const storeTrades = ref(true)

const runs = ref(100)
const pWin = ref(0.55)
const winR = ref(2)
const lossR = ref(-1)
const nTrades = ref(100)
const horizonMonths = ref<number | null>(null)

const selectionConfirmed = ref(false)

const marketProfile = computed(
  () => markets.value.find((market) => market.market === selectedMarket.value) ?? null,
)
const calendarOptions = computed(() => marketProfile.value?.calendar_ids ?? [])
const sourceOptions = computed(() => marketProfile.value?.source_codes ?? [])
const selectedStrategy = computed(
  () =>
    strategies.value.find(
      (strategy) => strategy.strategy_type === selectedStrategyType.value,
    ) ?? null,
)
const selectedSnapshot = computed(
  () => snapshots.value.find((snapshot) => snapshot.id === selectedSnapshotId.value) ?? null,
)

watch(selectedMarket, (market) => {
  const profile = markets.value.find((item) => item.market === market)
  calendarId.value = profile?.calendar_ids[0] ?? 'user-managed'
  sourceCode.value = profile?.source_codes[0] ?? 'SRC-010'
})

async function load() {
  loading.value = true
  error.value = null
  try {
    const [marketResult, strategyResult, snapshotResult, selectionResult] = await Promise.all([
      listResearchMarkets(),
      listResearchStrategies(),
      listResearchMarketData(),
      getLatestResearchStrategySelection(),
    ])
    markets.value = marketResult
    strategies.value = strategyResult.strategies
    snapshots.value = snapshotResult
    latestSelection.value = selectionResult
    if (selectedSnapshotId.value === null && snapshotResult.length > 0) {
      selectedSnapshotId.value = snapshotResult[0].id
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)

async function readSnapshotFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) {
    snapshotContent.value = await file.text()
  }
}

function resetActionState() {
  actionError.value = null
  status.value = null
}

async function importSnapshot() {
  resetActionState()
  if (submitting.value) return
  if (
    !symbol.value.trim() ||
    !timeframe.value.trim() ||
    !snapshotAsOf.value ||
    !snapshotContent.value.trim()
  ) {
    actionError.value = t('research.requiredFieldsError')
    return
  }
  submitting.value = true
  try {
    const snapshot = await createResearchMarketData({
      symbol: symbol.value.trim(),
      timeframe: timeframe.value.trim(),
      market: selectedMarket.value,
      source_code: sourceCode.value,
      calendar_id: calendarId.value,
      as_of: dateTimeLocalToUtc(snapshotAsOf.value),
      content: snapshotContent.value,
      note: snapshotNote.value,
    })
    snapshots.value = await listResearchMarketData()
    selectedSnapshotId.value = snapshot.id
    status.value = t('research.snapshotImported')
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  } finally {
    submitting.value = false
  }
}

function strategyPayload(): HistoricalStrategySpec {
  const version = selectedStrategy.value?.version ?? 1
  switch (selectedStrategyType.value) {
    case 'buy_and_hold':
      return { type: 'buy_and_hold', version, stop_loss_pct: stopLossPct.value }
    case 'random_entry':
      return {
        type: 'random_entry',
        version,
        stop_loss_pct: stopLossPct.value,
        entry_probability: entryProbability.value,
        exit_probability: exitProbability.value,
      }
    case 'breakout':
      return {
        type: 'breakout',
        version,
        entry_lookback: entryLookback.value,
        exit_lookback: exitLookback.value,
        stop_loss_pct: stopLossPct.value,
      }
    default:
      return {
        type: 'moving_average_crossover',
        version,
        fast_period: fastPeriod.value,
        slow_period: slowPeriod.value,
        stop_loss_pct: stopLossPct.value,
      }
  }
}

function portfolioPayload() {
  return {
    initial_capital: initialCapital.value,
    risk_per_trade: riskPerTrade.value,
    commission: commission.value,
    slippage: slippage.value,
  }
}

async function runExperiment() {
  resetActionState()
  if (submitting.value) return
  const name = experimentName.value.trim()
  if (!name) {
    actionError.value = t('research.nameRequiredError')
    return
  }
  if (experimentType.value === 'historical_backtest' && selectedSnapshotId.value === null) {
    actionError.value = t('research.snapshotRequiredError')
    return
  }
  submitting.value = true
  try {
    const spec: ExperimentSpec =
      experimentType.value === 'monte_carlo'
        ? {
            type: 'monte_carlo',
            name,
            seed: seed.value,
            runs: runs.value,
            horizon_months: horizonMonths.value,
            model: {
              p_win: pWin.value,
              win_r: winR.value,
              loss_r: lossR.value,
              n_trades: nTrades.value,
              risk_unit_fraction: 0.01,
            },
            portfolio: portfolioPayload(),
            storage: { store_trades: storeTrades.value },
          }
        : {
            type: 'historical_backtest',
            name,
            seed: seed.value,
            runs: 1,
            data: {
              source: 'snapshot',
              path: null,
              symbol: selectedSnapshot.value?.symbol ?? '',
              timeframe: selectedSnapshot.value?.timeframe ?? '',
              snapshot_id: selectedSnapshotId.value,
            },
            strategy: strategyPayload(),
            portfolio: portfolioPayload(),
            storage: { store_trades: storeTrades.value },
          }
    const created = await createExperiment(spec)
    emit('select', created.id)
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  } finally {
    submitting.value = false
  }
}

async function selectStrategyVersion() {
  resetActionState()
  if (submitting.value) return
  if (!selectionConfirmed.value) {
    actionError.value = t('research.selectionConfirmationError')
    return
  }
  submitting.value = true
  try {
    latestSelection.value = await selectResearchStrategyVersion({
      strategy_type: selectedStrategyType.value,
      strategy_version: selectedStrategy.value?.version ?? 1,
      confirm: true,
    })
    status.value = t('research.selectionSaved')
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="research-workspace" data-testid="research-workspace">
    <header class="page-intro">
      <p class="eyebrow">{{ t('research.eyebrow') }}</p>
      <h2>{{ t('research.title') }}</h2>
      <p>{{ t('research.intro') }}</p>
    </header>
    <InfoNote :title="t('research.warningTitle')" :text="t('research.warningText')" />

    <p v-if="loading" role="status">{{ t('state.loading') }}</p>
    <div v-else-if="error" class="error-state" role="alert">
      <p>{{ error }}</p>
      <button type="button" @click="load">{{ t('actions.retry') }}</button>
    </div>

    <template v-else>
      <div class="research-workspace__grid">
        <form
          class="research-workspace__panel"
          data-testid="market-data-form"
          @submit.prevent="importSnapshot"
        >
          <h3>{{ t('research.marketDataTitle') }}</h3>
          <p class="panel-description">{{ t('research.marketDataDescription') }}</p>
          <div class="comparison-controls">
            <label>
              <span>{{ t('research.market') }}</span>
              <select v-model="selectedMarket" data-testid="research-market">
                <option value="equities">equities</option>
                <option value="crypto">crypto</option>
              </select>
            </label>
            <label>
              <span>{{ t('research.symbol') }}</span>
              <input v-model="symbol" data-testid="research-symbol" required />
            </label>
            <label>
              <span>{{ t('research.timeframe') }}</span>
              <input v-model="timeframe" data-testid="research-timeframe" required />
            </label>
            <label>
              <span>{{ t('research.source') }}</span>
              <select v-model="sourceCode" data-testid="research-source">
                <option v-for="source in sourceOptions" :key="source" :value="source">
                  {{ source }}
                </option>
              </select>
            </label>
            <label>
              <span>{{ t('research.calendar') }}</span>
              <select v-model="calendarId" data-testid="research-calendar">
                <option v-for="calendar in calendarOptions" :key="calendar" :value="calendar">
                  {{ calendar }}
                </option>
              </select>
            </label>
            <label>
              <span>{{ t('research.asOf') }}</span>
              <input
                v-model="snapshotAsOf"
                data-testid="research-as-of"
                type="datetime-local"
                required
              />
            </label>
          </div>
          <label class="research-workspace__file">
            <span>{{ t('research.csvFile') }}</span>
            <input
              data-testid="research-market-file"
              type="file"
              accept=".csv,text/csv"
              @change="readSnapshotFile"
            />
          </label>
          <label>
            <span>{{ t('research.csvContent') }}</span>
            <textarea
              v-model="snapshotContent"
              data-testid="research-market-content"
              rows="4"
            ></textarea>
          </label>
          <label>
            <span>{{ t('research.note') }}</span>
            <input v-model="snapshotNote" data-testid="research-market-note" />
          </label>
          <button type="submit" class="secondary-action" :disabled="submitting">
            {{ submitting ? t('state.loading') : t('research.importSnapshot') }}
          </button>
        </form>

        <section class="research-workspace__panel">
          <h3>{{ t('research.snapshotsTitle') }}</h3>
          <p v-if="snapshots.length === 0" class="empty-state" data-testid="research-snapshot-empty">
            {{ t('research.snapshotsEmpty') }}
          </p>
          <table v-else data-testid="research-snapshot-table">
            <caption>{{ t('research.snapshotsCaption') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('research.symbol') }}</th>
                <th scope="col">{{ t('research.market') }}</th>
                <th scope="col">{{ t('research.candles') }}</th>
                <th scope="col">{{ t('research.asOf') }}</th>
                <th scope="col">{{ t('research.hash') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="snapshot in snapshots" :key="snapshot.id">
                <td>{{ snapshot.symbol }} · {{ snapshot.timeframe }}</td>
                <td>{{ snapshot.market }}</td>
                <td>{{ formatNumber(snapshot.candle_count, locale, 0) }}</td>
                <td>{{ formatDate(snapshot.as_of, locale) }}</td>
                <td><code>{{ snapshot.content_hash.slice(0, 12) }}</code></td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <form
        class="research-workspace__panel"
        data-testid="experiment-form"
        @submit.prevent="runExperiment"
      >
        <h3>{{ t('research.newExperimentTitle') }}</h3>
        <div class="segmented-control">
          <button
            type="button"
            data-testid="experiment-type-historical"
            :aria-pressed="experimentType === 'historical_backtest'"
            :class="{ active: experimentType === 'historical_backtest' }"
            @click="experimentType = 'historical_backtest'"
          >
            {{ t('list.historicalTitle') }}
          </button>
          <button
            type="button"
            data-testid="experiment-type-monte-carlo"
            :aria-pressed="experimentType === 'monte_carlo'"
            :class="{ active: experimentType === 'monte_carlo' }"
            @click="experimentType = 'monte_carlo'"
          >
            {{ t('list.monteCarloTitle') }}
          </button>
        </div>
        <div class="comparison-controls">
          <label>
            <span>{{ t('table.name') }}</span>
            <input v-model="experimentName" data-testid="experiment-name" required />
          </label>
          <label>
            <span>{{ t('table.seed') }}</span>
            <input v-model.number="seed" data-testid="experiment-seed" type="number" min="0" required />
          </label>
          <template v-if="experimentType === 'historical_backtest'">
            <label>
              <span>{{ t('research.snapshot') }}</span>
              <select v-model.number="selectedSnapshotId" data-testid="research-snapshot-select" required>
                <option v-if="snapshots.length === 0" :value="null">
                  {{ t('research.snapshotsEmpty') }}
                </option>
                <option v-for="snapshot in snapshots" :key="snapshot.id" :value="snapshot.id">
                  {{ snapshot.symbol }} · {{ snapshot.timeframe }} · {{ snapshot.content_hash.slice(0, 12) }}
                </option>
              </select>
            </label>
            <label>
              <span>{{ t('research.strategy') }}</span>
              <select v-model="selectedStrategyType" data-testid="research-strategy-select">
                <option
                  v-for="strategy in strategies"
                  :key="strategy.strategy_type"
                  :value="strategy.strategy_type"
                >
                  {{ strategy.title }} v{{ strategy.version }}
                </option>
              </select>
            </label>
            <template v-if="selectedStrategyType === 'moving_average_crossover'">
              <label>
                <span>{{ t('param.strategy.fast_period') }}</span>
                <input v-model.number="fastPeriod" type="number" min="1" required />
              </label>
              <label>
                <span>{{ t('param.strategy.slow_period') }}</span>
                <input v-model.number="slowPeriod" type="number" min="2" required />
              </label>
            </template>
            <template v-else-if="selectedStrategyType === 'breakout'">
              <label>
                <span>{{ t('param.strategy.entry_lookback') }}</span>
                <input v-model.number="entryLookback" type="number" min="1" required />
              </label>
              <label>
                <span>{{ t('param.strategy.exit_lookback') }}</span>
                <input v-model.number="exitLookback" type="number" min="1" required />
              </label>
            </template>
            <template v-else-if="selectedStrategyType === 'random_entry'">
              <label>
                <span>{{ t('param.strategy.entry_probability') }}</span>
                <input v-model.number="entryProbability" type="number" min="0.000001" max="1" step="0.01" required />
              </label>
              <label>
                <span>{{ t('param.strategy.exit_probability') }}</span>
                <input v-model.number="exitProbability" type="number" min="0.000001" max="1" step="0.01" required />
              </label>
            </template>
            <label>
              <span>{{ t('param.strategy.stop_loss_pct') }}</span>
              <input v-model.number="stopLossPct" type="number" min="0.000001" max="1" step="0.01" required />
            </label>
          </template>
          <template v-else>
            <label>
              <span>{{ t('table.runs') }}</span>
              <input v-model.number="runs" type="number" min="1" required />
            </label>
            <label>
              <span>{{ t('detail.pWin') }}</span>
              <input v-model.number="pWin" type="number" min="0.000001" max="1" step="0.01" required />
            </label>
            <label>
              <span>{{ t('detail.winR') }}</span>
              <input v-model.number="winR" type="number" step="0.1" required />
            </label>
            <label>
              <span>{{ t('detail.lossR') }}</span>
              <input v-model.number="lossR" type="number" step="0.1" required />
            </label>
            <label>
              <span>{{ t('detail.nTrades') }}</span>
              <input v-model.number="nTrades" type="number" min="1" required />
            </label>
            <label>
              <span>{{ t('detail.horizon') }}</span>
              <input v-model.number="horizonMonths" type="number" min="1" />
            </label>
          </template>
          <label>
            <span>{{ t('detail.initialCapital') }}</span>
            <input v-model.number="initialCapital" type="number" min="1" required />
          </label>
          <label>
            <span>{{ t('detail.riskPerTrade') }}</span>
            <input v-model.number="riskPerTrade" type="number" min="0.000001" max="1" step="0.01" required />
          </label>
          <label>
            <span>{{ t('detail.commission') }}</span>
            <input v-model.number="commission" type="number" min="0" step="0.01" />
          </label>
          <label>
            <span>{{ t('detail.slippage') }}</span>
            <input v-model.number="slippage" type="number" min="0" step="0.01" />
          </label>
          <label class="research-workspace__check">
            <input v-model="storeTrades" type="checkbox" data-testid="research-store-trades" />
            <span>{{ t('research.storeTrades') }}</span>
          </label>
        </div>
        <button
          type="button"
          class="primary-action"
          data-testid="research-run"
          :disabled="submitting"
          @click="runExperiment"
        >
          {{ submitting ? t('state.loading') : t('research.run') }}
        </button>
      </form>

      <section class="research-workspace__panel">
        <h3>{{ t('research.strategyCatalogTitle') }}</h3>
        <table data-testid="research-strategy-table">
          <caption>{{ t('research.strategyCatalogCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('research.strategy') }}</th>
              <th scope="col">{{ t('research.version') }}</th>
              <th scope="col">{{ t('research.benchmark') }}</th>
              <th scope="col">{{ t('research.markets') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="strategy in strategies" :key="strategy.strategy_type">
              <td>{{ strategy.title }}</td>
              <td>v{{ strategy.version }}</td>
              <td>{{ strategy.benchmark ? t('common.yes') : t('common.no') }}</td>
              <td>{{ strategy.supported_markets.join(', ') }}</td>
            </tr>
          </tbody>
        </table>
        <dl v-if="selectedStrategy" class="research-workspace__metadata">
          <div>
            <dt>{{ t('research.logic') }}</dt>
            <dd>{{ selectedStrategy.logic }}</dd>
          </div>
          <div>
            <dt>{{ t('research.costs') }}</dt>
            <dd>{{ selectedStrategy.costs }}</dd>
          </div>
          <div>
            <dt>{{ t('research.risks') }}</dt>
            <dd>{{ selectedStrategy.risks.join('; ') }}</dd>
          </div>
        </dl>

        <form data-testid="strategy-selection-form" @submit.prevent="selectStrategyVersion">
          <h4>{{ t('research.selectVersionTitle') }}</h4>
          <p class="panel-description">{{ t('research.selectVersionDescription') }}</p>
          <label class="research-workspace__check">
            <input
              v-model="selectionConfirmed"
              type="checkbox"
              data-testid="strategy-selection-confirm"
            />
            <span>{{ t('research.selectionConfirm') }}</span>
          </label>
          <button type="submit" class="secondary-action" data-testid="strategy-selection-submit">
            {{ t('research.selectVersion') }}
          </button>
        </form>
        <p
          v-if="latestSelection"
          class="panel-description"
          data-testid="strategy-selection-note"
        >
          {{ t('research.latestSelection') }}:
          {{ latestSelection.strategy_type }} v{{ latestSelection.strategy_version }} —
          {{ t('research.automationDisabled') }}
        </p>
      </section>
    </template>

    <p v-if="status" role="status" data-testid="research-status">{{ status }}</p>
    <p v-if="actionError" role="alert" data-testid="research-error">{{ actionError }}</p>
  </section>
</template>
