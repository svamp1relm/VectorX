<script setup lang="ts">
// Savings pilot (step 2): the form collects one amount and two dates, plus an
// optional renewal offer. Comparison, sorting, statuses and explanations are
// backend-only; this component only formats and displays the result.
import { computed, ref } from 'vue'
import { compareSavingsPilot } from '../api'
import { usePreferences } from '../preferences'
import type {
  SavingsComparisonResponse,
  SavingsComparisonRow,
} from '../types'

const { locale, t } = usePreferences()

const amount = ref('100 000')
const openingDate = ref(new Date().toISOString().slice(0, 10))
const availableBy = ref(new Date().toISOString().slice(0, 10))

const manualEnabled = ref(true)
const manualBank = ref('Мой банк')
const manualProduct = ref('Продление')
const manualRatePercent = ref('18')
const manualTermDays = ref('365')
const manualAccrual = ref<'simple' | 'monthly_capitalization'>('simple')
const manualPayout = ref<'maturity_date' | 'next_business_day'>('maturity_date')
const manualFee = ref('0')

const loading = ref(false)
const errorMessage = ref('')
const result = ref<SavingsComparisonResponse | null>(null)

const hasResults = computed(
  () =>
    result.value !== null &&
    (result.value.groups.length > 0 || result.value.unavailable.length > 0),
)

function normalizeDecimal(raw: string): string | null {
  const normalized = raw.replace(/[\s\u00A0\u202F]/g, '').replace(',', '.')
  if (!/^\d+(?:\.\d+)?$/.test(normalized)) return null
  return normalized
}

function percentToRate(raw: string): string | null {
  const normalized = normalizeDecimal(raw)
  if (normalized === null) return null
  const [whole, fraction = ''] = normalized.split('.')
  const digits = `${whole}${fraction}`
  const point = digits.length - fraction.length - 2
  if (point <= 0) {
    return `0.${'0'.repeat(-point)}${digits}`
  }
  return `${digits.slice(0, point)}.${digits.slice(point)}`
}

function formatMoney(value: string | null): string {
  if (value === null) return '—'
  const [integer, fraction = '00'] = value.split('.')
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
  const decimals = (fraction + '00').slice(0, 2)
  return `${grouped},${decimals}`
}

function formatDate(value: string | null): string {
  if (value === null) return '—'
  const [year, month, day] = value.split('-')
  return `${day}.${month}.${year}`
}

function offerTitle(row: SavingsComparisonRow): string {
  return `${row.bank_name} — ${row.product_name}`
}

function reasonText(reason: string): string {
  const ru: Record<string, string> = {
    TAX_NOT_CALCULATED: 'Налог не рассчитан: показана сумма до налога',
    AMOUNT_OUT_OF_RANGE: 'Сумма вне границ предложения',
    MATURITY_AFTER_AVAILABLE_BY: 'Окончание позже нужной даты',
    PAYOUT_DATE_UNKNOWN: 'Дата доступности денег неизвестна',
    PAYOUT_RULE_UNSUPPORTED: 'Правило выплаты не поддерживается',
    UNSUPPORTED_TERMS: 'Договорные условия не поддерживаются',
    FIELD_REQUIRED: 'Недостаточно данных',
    STALE: 'Данные просрочены',
    QUARANTINED: 'Данные в карантине',
  }
  const en: Record<string, string> = {
    TAX_NOT_CALCULATED: 'Tax is not calculated; the amount is before tax',
    AMOUNT_OUT_OF_RANGE: 'Amount is outside offer limits',
    MATURITY_AFTER_AVAILABLE_BY: 'Maturity is after the required date',
    PAYOUT_DATE_UNKNOWN: 'Funds availability date is unknown',
    PAYOUT_RULE_UNSUPPORTED: 'Payout rule is unsupported',
    UNSUPPORTED_TERMS: 'Contract terms are unsupported',
    FIELD_REQUIRED: 'Insufficient data',
    STALE: 'Data is stale',
    QUARANTINED: 'Data is quarantined',
  }
  return (locale.value === 'ru' ? ru : en)[reason] ?? reason
}

