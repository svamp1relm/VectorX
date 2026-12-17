<script setup lang="ts">
// Sandbox automation (stage 7, S5): explicit gates, configuration, commands,
// and stop controls. Signals, limits, adapter state, and reconciliation are
// backend-only; this view never computes trading risk.
import { onMounted, ref, watch } from 'vue'
import {
  activateAutomationConfig,
  cancelAutomationOrder,
  createAutomationConfig,
  getAutomationReadiness,
  getLatestResearchStrategySelection,
  listAutomationConfigs,
  listAutomationJournal,
  listAutomationOrders,
  listResearchMarketData,
  pauseAutomationConfig,
  reconcileAutomationOrder,
  resumeAutomationConfig,
  setAutomationGlobalStop,
  stopAutomationConfig,
  submitAutomationCommand,
} from '../api'
import { usePreferences } from '../preferences'
import type {
  AutomationCommandResult,
  AutomationConfig,
  AutomationEvent,
  AutomationOrder,
  AutomationReadiness,
  HistoricalStrategySpec,
  ResearchMarketDataSnapshot,
  ResearchStrategySelection,
} from '../types'
import InfoNote from './InfoNote.vue'

const { t } = usePreferences()

const readiness = ref<AutomationReadiness | null>(null)
const snapshots = ref<ResearchMarketDataSnapshot[]>([])
const selection = ref<ResearchStrategySelection | null>(null)
const configs = ref<AutomationConfig[]>([])
const selectedConfig = ref<AutomationConfig | null>(null)
const orders = ref<AutomationOrder[]>([])
const journal = ref<AutomationEvent[]>([])
const loading = ref(false)
const errorMessage = ref('')
const actionMessage = ref('')
const submitting = ref(false)

const configName = ref('')
const snapshotId = ref<number | null>(null)
const accountRef = ref('sandbox:local')
const allowedSymbols = ref('')
const orderQuantity = ref('1')
const maxOrderNotional = ref('1000')
const dailyNotionalLimit = ref('1000')
const grossExposureLimit = ref('1000')
const dailyOrderLimit = ref('3')
const maxDataAgeMinutes = ref('60')

const strategyType = ref('moving_average_crossover')
const fastPeriod = ref('2')
const slowPeriod = ref('3')
const stopLossPct = ref('0.01')
const entryProbability = ref('0.1')
const exitProbability = ref('0.1')
const entryLookback = ref('20')
const exitLookback = ref('10')

const activationConfirmed = ref(false)
const selectedConfigId = ref<number | null>(null)
const idempotencyKey = ref('')
const lastCommand = ref<AutomationCommandResult | null>(null)
const globalStopConfirmed = ref(false)

const strategyOptions = [
  { value: 'moving_average_crossover', label: 'Moving Average Crossover' },
  { value: 'buy_and_hold', label: 'Buy and Hold' },
  { value: 'random_entry', label: 'Random Entry' },
  { value: 'breakout', label: 'Breakout' },
]

