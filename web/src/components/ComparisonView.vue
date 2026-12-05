<script setup lang="ts">
// S1.1–S1.2 (docs/stage-0/06-ux-prototypes.md): comparable after-tax yields
// for one amount and horizon. The order and every number come from the
// backend; this view only displays them. Null values render as `—` with the
// machine reason — never as zero.
import { computed, ref } from 'vue'
import { compareInstruments, earlyExitScenario } from '../api'
import { formatNumber, formatPercent } from '../format'
import { usePreferences } from '../preferences'
import type {
  ComparisonInstrumentKind,
  ComparisonMetric,
  ComparisonRequestPayload,
  ComparisonResponse,
  ComparisonRow,
  EarlyExitRequestPayload,
  EarlyExitResponse,
} from '../types'
import InfoNote from './InfoNote.vue'

const { t, locale } = usePreferences()

const amount = ref('100000')
const startDate = ref('')
const endDate = ref('')
const kindDeposit = ref(true)
const kindOfz = ref(true)
const kindMetal = ref(true)
const metric = ref<ComparisonMetric>('net_return')
const inflationRate = ref('')
const inflationKind = ref<'actual' | 'forecast'>('actual')

const loading = ref(false)
const errorMessage = ref('')
const result = ref<ComparisonResponse | null>(null)

// S1.3: early exit as a what-if scenario. Inputs are entered explicitly;
// no sale or closure is executed.
const earlyKind = ref<ComparisonInstrumentKind>('deposit')
const earlyFields = ref({
  principal: '',
  early_redemption_amount: '',
  quantity: '',
  remaining_face: '',
  scenario_clean_price_percent: '',
  scenario_accrued_per_unit: '',
  initial_outflow: '',
  buy_ask: '',
  scenario_bid: '',
  fee_amount: '',
  tax_amount: '',
})
const earlyLoading = ref(false)
const earlyError = ref('')
const earlyResult = ref<EarlyExitResponse | null>(null)

function optionalField(value: string): string | undefined {
  const trimmed = value.trim()
  return trimmed === '' ? undefined : trimmed
}

async function submitEarlyExit() {
  earlyError.value = ''
  const fields = earlyFields.value
  const payload: EarlyExitRequestPayload = { kind: earlyKind.value }
  const optional = Object.fromEntries(
    Object.entries(fields)
      .map(([name, value]) => [name, optionalField(value)])
      .filter(([, value]) => value !== undefined),
  )
  Object.assign(payload, optional)
  earlyLoading.value = true
  try {
    earlyResult.value = await earlyExitScenario(payload)
  } catch (error) {
    earlyResult.value = null
    earlyError.value = error instanceof Error ? error.message : String(error)
  } finally {
    earlyLoading.value = false
  }
}

function formatEarlyValue(value: string | null): string {
  if (value === null) return '—'
  return formatNumber(Number(value), locale.value, 8)
}

const selectedKinds = computed<ComparisonInstrumentKind[]>(() => {
  const kinds: ComparisonInstrumentKind[] = []
  if (kindDeposit.value) kinds.push('deposit')
  if (kindOfz.value) kinds.push('ofz')
  if (kindMetal.value) kinds.push('metal')
  return kinds
})

const metricIsMoney = computed(() => metric.value === 'net_result')

function formatMetricValue(row: ComparisonRow): string {
  const value = result.value ? row.values[result.value.metric] : null
  if (value === null || value === undefined) return '—'
  return metricIsMoney.value
    ? `${formatNumber(Number(value), locale.value, 2)} ₽`
    : formatPercent(Number(value), locale.value)
}

function formatYield(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return formatPercent(Number(value), locale.value)
}

function formatMoney(value: string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `${formatNumber(Number(value), locale.value, 2)} ₽`
}

function statusLabel(row: ComparisonRow): string {
  if (row.status === 'ok') return t('compare.statusOk')
  if (row.status === 'error') return t('compare.statusError')
  return t('compare.statusUnavailable')
}

function kindLabel(kind: ComparisonInstrumentKind): string {
  if (kind === 'deposit') return t('compare.kindDeposit')
  if (kind === 'ofz') return t('compare.kindOfz')
  return t('compare.kindMetal')
}