async function submit() {
  errorMessage.value = ''
  const normalizedAmount = normalizeDecimal(amount.value)
  if (normalizedAmount === null) {
    errorMessage.value =
      locale.value === 'ru'
        ? 'Введите сумму числом, например 100 000,50'
        : 'Enter the amount as a number, for example 100,000.50'
    return
  }
  if (availableBy.value < openingDate.value) {
    errorMessage.value =
      locale.value === 'ru'
        ? 'Дата доступности денег не может быть раньше даты открытия'
        : 'The availability date cannot be before the opening date'
    return
  }

  const manualRate = percentToRate(manualRatePercent.value)
  const manualFeeAmount = normalizeDecimal(manualFee.value)
  const termDays = Number.parseInt(manualTermDays.value, 10)
  if (manualEnabled.value && (manualRate === null || manualFeeAmount === null || !Number.isInteger(termDays) || termDays <= 0)) {
    errorMessage.value =
      locale.value === 'ru'
        ? 'Проверьте ставку, срок и комиссию предложения банка'
        : 'Check the bank offer rate, term and fee'
    return
  }

  loading.value = true
  try {
    result.value = await compareSavingsPilot({
      amount: normalizedAmount,
      opening_date: openingDate.value,
      available_by: availableBy.value,
      manual_offer: manualEnabled.value
        ? {
            bank_name: manualBank.value,
            product_name: manualProduct.value,
            annual_rate: manualRate!,
            year_basis: 365,
            term_days: termDays,
            accrual_method: manualAccrual.value,
            payout_date_rule: manualPayout.value,
            fee_amount: manualFeeAmount,
            capitalization:
              manualAccrual.value === 'monthly_capitalization'
                ? {
                    frequency: 'monthly',
                    calendar_rule: 'calendar_month',
                    month_end_rule: 'clamp_to_month_end',
                    last_partial_period: 'actual_days',
                  }
                : null,
            rounding: { decimal_places: 2, mode: 'half_up' },
          }
        : null,
    })
  } catch (error) {
    result.value = null
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="savings-view">
    <div class="page-intro">
      <p class="eyebrow">{{ t('savings.eyebrow') }}</p>
      <h1>{{ t('savings.title') }}</h1>
      <p class="page-intro__lead">{{ t('savings.intro') }}</p>
    </div>

    <form class="savings-form" data-testid="savings-form" @submit.prevent="submit">
      <label>
        <span>{{ t('savings.amount') }}</span>
        <input
          v-model="amount"
          inputmode="decimal"
          autocomplete="off"
          placeholder="100 000,50"
          required
        />
      </label>
      <label>
        <span>{{ t('savings.openingDate') }}</span>
        <input v-model="openingDate" type="date" required />
      </label>
      <label>
        <span>{{ t('savings.availableBy') }}</span>
        <input v-model="availableBy" type="date" required />
      </label>

      <button class="primary-action" type="submit" :disabled="loading">
        {{ loading ? t('savings.loading') : t('savings.compare') }}
      </button>

      <fieldset class="savings-manual">
        <legend>{{ t('savings.manualTitle') }}</legend>
        <label class="checkbox">
          <input v-model="manualEnabled" type="checkbox" />
          <span>{{ t('savings.manualEnabled') }}</span>
        </label>
        <template v-if="manualEnabled">
          <label>
            <span>{{ t('savings.bank') }}</span>
            <input v-model="manualBank" type="text" required />
          </label>
          <label>
            <span>{{ t('savings.product') }}</span>
            <input v-model="manualProduct" type="text" required />
          </label>
          <label>
            <span>{{ t('savings.ratePercent') }}</span>
            <input v-model="manualRatePercent" inputmode="decimal" required />
          </label>
          <label>
            <span>{{ t('savings.termDays') }}</span>
            <input v-model="manualTermDays" inputmode="numeric" required />
          </label>
          <label>
            <span>{{ t('savings.accrual') }}</span>
            <select v-model="manualAccrual">
              <option value="simple">{{ t('savings.accrual.simple') }}</option>
              <option value="monthly_capitalization">{{ t('savings.accrual.monthly') }}</option>
            </select>
          </label>
          <label>
            <span>{{ t('savings.payout') }}</span>
            <select v-model="manualPayout">
              <option value="maturity_date">{{ t('savings.payout.maturity') }}</option>
              <option value="next_business_day">{{ t('savings.payout.nextBusinessDay') }}</option>
            </select>
          </label>
          <label>
            <span>{{ t('savings.fee') }}</span>
            <input v-model="manualFee" inputmode="decimal" required />
          </label>
        </template>
      </fieldset>
    </form>

    <p v-if="errorMessage" role="alert" class="error-state">{{ errorMessage }}</p>

    <template v-if="result">
      <p v-for="note in result.notes" :key="note" class="reason-text">{{ note }}</p>

      <div v-if="!hasResults" class="empty-state">
        <h2>{{ t('savings.empty') }}</h2>
      </div>

      <section
        v-for="group in result.groups"
        :key="group.maturity_date"
        class="savings-group"
        :data-testid="`savings-group-${group.maturity_date}`"
      >
        <h2>{{ t('savings.maturity') }}: {{ formatDate(group.maturity_date) }}</h2>
        <div class="table-scroll">
          <table class="comparison-table">
            <caption>{{ t('savings.groups') }}</caption>
            <thead>
              <tr>
                <th>{{ t('savings.offer') }}</th>
                <th>{{ t('savings.ending') }}</th>
                <th>{{ t('savings.income') }}</th>
                <th>{{ t('savings.available') }}</th>
                <th>{{ t('savings.source') }}</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="row in group.rows" :key="row.offer_key">
                <tr :data-testid="`savings-row-${row.offer_key}`">
                  <td>
                    <strong>{{ offerTitle(row) }}</strong>
                    <span v-if="row.entered_by_user" class="scenario-badge">
                      {{ t('savings.enteredByYou') }}
                    </span>
                    <p v-for="reason in row.reasons" :key="reason" class="reason-text">
                      {{ reasonText(reason) }}
                    </p>
                  </td>
                  <td>{{ formatMoney(row.values.ending_amount_before_tax) }}</td>
                  <td>{{ formatMoney(row.values.income_before_tax) }}</td>
                  <td>{{ formatDate(row.funds_available_date) }}</td>
                  <td>
                    <template v-if="row.provenance">
                      {{ row.provenance.source_code }}<br />
                      {{ formatDate(row.checked_at) }}
                    </template>
                    <template v-else>—</template>
                  </td>
                </tr>
                <tr class="explanation-row">
                  <td colspan="5">
                    <details>
                      <summary>{{ t('savings.details') }}</summary>
                      <div class="explanation-body">
                        <div>
                          <h3>{{ t('savings.reasons') }}</h3>
                          <p v-for="reason in row.reasons" :key="reason" class="reason-text">
                            {{ reasonText(reason) }}
                          </p>
                          <h3>{{ t('savings.earlyRedemption') }}</h3>
                          <code>{{ row.early_redemption_terms ?? '—' }}</code>
                        </div>
                        <div>
                          <h3>{{ row.explanation.method_id }}</h3>
                          <p class="reason-text">
                            {{ row.explanation.method_id }} /
                            {{ row.explanation.method_version }}
                          </p>
                          <dl>
                            <dt>{{ t('savings.ending') }}</dt>
                            <dd>{{ formatMoney(row.values.ending_amount_before_tax) }}</dd>
                            <dt>{{ t('savings.fee') }}</dt>
                            <dd>{{ formatMoney(row.values.fees) }}</dd>
                          </dl>
                          <p v-for="item in row.explanation.assumptions" :key="item" class="reason-text">
                            {{ item }}
                          </p>
                        </div>
                      </div>
                    </details>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="result.unavailable.length" class="savings-unavailable">
        <h2>{{ t('savings.unavailable') }}</h2>
        <ul>
          <li v-for="row in result.unavailable" :key="row.offer_key">
            <strong>{{ offerTitle(row) }}</strong>
            <p class="reason-text">{{ row.reasons.map(reasonText).join('; ') }}</p>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>
