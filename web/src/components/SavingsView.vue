<script setup lang="ts">
// Savings pilot (steps 2–4): comparison, recorded deposits and in-app maturity
// reminders. All monetary calculations, applicability checks, sorting and
// lifecycle rules are backend-only.
import { computed, onMounted, ref } from 'vue'
import {
  closeSavingsDeposit,
  compareSavingsPilot,
  correctSavingsDeposit,
  createSavingsDeposit,
  extendSavingsDeposit,
  getSavingsNotificationPreference,
  listSavingsDeposits,
  listSavingsNotifications,
  markSavingsNotificationRead,
  setSavingsNotificationPreference,
} from '../api'
import { usePreferences } from '../preferences'
import type {
  SavingsComparisonResponse,
  SavingsComparisonRow,
  SavingsDeposit,
  SavingsDepositPayload,
  SavingsNotification,
  SavingsNotificationPreference,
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

const deposits = ref<SavingsDeposit[]>([])
const depositsLoading = ref(true)
const depositErrorMessage = ref('')
const notifications = ref<SavingsNotification[]>([])
const notificationsLoading = ref(true)
const notificationErrorMessage = ref('')
const notificationPreference = ref<SavingsNotificationPreference>({
  enabled: false,
  updated_at: null,
})
const notificationSaving = ref(false)
type RecordMode = 'create' | 'edit' | 'close' | 'extend'
const recordMode = ref<RecordMode | null>(null)
const recordId = ref<number | null>(null)
const recordBank = ref('')
const recordProduct = ref('')
const recordAmount = ref('')
const recordOpening = ref('')
const recordMaturity = ref('')
const recordClosedOn = ref('')
const recordTermsId = ref<number | null>(null)
const recordNote = ref('')
const recordRequestKey = ref('')
const recordSaving = ref(false)

const activeDeposits = computed(() =>
  deposits.value.filter((deposit) => deposit.status === 'active'),
)
const overdueDeposits = computed(() =>
  activeDeposits.value.filter((deposit) => deposit.maturity_state === 'overdue'),
)
const upcomingDeposits = computed(() =>
  activeDeposits.value.filter((deposit) => deposit.maturity_state !== 'overdue'),
)
const closedDeposits = computed(() =>
  deposits.value.filter((deposit) => deposit.status !== 'active'),
)
const nearestDeposit = computed(() => activeDeposits.value[0] ?? null)
const activeNotifications = computed(() =>
  notifications.value.filter((notification) => notification.status === 'active'),
)
const recordFormVisible = computed(() => recordMode.value !== null)
const recordFormTitle = computed(() => {
  if (recordMode.value === 'edit') return t('savings.deposit.form.edit')
  if (recordMode.value === 'close') return t('savings.deposit.form.close')
  if (recordMode.value === 'extend') return t('savings.deposit.form.extend')
  return t('savings.deposit.form.create')
})
const recordSubmitLabel = computed(() => {
  if (recordMode.value === 'edit') return t('savings.deposit.form.save')
  if (recordMode.value === 'close') return t('savings.deposit.form.closeConfirm')
  if (recordMode.value === 'extend') return t('savings.deposit.form.extendConfirm')
  return t('savings.deposit.form.createConfirm')
})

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
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
  const decimals = (fraction + '00').slice(0, 2)
  return `${grouped},${decimals}`
}

function formatAmountInput(value: string): string {
  const normalized = normalizeDecimal(value)
  if (normalized === null) return value
  const [integer, fraction = ''] = normalized.split('.')
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
  const significant = fraction.replace(/0+$/, '')
  return significant ? `${grouped},${significant}` : grouped
}

function formatDate(value: string | null): string {
  if (value === null) return '—'
  const [year, month, day] = value.split('-')
  return `${day}.${month}.${year}`
}

function offerTitle(row: SavingsComparisonRow): string {
  return `${row.bank_name} — ${row.product_name}`
}

function depositTitle(deposit: SavingsDeposit): string {
  return deposit.product_name
    ? `${deposit.bank_name} — ${deposit.product_name}`
    : deposit.bank_name
}