function resetActionState() {
  errorMessage.value = ''
  actionMessage.value = ''
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [readinessResult, snapshotList, selectionResult, configList] = await Promise.all([
      getAutomationReadiness(),
      listResearchMarketData(),
      getLatestResearchStrategySelection(),
      listAutomationConfigs(),
    ])
    readiness.value = readinessResult
    snapshots.value = snapshotList
    selection.value = selectionResult
    configs.value = configList
    if (snapshotId.value === null && snapshotList.length > 0) {
      snapshotId.value = snapshotList[0].id
      allowedSymbols.value = snapshotList[0].symbol
    }
    if (selectionResult !== null && strategyType.value === 'moving_average_crossover') {
      strategyType.value = selectionResult.strategy_type
    }
    if (selectedConfigId.value === null && configList.length > 0) {
      await selectConfig(configList[0].id)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
}

async function selectConfig(id: number) {
  selectedConfigId.value = id
  selectedConfig.value = configs.value.find((config) => config.id === id) ?? null
  lastCommand.value = null
  if (selectedConfig.value === null) {
    orders.value = []
    journal.value = []
    return
  }
  const [orderList, eventList] = await Promise.all([
    listAutomationOrders(id),
    listAutomationJournal(id),
  ])
  orders.value = orderList
  journal.value = eventList
}

function strategyPayload(): HistoricalStrategySpec {
  const version = 1
  const stopLoss = Number(stopLossPct.value)
  if (strategyType.value === 'moving_average_crossover') {
    return {
      type: 'moving_average_crossover',
      version,
      fast_period: Number(fastPeriod.value),
      slow_period: Number(slowPeriod.value),
      stop_loss_pct: stopLoss,
    }
  }
  if (strategyType.value === 'buy_and_hold') {
    return { type: 'buy_and_hold', version, stop_loss_pct: stopLoss }
  }
  if (strategyType.value === 'random_entry') {
    return {
      type: 'random_entry',
      version,
      stop_loss_pct: stopLoss,
      entry_probability: Number(entryProbability.value),
      exit_probability: Number(exitProbability.value),
    }
  }
  return {
    type: 'breakout',
    version,
    entry_lookback: Number(entryLookback.value),
    exit_lookback: Number(exitLookback.value),
    stop_loss_pct: stopLoss,
  }
}

async function createConfig() {
  resetActionState()
  if (submitting.value) return
  if (snapshotId.value === null) {
    errorMessage.value = t('automation.snapshotRequiredError')
    return
  }
  submitting.value = true
  try {
    const created = await createAutomationConfig({
      name: configName.value,
      provider: 'sandbox',
      account_ref: accountRef.value,
      strategy: strategyPayload(),
      snapshot_id: snapshotId.value,
      allowed_symbols: allowedSymbols.value
        .split(',')
        .map((symbol) => symbol.trim())
        .filter(Boolean),
      order_quantity: orderQuantity.value,
      max_order_notional: maxOrderNotional.value,
      daily_notional_limit: dailyNotionalLimit.value,
      gross_exposure_limit: grossExposureLimit.value,
      daily_order_limit: Number(dailyOrderLimit.value),
      max_data_age_minutes: Number(maxDataAgeMinutes.value),
    })
    configs.value = [...configs.value, created]
    await selectConfig(created.id)
    actionMessage.value = t('automation.configCreated')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function activateConfig() {
  resetActionState()
  if (selectedConfigId.value === null) return
  if (!activationConfirmed.value) {
    errorMessage.value = t('automation.activationConfirmationError')
    return
  }
  submitting.value = true
  try {
    const updated = await activateAutomationConfig(selectedConfigId.value)
    await refreshConfig(updated)
    actionMessage.value = t('automation.configActivated')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function runConfigAction(
  action: 'pause' | 'resume' | 'stop',
): Promise<void> {
  resetActionState()
  if (selectedConfigId.value === null) return
  submitting.value = true
  try {
    const id = selectedConfigId.value
    const updated =
      action === 'pause'
        ? await pauseAutomationConfig(id)
        : action === 'resume'
          ? await resumeAutomationConfig(id)
          : await stopAutomationConfig(id)
    await refreshConfig(updated)
    actionMessage.value = t(`automation.status.${updated.status}`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function refreshConfig(updated: AutomationConfig) {
  configs.value = configs.value.map((config) =>
    config.id === updated.id ? updated : config,
  )
  if (selectedConfigId.value === updated.id) {
    selectedConfig.value = updated
    const [orderList, eventList] = await Promise.all([
      listAutomationOrders(updated.id),
      listAutomationJournal(updated.id),
    ])
    orders.value = orderList
    journal.value = eventList
  }
}

async function submitCommand() {
  resetActionState()
  if (selectedConfigId.value === null) return
  if (!idempotencyKey.value.trim()) {
    errorMessage.value = t('automation.idempotencyKeyRequiredError')
    return
  }
  submitting.value = true
  try {
    const result = await submitAutomationCommand(
      selectedConfigId.value,
      idempotencyKey.value.trim(),
    )
    lastCommand.value = result
    actionMessage.value = t('automation.commandSubmitted')
    const [orderList, eventList] = await Promise.all([
      listAutomationOrders(selectedConfigId.value),
      listAutomationJournal(selectedConfigId.value),
    ])
    orders.value = orderList
    journal.value = eventList
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function reconcileOrder(orderId: number) {
  resetActionState()
  submitting.value = true
  try {
    const updated = await reconcileAutomationOrder(orderId)
    orders.value = orders.value.map((order) => (order.id === orderId ? updated : order))
    if (selectedConfigId.value !== null) {
      journal.value = await listAutomationJournal(selectedConfigId.value)
    }
    actionMessage.value = t('automation.orderReconciled')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function requestOrderCancel(orderId: number) {
  resetActionState()
  submitting.value = true
  try {
    const updated = await cancelAutomationOrder(orderId)
    orders.value = orders.value.map((order) => (order.id === orderId ? updated : order))
    if (selectedConfigId.value !== null) {
      journal.value = await listAutomationJournal(selectedConfigId.value)
    }
    actionMessage.value = t('automation.orderCancelRequested')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

async function globalStop() {
  resetActionState()
  if (!globalStopConfirmed.value) {
    errorMessage.value = t('automation.globalStopConfirmationError')
    return
  }
  submitting.value = true
  try {
    await setAutomationGlobalStop()
    readiness.value = await getAutomationReadiness()
    actionMessage.value = t('automation.globalStopActive')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    submitting.value = false
  }
}

watch(snapshotId, (id) => {
  const snapshot = snapshots.value.find((item) => item.id === id)
  if (snapshot && !allowedSymbols.value.trim()) {
    allowedSymbols.value = snapshot.symbol
  }
})

onMounted(load)
</script>

<template>
  <section class="automation-view" data-testid="automation-view">
    <header class="page-intro">
      <p class="eyebrow">{{ t('automation.eyebrow') }}</p>
      <h2>{{ t('automation.title') }}</h2>
      <p>{{ t('automation.intro') }}</p>
    </header>
    <InfoNote :title="t('automation.warningTitle')" :text="t('automation.warningText')" />

    <p v-if="loading" role="status">{{ t('state.loading') }}</p>
    <div v-else-if="errorMessage && configs.length === 0" class="error-state" role="alert">
      <p>{{ errorMessage }}</p>
      <button type="button" @click="load">{{ t('actions.retry') }}</button>
    </div>

    <template v-else>
      <div v-if="errorMessage" class="error-state" role="alert">
        <p>{{ errorMessage }}</p>
      </div>
      <p v-if="actionMessage" class="panel-description" role="status">{{ actionMessage }}</p>

      <section aria-labelledby="automation-gates-title">
        <h3 id="automation-gates-title">{{ t('automation.gatesTitle') }}</h3>
        <table v-if="readiness" class="comparison-table" data-testid="automation-gates-table">
          <caption class="panel-description">{{ readiness.note }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('automation.gate') }}</th>
              <th scope="col">{{ t('automation.status') }}</th>
              <th scope="col">{{ t('automation.detail') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="gate in readiness.gates" :key="gate.kind">
              <td>{{ t(`automation.gateKind.${gate.kind}`) }}</td>
              <td>{{ t(`automation.gateStatus.${gate.status}`) }}</td>
              <td>{{ gate.detail }}</td>
            </tr>
          </tbody>
        </table>
        <ul class="panel-description" data-testid="automation-risks">
          <li v-for="risk in readiness?.risks ?? []" :key="risk">{{ risk }}</li>
        </ul>
      </section>

      <form class="comparison-controls" data-testid="automation-config-form" @submit.prevent="createConfig">
        <h3>{{ t('automation.createTitle') }}</h3>
        <p class="panel-description">{{ t('automation.createDescription') }}</p>
        <label>
          {{ t('automation.configName') }}
          <input v-model="configName" data-testid="automation-config-name" required />
        </label>
        <label>
          {{ t('automation.snapshot') }}
          <select v-model="snapshotId" data-testid="automation-snapshot" required>
            <option v-for="snapshot in snapshots" :key="snapshot.id" :value="snapshot.id">
              {{ snapshot.symbol }} — {{ snapshot.content_hash.slice(0, 12) }}
            </option>
          </select>
        </label>
        <label>
          {{ t('automation.strategy') }}
          <select v-model="strategyType" data-testid="automation-strategy">
            <option v-for="option in strategyOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
        </label>
        <template v-if="strategyType === 'moving_average_crossover'">
          <label>
            {{ t('automation.fastPeriod') }}
            <input v-model="fastPeriod" data-testid="automation-fast-period" type="number" min="1" required />
          </label>
          <label>
            {{ t('automation.slowPeriod') }}
            <input v-model="slowPeriod" data-testid="automation-slow-period" type="number" min="2" required />
          </label>
        </template>
        <template v-else-if="strategyType === 'random_entry'">
          <label>
            {{ t('automation.entryProbability') }}
            <input v-model="entryProbability" data-testid="automation-entry-probability" type="number" step="0.01" min="0.01" max="1" required />
          </label>
          <label>
            {{ t('automation.exitProbability') }}
            <input v-model="exitProbability" data-testid="automation-exit-probability" type="number" step="0.01" min="0.01" max="1" required />
          </label>
        </template>
        <template v-else-if="strategyType === 'breakout'">
          <label>
            {{ t('automation.entryLookback') }}
            <input v-model="entryLookback" data-testid="automation-entry-lookback" type="number" min="1" required />
          </label>
          <label>
            {{ t('automation.exitLookback') }}
            <input v-model="exitLookback" data-testid="automation-exit-lookback" type="number" min="1" required />
          </label>
        </template>
        <label>
          {{ t('automation.stopLoss') }}
          <input v-model="stopLossPct" data-testid="automation-stop-loss" type="number" step="0.001" min="0.001" max="1" required />
        </label>
        <label>
          {{ t('automation.accountRef') }}
          <input v-model="accountRef" data-testid="automation-account-ref" required />
        </label>
        <label>
          {{ t('automation.allowedSymbols') }}
          <input v-model="allowedSymbols" data-testid="automation-allowed-symbols" required />
        </label>
        <label>
          {{ t('automation.orderQuantity') }}
          <input v-model="orderQuantity" data-testid="automation-order-quantity" required />
        </label>
        <label>
          {{ t('automation.maxOrderNotional') }}
          <input v-model="maxOrderNotional" data-testid="automation-max-order-notional" required />
        </label>
        <label>
          {{ t('automation.dailyNotionalLimit') }}
          <input v-model="dailyNotionalLimit" data-testid="automation-daily-notional" required />
        </label>
        <label>
          {{ t('automation.grossExposureLimit') }}
          <input v-model="grossExposureLimit" data-testid="automation-gross-exposure" required />
        </label>
        <label>
          {{ t('automation.dailyOrderLimit') }}
          <input v-model="dailyOrderLimit" data-testid="automation-daily-orders" type="number" min="1" required />
        </label>
        <label>
          {{ t('automation.maxDataAge') }}
          <input v-model="maxDataAgeMinutes" data-testid="automation-data-age" type="number" min="1" required />
        </label>
        <button type="submit" :disabled="submitting">{{ t('automation.create') }}</button>
      </form>

      <section aria-labelledby="automation-configs-title">
        <h3 id="automation-configs-title">{{ t('automation.configsTitle') }}</h3>
        <table v-if="configs.length" class="comparison-table" data-testid="automation-config-table">
          <caption class="panel-description">{{ t('automation.configsCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('automation.configName') }}</th>
              <th scope="col">{{ t('automation.status') }}</th>
              <th scope="col">{{ t('automation.strategy') }}</th>
              <th scope="col">{{ t('automation.symbol') }}</th>
              <th scope="col">{{ t('actions.openResult') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="config in configs" :key="config.id">
              <td>{{ config.name }}</td>
              <td>{{ t(`automation.status.${config.status}`) }}</td>
              <td>{{ config.strategy_type }} v{{ config.strategy_version }}</td>
              <td>{{ config.allowed_symbols.join(', ') }}</td>
              <td>
                <button type="button" @click="selectConfig(config.id)">
                  {{ t('automation.open') }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="panel-description">{{ t('automation.configsEmpty') }}</p>
      </section>

      <section v-if="selectedConfig" aria-labelledby="automation-selected-title">
        <h3 id="automation-selected-title">{{ selectedConfig.name }}</h3>
        <dl class="panel-description" data-testid="automation-selected-meta">
          <dt>{{ t('automation.status') }}</dt>
          <dd>{{ t(`automation.status.${selectedConfig.status}`) }}</dd>
          <dt>{{ t('automation.provider') }}</dt>
          <dd>{{ selectedConfig.provider }}</dd>
          <dt>{{ t('automation.realOrders') }}</dt>
          <dd>{{ selectedConfig.real_orders_enabled ? t('common.yes') : t('common.no') }}</dd>
          <dt>{{ t('automation.snapshot') }}</dt>
          <dd>{{ selectedConfig.snapshot_id }}</dd>
          <dt>{{ t('automation.orderQuantity') }}</dt>
          <dd>{{ selectedConfig.limits.order_quantity }}</dd>
          <dt>{{ t('automation.maxDataAge') }}</dt>
          <dd>{{ selectedConfig.limits.max_data_age_minutes }}</dd>
        </dl>

        <form class="comparison-controls" data-testid="automation-activation-form" @submit.prevent="activateConfig">
          <label>
            <input v-model="activationConfirmed" data-testid="automation-activation-confirm" type="checkbox" />
            {{ t('automation.activationConfirmation') }}
          </label>
          <button type="submit" :disabled="submitting">{{ t('automation.activate') }}</button>
        </form>
        <div class="comparison-controls" data-testid="automation-config-actions">
          <button type="button" :disabled="submitting" @click="runConfigAction('pause')">
            {{ t('automation.pause') }}
          </button>
          <button type="button" :disabled="submitting" @click="runConfigAction('resume')">
            {{ t('automation.resume') }}
          </button>
          <button type="button" :disabled="submitting" @click="runConfigAction('stop')">
            {{ t('automation.stop') }}
          </button>
        </div>

        <form class="comparison-controls" data-testid="automation-command-form" @submit.prevent="submitCommand">
          <label>
            {{ t('automation.idempotencyKey') }}
            <input v-model="idempotencyKey" data-testid="automation-idempotency-key" required />
          </label>
          <button type="submit" :disabled="submitting">{{ t('automation.runCommand') }}</button>
        </form>

        <div v-if="lastCommand" class="panel-description" data-testid="automation-command-result" role="status">
          <p>{{ lastCommand.reason }}</p>
          <p v-if="lastCommand.signal">
            {{ lastCommand.signal.symbol }} {{ lastCommand.signal.side }} —
            {{ lastCommand.signal.execution_price }}
          </p>
          <p v-if="lastCommand.order">{{ t('automation.orderStatus') }}: {{ lastCommand.order.status }}</p>
        </div>

        <table v-if="orders.length" class="comparison-table" data-testid="automation-orders-table">
          <caption class="panel-description">{{ t('automation.ordersCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('automation.orderId') }}</th>
              <th scope="col">{{ t('automation.side') }}</th>
              <th scope="col">{{ t('automation.quantity') }}</th>
              <th scope="col">{{ t('automation.status') }}</th>
              <th scope="col">{{ t('automation.externalOrder') }}</th>
              <th scope="col">{{ t('automation.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="order in orders" :key="order.id">
              <td>{{ order.id }}</td>
              <td>{{ order.side }}</td>
              <td>{{ order.quantity }}</td>
              <td>{{ t(`automation.orderStatusValue.${order.status}`) }}</td>
              <td>{{ order.external_order_id ?? '—' }}</td>
              <td>
                <div class="comparison-controls">
                  <button
                    type="button"
                    :disabled="submitting"
                    @click="reconcileOrder(order.id)"
                  >
                    {{ t('automation.reconcile') }}
                  </button>
                  <button
                    type="button"
                    :disabled="submitting"
                    @click="requestOrderCancel(order.id)"
                  >
                    {{ t('automation.cancelOrder') }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>

        <table v-if="journal.length" class="comparison-table" data-testid="automation-journal-table">
          <caption class="panel-description">{{ t('automation.journalCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('automation.event') }}</th>
              <th scope="col">{{ t('automation.orderId') }}</th>
              <th scope="col">{{ t('automation.payload') }}</th>
              <th scope="col">{{ t('automation.createdAt') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="event in journal" :key="event.id">
              <td>{{ event.kind }}</td>
              <td>{{ event.order_id ?? '—' }}</td>
              <td>{{ JSON.stringify(event.payload) }}</td>
              <td>{{ event.created_at }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section aria-labelledby="automation-stop-title">
        <h3 id="automation-stop-title">{{ t('automation.globalStopTitle') }}</h3>
        <p
          class="panel-description"
          data-testid="automation-global-stop-status"
          role="status"
        >
          {{
            readiness?.global_stop_active
              ? t('automation.globalStopActive')
              : t('automation.globalStopInactive')
          }}
        </p>
        <form class="comparison-controls" data-testid="automation-global-stop-form" @submit.prevent="globalStop">
          <label>
            <input v-model="globalStopConfirmed" data-testid="automation-global-stop-confirm" type="checkbox" />
            {{ t('automation.globalStopConfirmation') }}
          </label>
          <button type="submit" :disabled="submitting">{{ t('automation.globalStop') }}</button>
        </form>
      </section>
    </template>
  </section>
</template>
