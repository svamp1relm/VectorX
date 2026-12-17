<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getExperiment, runOutOfSample } from '../api'
import { dateTimeLocalToUtc, formatDate, formatPercent, formatR } from '../format'
import { usePreferences } from '../preferences'
import type { HistoricalBacktestExperimentSpec, OutOfSampleResult } from '../types'
import InfoNote from './InfoNote.vue'

const props = withDefaults(
  defineProps<{
    baseExperimentId?: number | null
    baseExperimentName?: string
  }>(),
  { baseExperimentId: null, baseExperimentName: '' },
)
const emit = defineEmits<{ back: [] }>()
const { locale, t } = usePreferences()

const baseExperimentId = ref<number | null>(props.baseExperimentId)
const trainStart = ref('')
const trainEnd = ref('')
const testStart = ref('')
const testEnd = ref('')
const result = ref<OutOfSampleResult | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const contextual = computed(() => props.baseExperimentId !== null)

watch(
  () => props.baseExperimentId,
  (value) => {
    baseExperimentId.value = value
    result.value = null
    error.value = null
  },
)

async function run() {
  result.value = null
  error.value = null
  if (baseExperimentId.value === null) {
    error.value = t('robustness.missingBaseError')
    return
  }
  if (loading.value) return
  if (!trainStart.value || !trainEnd.value || !testStart.value || !testEnd.value) {
    error.value = t('oos.missingDatesError')
    return
  }
  loading.value = true
  try {
    const detail = await getExperiment(baseExperimentId.value)
    if (detail.spec.type !== 'historical_backtest') {
      throw new Error(t('oos.notHistoricalError'))
    }
    result.value = await runOutOfSample({
      base: detail.spec as HistoricalBacktestExperimentSpec,
      train_start: dateTimeLocalToUtc(trainStart.value),
      train_end: dateTimeLocalToUtc(trainEnd.value),
      test_start: dateTimeLocalToUtc(testStart.value),
      test_end: dateTimeLocalToUtc(testEnd.value),
    })
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="analysis-view">
    <button v-if="contextual" type="button" class="back-button" @click="emit('back')">
      &larr; {{ t('actions.back') }}
    </button>
    <header class="page-intro page-intro--compact">
      <p class="eyebrow">Out-of-Sample</p>
      <h1>{{ t('oos.title') }}</h1>
    </header>
    <InfoNote :title="t('oos.title')" :text="t('oos.description')" />

    <p v-if="contextual" class="context-banner">
      {{ t('oos.context') }}: <strong>{{ baseExperimentName || `#${baseExperimentId}` }}</strong>
    </p>

    <div class="comparison-controls">
      <label v-if="!contextual">
        <span>{{ t('oos.baseExperimentId') }}</span>
        <input v-model.number="baseExperimentId" name="base-experiment-id" type="number" autocomplete="off" data-testid="oos-base-id" />
      </label>
    </div>

    <fieldset class="period-fields">
      <legend>{{ t('oos.trainPeriod') }}</legend>
      <div class="comparison-controls">
        <label>
          <span>{{ t('oos.trainStart') }}</span>
          <input
            v-model="trainStart"
            name="train-start"
            type="datetime-local"
            step="60"
            autocomplete="off"
            data-testid="oos-train-start"
          />
        </label>
        <label>
          <span>{{ t('oos.trainEnd') }}</span>
          <input
            v-model="trainEnd"
            name="train-end"
            type="datetime-local"
            step="60"
            autocomplete="off"
            data-testid="oos-train-end"
          />
        </label>
      </div>
    </fieldset>

    <fieldset class="period-fields">
      <legend>{{ t('oos.testPeriod') }}</legend>
      <div class="comparison-controls">
        <label>
          <span>{{ t('oos.testStart') }}</span>
          <input
            v-model="testStart"
            name="test-start"
            type="datetime-local"
            step="60"
            autocomplete="off"
            data-testid="oos-test-start"
          />
        </label>
        <label>
          <span>{{ t('oos.testEnd') }}</span>
          <input
            v-model="testEnd"
            name="test-end"
            type="datetime-local"
            step="60"
            autocomplete="off"
            data-testid="oos-test-end"
          />
        </label>
      </div>
    </fieldset>

    <p class="panel-description">{{ t('oos.dateTimeInputHint') }}</p>
    <button type="button" class="primary-action" :disabled="loading" data-testid="oos-run-button" @click="run">
      {{ loading ? t('state.loading') : t('oos.run') }}
    </button>

    <p v-if="loading" role="status">{{ t('state.loading') }}</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="result">
      <InfoNote :title="t('oos.title')" :text="t('oos.resultHint')" />
      <dl class="research-workspace__metadata" data-testid="oos-provenance">
        <div>
          <dt>{{ t('oos.dataVersion') }}</dt>
          <dd><code>{{ result.source_data_version }}</code></dd>
        </div>
        <div>
          <dt>{{ t('oos.dataStart') }}</dt>
          <dd>{{ formatDate(result.data_start, locale) }}</dd>
        </div>
      </dl>
      <div class="period-results">
        <section>
          <h2>{{ t('oos.train') }}</h2>
          <p class="period-results__value">{{ formatPercent(result.train.summary.mean_total_return, locale) }}</p>
          <p v-if="result.train.summary.mean_cagr !== null">
            {{ t('detail.meanCagr') }}: {{ formatPercent(result.train.summary.mean_cagr, locale) }}
          </p>
        </section>
        <section>
          <h2>{{ t('oos.test') }}</h2>
          <p class="period-results__value">{{ formatPercent(result.test.summary.mean_total_return, locale) }}</p>
          <p v-if="result.test.summary.mean_cagr !== null">
            {{ t('detail.meanCagr') }}: {{ formatPercent(result.test.summary.mean_cagr, locale) }}
          </p>
        </section>
        <section>
          <h2>{{ t('oos.deltaTrainTest') }}</h2>
          <p class="period-results__value" data-testid="oos-delta">{{ formatR(result.comparison.delta_train_test, locale) }}</p>
        </section>
      </div>
    </template>
  </div>
</template>