function maturityStateText(deposit: SavingsDeposit): string {
  if (deposit.status === 'closed') return t('savings.deposit.closed')
  if (deposit.status === 'extended') return t('savings.deposit.extended')
  if (deposit.maturity_state === 'overdue') return t('savings.deposit.overdue')
  if (deposit.maturity_state === 'today') return t('savings.deposit.today')
  if (deposit.maturity_state === 'unknown') return t('savings.deposit.unknown')
  return t('savings.deposit.upcoming')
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

function earlyRedemptionText(terms: Record<string, unknown> | null): string {
  if (terms === null) return '—'
  if (terms.interest !== 'lost' || terms.principal !== 'returned') {
    return JSON.stringify(terms)
  }
  const base =
    locale.value === 'ru'
      ? 'Проценты теряются, основная сумма возвращается'
      : 'Interest is lost, principal is returned'
  if (terms.confirmed === true) {
    return `${base} (${locale.value === 'ru' ? 'условие подтверждено' : 'confirmed'})`
  }
  if (terms.confirmed === false) {
    return `${base} (${locale.value === 'ru' ? 'условие не подтверждено' : 'not confirmed'})`
  }
  return base
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

function laterDate(first: string, second: string | null): string {
  return second !== null && second > first ? second : first
}

async function loadDeposits() {
  depositsLoading.value = true
  depositErrorMessage.value = ''
  try {
    deposits.value = await listSavingsDeposits(true)
  } catch (error) {
    depositErrorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    depositsLoading.value = false
  }
}

async function loadNotifications() {
  notificationsLoading.value = true
  notificationErrorMessage.value = ''
  try {
    const [preference, events] = await Promise.all([
      getSavingsNotificationPreference(),
      listSavingsNotifications(),
    ])
    notificationPreference.value = preference
    notifications.value = events
  } catch (error) {
    notificationErrorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    notificationsLoading.value = false
  }
}

async function toggleNotifications() {
  notificationSaving.value = true
  notificationErrorMessage.value = ''
  const enabled = !notificationPreference.value.enabled
  try {
    notificationPreference.value = await setSavingsNotificationPreference(enabled)
    notifications.value = await listSavingsNotifications()
  } catch (error) {
    notificationErrorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    notificationSaving.value = false
  }
}

async function markNotificationRead(notification: SavingsNotification) {
  notificationSaving.value = true
  notificationErrorMessage.value = ''
  try {
    const updated = await markSavingsNotificationRead(notification.id)
    notifications.value = notifications.value.map((item) =>
      item.id === updated.id ? updated : item,
    )
  } catch (error) {
    notificationErrorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    notificationSaving.value = false
  }
}

onMounted(() => {
  void loadDeposits()
  void loadNotifications()
})

function focusComparison() {
  const form = document.querySelector('[data-testid="savings-form"]') as HTMLElement | null
  form?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  form?.focus({ preventScroll: true })
}

function compareAgain(deposit: SavingsDeposit) {
  amount.value = formatAmountInput(deposit.amount)
  const renewalDate = laterDate(today(), deposit.maturity_date)
  openingDate.value = renewalDate
  availableBy.value = renewalDate
  recordMode.value = null
  focusComparison()
}

function openNotificationComparison(notification: SavingsNotification) {
  compareAgain(notification.deposit)
}

function openRecordForm(mode: RecordMode, deposit?: SavingsDeposit) {
  recordMode.value = mode
  recordId.value = deposit?.id ?? null
  recordBank.value = deposit?.bank_name ?? ''
  recordProduct.value = deposit?.product_name ?? ''
  recordAmount.value = deposit ? formatAmountInput(deposit.amount) : amount.value
  recordOpening.value = deposit?.opening_date ?? openingDate.value
  recordMaturity.value = deposit?.maturity_date ?? ''
  recordClosedOn.value = ''
  recordTermsId.value = deposit?.deposit_terms_id ?? null
  recordNote.value = ''
  recordRequestKey.value = mode === 'create' || mode === 'extend' ? newRequestKey() : ''
}

function recordFromComparison(row: SavingsComparisonRow) {
  recordMode.value = 'create'
  recordId.value = null
  recordBank.value = row.bank_name
  recordProduct.value = row.product_name
  recordAmount.value = result.value
    ? formatAmountInput(result.value.request.amount)
    : amount.value
  recordOpening.value = result.value?.request.opening_date ?? openingDate.value
  recordMaturity.value = row.maturity_date ?? ''
  recordClosedOn.value = ''
  recordTermsId.value = row.deposit_terms_id
  recordNote.value = ''
  recordRequestKey.value = newRequestKey()
}

function newRequestKey(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `savings-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function closeRecordForm() {
  recordMode.value = null
}

async function submitDeposit() {
  if (recordMode.value === null) return
  depositErrorMessage.value = ''
  const normalizedAmount = normalizeDecimal(recordAmount.value)
  const needsAmount = recordMode.value !== 'close'
  if (needsAmount && normalizedAmount === null) {
    depositErrorMessage.value =
      locale.value === 'ru'
        ? 'Введите сумму вклада числом, например 100 000,50'
        : 'Enter the deposit amount as a number, for example 100,000.50'
    return
  }
  if (needsAmount && !recordBank.value.trim()) {
    depositErrorMessage.value =
      locale.value === 'ru' ? 'Укажите банк' : 'Enter the bank'
    return
  }
  if (
    (recordMode.value === 'create' || recordMode.value === 'extend') &&
    !recordMaturity.value
  ) {
    depositErrorMessage.value =
      locale.value === 'ru'
        ? 'Укажите дату окончания вклада'
        : 'Enter the deposit maturity date'
    return
  }

  const payload: SavingsDepositPayload = {
    bank_name: recordBank.value.trim(),
    product_name: recordProduct.value.trim(),
    amount: normalizedAmount ?? '0',
    opening_date: recordOpening.value || null,
    maturity_date: recordMaturity.value || null,
    deposit_terms_id: recordTermsId.value,
    note: recordNote.value.trim(),
  }
  if (recordMode.value === 'create' || recordMode.value === 'extend') {
    payload.request_key = recordRequestKey.value
  }

  recordSaving.value = true
  try {
    if (recordMode.value === 'create') {
      await createSavingsDeposit(payload)
    } else if (recordMode.value === 'edit' && recordId.value !== null) {
      await correctSavingsDeposit(recordId.value, payload)
    } else if (recordMode.value === 'close' && recordId.value !== null) {
      await closeSavingsDeposit(recordId.value, {
        confirm: true,
        closed_on: recordClosedOn.value || null,
        reason: recordNote.value.trim(),
      })
    } else if (recordMode.value === 'extend' && recordId.value !== null) {
      await extendSavingsDeposit(recordId.value, payload)
    }
    recordMode.value = null
    await Promise.all([loadDeposits(), loadNotifications()])
  } catch (error) {
    depositErrorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    recordSaving.value = false
  }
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

    <section
      class="savings-home savings-notifications"
      data-testid="savings-notifications"
      aria-labelledby="savings-notifications-title"
    >
      <div class="savings-home__header">
        <div>
          <h2 id="savings-notifications-title">
            {{ t('savings.notifications.title') }}
          </h2>
          <p class="reason-text">{{ t('savings.notifications.note') }}</p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="notificationPreference.enabled"
          :class="{ 'toggle-on': notificationPreference.enabled }"
          :disabled="notificationSaving"
          data-testid="savings-notification-toggle"
          @click="toggleNotifications"
        >
          {{ t('savings.notifications.toggle') }}
        </button>
      </div>

      <p v-if="notificationsLoading" class="reason-text">
        {{ t('savings.notifications.loading') }}
      </p>
      <p v-else-if="notificationErrorMessage" role="alert" class="error-state">
        {{ notificationErrorMessage }}
      </p>
      <p v-else-if="activeNotifications.length === 0" class="reason-text">
        {{ t('savings.notifications.empty') }}
      </p>

      <ul v-else class="deposit-list">
        <li
          v-for="notification in activeNotifications"
          :key="notification.id"
          :data-testid="`savings-notification-${notification.id}`"
        >
          <div>
            <strong>{{ depositTitle(notification.deposit) }}</strong>
            <p class="reason-text">{{ t('savings.notifications.ready') }}</p>
            <p class="reason-text">
              {{ formatMoney(notification.deposit.amount) }} ₽ ·
              {{ t('savings.maturity') }}: {{ formatDate(notification.maturity_date) }}
            </p>
          </div>
          <div class="deposit-list__actions">
            <button
              type="button"
              class="primary-action"
              :data-testid="`open-notification-${notification.id}`"
              @click="openNotificationComparison(notification)"
            >
              {{ t('savings.notifications.openComparison') }}
            </button>
            <button
              type="button"
              :disabled="notificationSaving"
              @click="markNotificationRead(notification)"
            >
              {{ t('savings.notifications.markRead') }}
            </button>
          </div>
        </li>
      </ul>
    </section>

    <section
      class="savings-home"
      data-testid="savings-deposits"
      aria-labelledby="savings-deposits-title"
    >
      <div class="savings-home__header">
        <div>
          <h2 id="savings-deposits-title">{{ t('savings.deposit.title') }}</h2>
          <p v-if="nearestDeposit" class="reason-text">
            {{ t('savings.deposit.nearest') }}:
            {{ formatDate(nearestDeposit.maturity_date) }}
          </p>
          <p v-else class="reason-text">{{ t('savings.deposit.empty') }}</p>
        </div>
        <div class="savings-home__actions">
          <button type="button" @click="focusComparison">
            {{ deposits.length ? t('savings.deposit.compareAgain') : t('savings.compare') }}
          </button>
          <button
            type="button"
            data-testid="add-existing-deposit"
            @click="openRecordForm('create')"
          >
            {{ t('savings.deposit.addExisting') }}
          </button>
        </div>
      </div>

      <p v-if="depositsLoading" class="reason-text">{{ t('savings.deposit.loading') }}</p>
      <p v-else-if="depositErrorMessage" role="alert" class="error-state">
        {{ depositErrorMessage }}
      </p>

      <template v-else>
        <p v-if="nearestDeposit" class="savings-home__summary">
          <strong>{{ depositTitle(nearestDeposit) }}</strong>
          {{ formatMoney(nearestDeposit.amount) }} ₽ ·
          {{ t('savings.maturity') }}: {{ formatDate(nearestDeposit.maturity_date) }}
        </p>

        <ul v-if="overdueDeposits.length" class="deposit-list deposit-list--overdue">
          <li v-for="deposit in overdueDeposits" :key="deposit.id" :data-testid="`deposit-${deposit.id}`">
            <div>
              <strong>{{ depositTitle(deposit) }}</strong>
              <p class="reason-text">{{ t('savings.deposit.checkOutcome') }}</p>
              <p class="reason-text">
                {{ formatMoney(deposit.amount) }} ₽ ·
                {{ t('savings.maturity') }}: {{ formatDate(deposit.maturity_date) }}
              </p>
            </div>
            <div class="deposit-list__actions">
              <button type="button" @click="compareAgain(deposit)">
                {{ t('savings.deposit.compareAgain') }}
              </button>
              <button type="button" @click="openRecordForm('edit', deposit)">
                {{ t('savings.deposit.edit') }}
              </button>
              <button type="button" @click="openRecordForm('close', deposit)">
                {{ t('savings.deposit.close') }}
              </button>
              <button type="button" @click="openRecordForm('extend', deposit)">
                {{ t('savings.deposit.extend') }}
              </button>
            </div>
          </li>
        </ul>

        <ul v-if="upcomingDeposits.length" class="deposit-list">
          <li v-for="deposit in upcomingDeposits" :key="deposit.id" :data-testid="`deposit-${deposit.id}`">
            <div>
              <strong>{{ depositTitle(deposit) }}</strong>
              <p class="reason-text">
                {{ maturityStateText(deposit) }} ·
                {{ formatMoney(deposit.amount) }} ₽ ·
                {{ t('savings.maturity') }}: {{ formatDate(deposit.maturity_date) }}
              </p>
            </div>
            <div class="deposit-list__actions">
              <button type="button" @click="compareAgain(deposit)">
                {{ t('savings.deposit.compareAgain') }}
              </button>
              <button type="button" @click="openRecordForm('edit', deposit)">
                {{ t('savings.deposit.edit') }}
              </button>
              <button type="button" @click="openRecordForm('close', deposit)">
                {{ t('savings.deposit.close') }}
              </button>
              <button type="button" @click="openRecordForm('extend', deposit)">
                {{ t('savings.deposit.extend') }}
              </button>
            </div>
          </li>
        </ul>

        <details v-if="closedDeposits.length" class="deposit-history">
          <summary>{{ t('savings.deposit.history') }}</summary>
          <ul class="deposit-list deposit-list--closed">
            <li v-for="deposit in closedDeposits" :key="deposit.id">
              <div>
                <strong>{{ depositTitle(deposit) }}</strong>
                <p class="reason-text">
                  {{ maturityStateText(deposit) }} ·
                  {{ formatMoney(deposit.amount) }} ₽ ·
                  {{ t('savings.maturity') }}: {{ formatDate(deposit.maturity_date) }}
                </p>
              </div>
            </li>
          </ul>
        </details>
      </template>
    </section>

    <form
      v-if="recordFormVisible"
      class="savings-form savings-deposit-form"
      data-testid="savings-deposit-form"
      aria-labelledby="savings-deposit-form-title"
      @submit.prevent="submitDeposit"
    >
      <h2 id="savings-deposit-form-title">{{ recordFormTitle }}</h2>
      <template v-if="recordMode !== 'close'">
        <label>
          <span>{{ t('savings.bank') }}</span>
          <input v-model="recordBank" type="text" required autocomplete="off" />
        </label>
        <label>
          <span>{{ t('savings.product') }}</span>
          <input v-model="recordProduct" type="text" autocomplete="off" />
        </label>
        <label>
          <span>{{ t('savings.deposit.amount') }}</span>
          <input v-model="recordAmount" inputmode="decimal" required autocomplete="off" />
        </label>
        <label>
          <span>{{ t('savings.deposit.openingDate') }}</span>
          <input v-model="recordOpening" type="date" />
        </label>
        <label>
          <span>{{ t('savings.deposit.maturityDate') }}</span>
          <input
            v-model="recordMaturity"
            type="date"
            :required="recordMode === 'create' || recordMode === 'extend'"
          />
        </label>
      </template>
      <template v-else>
        <label>
          <span>{{ t('savings.deposit.closedOn') }}</span>
          <input v-model="recordClosedOn" type="date" />
        </label>
        <label>
          <span>{{ t('savings.deposit.reason') }}</span>
          <input v-model="recordNote" type="text" autocomplete="off" />
        </label>
      </template>
      <label v-if="recordMode !== 'close'">
        <span>{{ t('savings.deposit.note') }}</span>
        <input v-model="recordNote" type="text" autocomplete="off" />
      </label>
      <p v-if="depositErrorMessage" role="alert" class="error-state">
        {{ depositErrorMessage }}
      </p>
      <p class="reason-text">{{ t('savings.deposit.confirmNote') }}</p>
      <div class="savings-deposit-form__actions">
        <button class="primary-action" type="submit" :disabled="recordSaving">
          {{ recordSubmitLabel }}
        </button>
        <button type="button" @click="closeRecordForm">
          {{ t('savings.deposit.cancel') }}
        </button>
      </div>
    </form>

    <form
      class="savings-form"
      data-testid="savings-form"
      tabindex="-1"
      @submit.prevent="submit"
    >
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
                <th>{{ t('savings.deposit.actions') }}</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="row in group.rows" :key="row.offer_key">
                <tr :data-testid="`savings-row-${row.offer_key}`">
                  <td :data-label="t('savings.offer')">
                    <strong>{{ offerTitle(row) }}</strong>
                    <span v-if="row.entered_by_user" class="scenario-badge">
                      {{ t('savings.enteredByYou') }}
                    </span>
                    <p v-for="reason in row.reasons" :key="reason" class="reason-text">
                      {{ reasonText(reason) }}
                    </p>
                  </td>
                  <td :data-label="t('savings.ending')">
                    {{ formatMoney(row.values.ending_amount_before_tax) }}
                  </td>
                  <td :data-label="t('savings.income')">
                    {{ formatMoney(row.values.income_before_tax) }}
                  </td>
                  <td :data-label="t('savings.available')">
                    {{ formatDate(row.funds_available_date) }}
                  </td>
                  <td :data-label="t('savings.source')">
                    <template v-if="row.provenance">
                      {{ row.provenance.source_code }}<br />
                      {{ formatDate(row.checked_at) }}
                    </template>
                    <template v-else>—</template>
                  </td>
                  <td :data-label="t('savings.deposit.actions')">
                    <button
                      type="button"
                      :data-testid="`record-${row.offer_key}`"
                      @click="recordFromComparison(row)"
                    >
                      {{ t('savings.deposit.record') }}
                    </button>
                  </td>
                </tr>
                <tr class="explanation-row">
                  <td colspan="6">
                    <details>
                      <summary>{{ t('savings.details') }}</summary>
                      <div class="explanation-body">
                        <div>
                          <h3>{{ t('savings.reasons') }}</h3>
                          <p v-for="reason in row.reasons" :key="reason" class="reason-text">
                            {{ reasonText(reason) }}
                          </p>
                          <h3>{{ t('savings.earlyRedemption') }}</h3>
                        <p class="reason-text">
                          {{ earlyRedemptionText(row.early_redemption_terms) }}
                        </p>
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