async function submit() {
  errorMessage.value = ''
  if (!startDate.value || !endDate.value) {
    errorMessage.value = t('compare.missingDates')
    return
  }
  if (selectedKinds.value.length === 0) {
    errorMessage.value = t('compare.missingKinds')
    return
  }
  const payload: ComparisonRequestPayload = {
    amount: amount.value,
    start_date: startDate.value,
    end_date: endDate.value,
    kinds: selectedKinds.value,
    metric: metric.value,
  }
  if (inflationRate.value.trim() !== '') {
    payload.inflation_rate = inflationRate.value.trim()
    payload.inflation_kind = inflationKind.value
  }
  loading.value = true
  try {
    result.value = await compareInstruments(payload)
  } catch (error) {
    result.value = null
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="comparison-view" aria-labelledby="compare-title">
    <h1 id="compare-title">{{ t('compare.title') }}</h1>
    <p class="panel-description">{{ t('compare.intro') }}</p>
    <InfoNote :title="t('compare.warning')" tone="warning" />

    <form class="comparison-controls" data-testid="compare-form" @submit.prevent="submit">
      <label>
        {{ t('compare.amount') }}
        <input v-model="amount" type="text" inputmode="decimal" required />
      </label>
      <label>
        {{ t('compare.startDate') }}
        <input v-model="startDate" type="date" required />
      </label>
      <label>
        {{ t('compare.endDate') }}
        <input v-model="endDate" type="date" required />
      </label>
      <fieldset>
        <legend>{{ t('compare.kinds') }}</legend>
        <label><input v-model="kindDeposit" type="checkbox" /> {{ t('compare.kindDeposit') }}</label>
        <label><input v-model="kindOfz" type="checkbox" /> {{ t('compare.kindOfz') }}</label>
        <label><input v-model="kindMetal" type="checkbox" /> {{ t('compare.kindMetal') }}</label>
      </fieldset>
      <label>
        {{ t('compare.metric') }}
        <select v-model="metric">
          <option value="net_return">{{ t('compare.metricNetReturn') }}</option>
          <option value="net_result">{{ t('compare.metricNetResult') }}</option>
          <option value="ytm">{{ t('compare.metricYtm') }}</option>
        </select>
      </label>
      <label>
        {{ t('compare.inflationRate') }}
        <input v-model="inflationRate" type="text" inputmode="decimal" placeholder="0.05" />
      </label>
      <label>
        {{ t('compare.inflationKind') }}
        <select v-model="inflationKind" :disabled="inflationRate.trim() === ''">
          <option value="actual">{{ t('compare.inflationActual') }}</option>
          <option value="forecast">{{ t('compare.inflationForecast') }}</option>
        </select>
      </label>
      <button type="submit" :disabled="loading">
        {{ loading ? t('compare.loading') : t('compare.submit') }}
      </button>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <template v-if="result">
      <section v-if="result.ranked.length" aria-labelledby="compare-ranked">
        <h2 id="compare-ranked">{{ t('compare.rankedTitle') }}</h2>
        <table class="comparison-table">
          <thead>
            <tr>
              <th scope="col">{{ t('compare.colRank') }}</th>
              <th scope="col">{{ t('compare.colInstrument') }}</th>
              <th scope="col">{{ t('compare.colKind') }}</th>
              <th scope="col">{{ t('compare.colMetric') }}</th>
              <th scope="col">{{ t('compare.colNominal') }}</th>
              <th scope="col">{{ t('compare.colReal') }}</th>
              <th scope="col">{{ t('compare.colNetResult') }}</th>
              <th scope="col">{{ t('compare.colStatus') }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="row in result.ranked" :key="row.instrument_key">
              <tr :data-testid="`ranked-${row.instrument_key}`">
                <td>{{ row.rank }}</td>
                <td>
                  {{ row.title }}
                  <span v-if="row.scenario" class="scenario-badge">{{ t('compare.scenario') }}</span>
                </td>
                <td>{{ kindLabel(row.kind) }}</td>
                <td>{{ formatMetricValue(row) }}</td>
                <td>{{ formatYield(row.values.net_return) }}</td>
                <td>
                  {{ formatYield(row.values.real_return) }}
                  <span v-if="row.values.real_return === null || row.values.real_return === undefined" class="reason-text">
                    ({{ t('compare.inflationUnknown') }})
                  </span>
                  <span v-else-if="row.inflation_kind === 'forecast'" class="reason-text">
                    ({{ t('compare.inflationForecast') }})
                  </span>
                </td>
                <td>{{ formatMoney(row.values.net_result) }}</td>
                <td>{{ statusLabel(row) }}</td>
              </tr>
              <tr class="explanation-row">
                <td colspan="8">
                  <details :data-testid="`explanation-${row.instrument_key}`">
                    <summary>{{ t('compare.explanation') }}</summary>
                    <div class="explanation-body">
                      <section>
                        <h3>{{ t('compare.conditionsTitle') }}</h3>
                        <dl>
                          <dt>{{ t('compare.condAmount') }}</dt>
                          <dd>{{ row.explanation.conditions.amount }} {{ row.explanation.conditions.currency }}</dd>
                          <dt>{{ t('compare.condDates') }}</dt>
                          <dd>{{ row.explanation.conditions.start_date }} — {{ row.explanation.conditions.end_date }}</dd>
                          <dt>{{ t('compare.horizonDays') }}</dt>
                          <dd>{{ row.horizon_days }}</dd>
                          <dt>{{ t('compare.condTax') }}</dt>
                          <dd>{{ row.explanation.conditions.tax_regime }}</dd>
                        </dl>
                      </section>
                      <section v-if="row.explanation.costs">
                        <h3>{{ t('compare.costsTitle') }}</h3>
                        <dl>
                          <dt>{{ t('compare.costFees') }}</dt>
                          <dd>{{ formatMoney(row.explanation.costs.fees) }}</dd>
                          <dt>{{ t('compare.costTax') }}</dt>
                          <dd>{{ formatMoney(row.explanation.costs.tax) }}</dd>
                          <dt>{{ t('compare.costSpread') }}</dt>
                          <dd>{{ formatMoney(row.explanation.costs.spread) }}</dd>
                          <dt>{{ t('compare.costTotal') }}</dt>
                          <dd>{{ formatMoney(row.explanation.costs.total) }}</dd>
                        </dl>
                      </section>
                      <section v-if="Object.keys(row.guaranteed).length">
                        <h3>{{ t('compare.guaranteedTitle') }}</h3>
                        <dl>
                          <template v-for="(value, name) in row.guaranteed" :key="name">
                            <dt>{{ name }}</dt>
                            <dd>{{ formatMoney(value) }}</dd>
                          </template>
                        </dl>
                      </section>
                      <section>
                        <h3>{{ t('compare.assumptionsTitle') }}</h3>
                        <ul>
                          <li v-for="assumption in row.explanation.assumptions" :key="assumption">{{ assumption }}</li>
                        </ul>
                      </section>
                      <section>
                        <h3>{{ t('compare.risksTitle') }}</h3>
                        <ul>
                          <li v-for="risk in row.explanation.risks" :key="risk">{{ risk }}</li>
                        </ul>
                      </section>
                      <section>
                        <h3>{{ t('compare.sourcesTitle') }}</h3>
                        <dl>
                          <dt>{{ t('compare.method') }}</dt>
                          <dd>{{ row.explanation.method_id ?? '—' }} v{{ row.explanation.method_version ?? '—' }}</dd>
                          <dt>{{ t('compare.taxRule') }}</dt>
                          <dd>{{ row.explanation.tax_rule_version ?? '—' }}</dd>
                          <template v-if="row.explanation.provenance">
                            <dt>{{ t('compare.source') }}</dt>
                            <dd>{{ row.explanation.provenance.source_code }}</dd>
                            <dt>{{ t('compare.asOf') }}</dt>
                            <dd>{{ row.explanation.provenance.as_of }}</dd>
                            <dt>{{ t('compare.receivedAt') }}</dt>
                            <dd>{{ row.explanation.updated_at ?? row.explanation.provenance.received_at }}</dd>
                            <dt>{{ t('compare.snapshotVersion') }}</dt>
                            <dd>{{ row.explanation.provenance.snapshot_version }}</dd>
                            <dt>{{ t('compare.normalizationVersion') }}</dt>
                            <dd>{{ row.explanation.provenance.normalization_version }}</dd>
                          </template>
                        </dl>
                        <p v-if="!row.explanation.provenance_complete" class="reason-text">
                          {{ t('compare.provenanceIncomplete') }}
                        </p>
                      </section>
                    </div>
                  </details>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </section>

      <section v-if="result.insufficient.length" aria-labelledby="compare-insufficient">
        <h2 id="compare-insufficient">{{ t('compare.insufficientTitle') }}</h2>
        <p class="panel-description">{{ t('compare.insufficientHint') }}</p>
        <ul class="insufficient-list">
          <li v-for="row in result.insufficient" :key="row.instrument_key" :data-testid="`insufficient-${row.instrument_key}`">
            <strong>{{ row.title }}</strong> — {{ kindLabel(row.kind) }}:
            <code>{{ row.reasons.join(', ') }}</code>
            <span v-if="row.explanation.updated_at" class="reason-text">
              ({{ t('compare.receivedAt') }}: {{ row.explanation.updated_at }})
            </span>
          </li>
        </ul>
      </section>

      <p v-if="!result.ranked.length && !result.insufficient.length" class="panel-description">
        {{ t('compare.noInstruments') }}
      </p>
    </template>
    <p v-else-if="!loading" class="panel-description">{{ t('compare.empty') }}</p>

    <section class="early-exit" aria-labelledby="early-exit-title">
      <h2 id="early-exit-title">{{ t('compare.earlyTitle') }}</h2>
      <p class="panel-description">{{ t('compare.earlyHint') }}</p>
      <InfoNote :title="t('compare.earlyWarning')" tone="warning" />
      <form class="comparison-controls" data-testid="early-exit-form" @submit.prevent="submitEarlyExit">
        <label>
          {{ t('compare.earlyKind') }}
          <select v-model="earlyKind">
            <option value="deposit">{{ t('compare.kindDeposit') }}</option>
            <option value="ofz">{{ t('compare.kindOfz') }}</option>
            <option value="metal">{{ t('compare.kindMetal') }}</option>
          </select>
        </label>
        <template v-if="earlyKind === 'deposit'">
          <label>
            {{ t('compare.earlyPrincipal') }}
            <input v-model="earlyFields.principal" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyRedemption') }}
            <input v-model="earlyFields.early_redemption_amount" type="text" inputmode="decimal" />
          </label>
        </template>
        <template v-else-if="earlyKind === 'ofz'">
          <label>
            {{ t('compare.earlyQuantity') }}
            <input v-model="earlyFields.quantity" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyRemainingFace') }}
            <input v-model="earlyFields.remaining_face" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyScenarioPrice') }}
            <input v-model="earlyFields.scenario_clean_price_percent" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyAccrued') }}
            <input v-model="earlyFields.scenario_accrued_per_unit" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyInitialOutflow') }}
            <input v-model="earlyFields.initial_outflow" type="text" inputmode="decimal" />
          </label>
        </template>
        <template v-else>
          <label>
            {{ t('compare.earlyQuantity') }}
            <input v-model="earlyFields.quantity" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyBuyAsk') }}
            <input v-model="earlyFields.buy_ask" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('compare.earlyScenarioBid') }}
            <input v-model="earlyFields.scenario_bid" type="text" inputmode="decimal" />
          </label>
        </template>
        <label>
          {{ t('compare.earlyFee') }}
          <input v-model="earlyFields.fee_amount" type="text" inputmode="decimal" />
        </label>
        <label>
          {{ t('compare.earlyTax') }}
          <input v-model="earlyFields.tax_amount" type="text" inputmode="decimal" :placeholder="t('compare.earlyTaxHint')" />
        </label>
        <button type="submit" :disabled="earlyLoading">
          {{ earlyLoading ? t('compare.loading') : t('compare.earlySubmit') }}
        </button>
      </form>
      <p v-if="earlyError" class="error-text" role="alert">{{ earlyError }}</p>
      <section v-if="earlyResult" data-testid="early-exit-result" aria-live="polite">
        <h3>{{ t('compare.earlyResultTitle') }}</h3>
        <dl>
          <dt>{{ t('compare.method') }}</dt>
          <dd>{{ earlyResult.method_id }} v{{ earlyResult.method_version }}</dd>
          <dt>{{ t('compare.colStatus') }}</dt>
          <dd>{{ earlyResult.status }}</dd>
          <template v-if="earlyResult.reason">
            <dt>{{ t('compare.earlyReason') }}</dt>
            <dd><code>{{ earlyResult.reason }}</code><span v-if="earlyResult.field"> ({{ earlyResult.field }})</span></dd>
          </template>
          <template v-for="(value, name) in earlyResult.values" :key="name">
            <dt>{{ name }}</dt>
            <dd>{{ formatEarlyValue(value) }}</dd>
          </template>
        </dl>
      </section>
    </section>
  </section>
</template>
