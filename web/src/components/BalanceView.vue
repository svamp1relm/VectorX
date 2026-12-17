<script setup lang="ts">
// Target balance (stage 5, S3.1): user-defined target rules, explicit
// classification and validated activation. No computation here — the backend
// validates shares, tolerance, scope and classification; the frontend only
// displays results and issues (REG-03: VectorX never proposes shares).
import { computed, onMounted, ref } from 'vue'
import {
  activateBalanceVersion,
  archiveBalanceConfig,
  createBalanceConfig,
  createBalanceVersion,
  decideBalanceSignal,
  evaluateBalanceSignals,
  evaluateBalanceWhatIf,
  getBalanceConfigDetail,
  getBalanceCurrent,
  getBalanceNotificationPrefs,
  listBalanceConfigs,
  listBalanceDecisions,
  listBalanceNotifications,
  listBalancePlans,
  listBalanceSignals,
  listCapitalAccounts,
  listCapitalPositions,
  markBalanceNotificationRead,
  saveBalancePlan,
  setBalanceClassification,
  setBalanceNotificationPrefs,
  setBalanceScope,
  validateBalanceVersion,
} from '../api'
import { usePreferences } from '../preferences'
import type {
  BalanceClassTarget,
  BalanceConfig,
  BalanceConfigDetail,
  BalanceDecisionKind,
  BalanceNotification,
  BalancePlan,
  BalanceSignal,
  BalanceSignalDecision,
  BalanceSnapshot,
  BalanceValidationIssue,
  BalanceWhatIfEvaluation,
  BalanceWhatIfOperationKind,
  CapitalAccount,
  CapitalPosition,
} from '../types'

const { t } = usePreferences()

const configs = ref<BalanceConfig[]>([])
const accounts = ref<CapitalAccount[]>([])
const loading = ref(false)
const errorMessage = ref('')
const selectedId = ref<number | null>(null)
const detail = ref<BalanceConfigDetail | null>(null)
const positions = ref<CapitalPosition[]>([])
const snapshot = ref<BalanceSnapshot | null>(null)

const newName = ref('')
const newNote = ref('')

const scopeIds = ref<number[]>([])
const mappingDraft = ref<Record<number, string>>({})

const targetRows = ref<BalanceClassTarget[]>([
  { class_name: '', target_share: '', tolerance_pp: '5' },
  { class_name: '', target_share: '', tolerance_pp: '5' },
])
const reviewHorizonDays = ref('')
const constraintNoNewTrades = ref(false)
const constraintExpenseLimit = ref(false)
const constraintDepositDates = ref(false)
const expenseLimit = ref('')

const archiveConfirmId = ref<number | null>(null)
const activateConfirmId = ref<number | null>(null)
const issues = ref<BalanceValidationIssue[]>([])

const classNames = ref<string[]>([])

interface OperationRow {
  kind: BalanceWhatIfOperationKind
  class_name: string
  amount: string
}

const operationRows = ref<OperationRow[]>([])
const whatifAvailableCash = ref('')
const whatifFee = ref('')
const whatifSpread = ref('')
const whatifTaxableIncome = ref('')
const whatifPenalty = ref('')
const whatifEvaluation = ref<BalanceWhatIfEvaluation | null>(null)
const planName = ref('')
const plans = ref<BalancePlan[]>([])
const signals = ref<BalanceSignal[]>([])
const decisions = ref<BalanceSignalDecision[]>([])
const notifications = ref<BalanceNotification[]>([])
const signalNotificationsEnabled = ref(true)
const dismissTargetId = ref<number | null>(null)
const dismissComment = ref('')

const latestDecisions = computed(() => {
  const map = new Map<number, BalanceSignalDecision>()
  for (const decision of decisions.value) {
    map.set(decision.signal_id, decision)
  }
  return map
})

const activeClassNames = computed(() => {
  if (!detail.value) return []
  const active = detail.value.versions.find((version) => version.status === 'active')
  return (active ?? detail.value.versions[0])?.targets.map((target) => target.class_name) ?? []
})

async function loadConfigs() {
  try {
    configs.value = await listBalanceConfigs(true)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function loadDetail(id: number) {
  detail.value = await getBalanceConfigDetail(id)
  scopeIds.value = [...detail.value.account_ids]
  const draft: Record<number, string> = {}
  for (const item of detail.value.classifications) {
    draft[item.position_id] = item.class_name
  }
  mappingDraft.value = draft
  classNames.value = detail.value.versions.length
    ? detail.value.versions[0].targets.map((target) => target.class_name)
    : []
  const positionLists: CapitalPosition[] = []
  for (const accountId of detail.value.account_ids) {
    positionLists.push(...(await listCapitalPositions(accountId)))
  }
  positions.value = positionLists
  if (detail.value.versions.some((version) => version.status === 'active')) {
    snapshot.value = await getBalanceCurrent(id)
  } else {
    snapshot.value = null
  }
  whatifEvaluation.value = null
  operationRows.value = []
  planName.value = ''
  plans.value = await listBalancePlans(id)
  signals.value = await listBalanceSignals(id)
  decisions.value = await listBalanceDecisions(id)
  dismissTargetId.value = null
  dismissComment.value = ''
}

async function runSignalEvaluation() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await evaluateBalanceSignals(selectedId.value)
    signals.value = await listBalanceSignals(selectedId.value)
    snapshot.value = await getBalanceCurrent(selectedId.value)
    notifications.value = await listBalanceNotifications()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function decide(signalId: number, decision: BalanceDecisionKind, comment = '') {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await decideBalanceSignal(signalId, { decision, comment })
    dismissTargetId.value = null
    dismissComment.value = ''
    decisions.value = await listBalanceDecisions(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitMarkRead(notificationId: number) {
  errorMessage.value = ''
  try {
    await markBalanceNotificationRead(notificationId)
    notifications.value = await listBalanceNotifications()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function toggleSignalNotifications() {
  errorMessage.value = ''
  const enabled = !signalNotificationsEnabled.value
  try {
    const prefs = await setBalanceNotificationPrefs(enabled ? ['signal_created'] : [])
    signalNotificationsEnabled.value = prefs.enabled_kinds.includes('signal_created')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function addOperationRow() {
  operationRows.value.push({ kind: 'buy', class_name: '', amount: '' })
}

function removeOperationRow(index: number) {
  operationRows.value.splice(index, 1)
}

function whatifPayload() {
  return {
    operations: operationRows.value
      .filter((row) => row.class_name.trim() !== '' && row.amount.trim() !== '')
      .map((row) => ({ kind: row.kind, class_name: row.class_name, amount: row.amount })),
    inputs: {
      available_cash: whatifAvailableCash.value || '0',
      fee: whatifFee.value || null,
      spread: whatifSpread.value || null,
      taxable_income: whatifTaxableIncome.value || null,
      early_close_penalty: whatifPenalty.value || null,
    },
  }
}

async function runWhatIf() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    whatifEvaluation.value = await evaluateBalanceWhatIf(selectedId.value, whatifPayload())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitPlan() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await saveBalancePlan(selectedId.value, { name: planName.value, ...whatifPayload() })
    planName.value = ''
    plans.value = await listBalancePlans(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function selectConfig(id: number) {
  errorMessage.value = ''
  issues.value = []
  selectedId.value = id
  activateConfirmId.value = null
  try {
    await loadDetail(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitConfig() {
  errorMessage.value = ''
  try {
    const created = await createBalanceConfig({ name: newName.value, note: newNote.value })
    newName.value = ''
    newNote.value = ''
    await loadConfigs()
    await selectConfig(created.id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitArchive(id: number) {
  errorMessage.value = ''
  try {
    await archiveBalanceConfig(id, true)
    archiveConfirmId.value = null
    if (selectedId.value === id) {
      selectedId.value = null
      detail.value = null
      snapshot.value = null
    }
    await loadConfigs()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitScope() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await setBalanceScope(selectedId.value, scopeIds.value)
    await loadDetail(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitClassification() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await setBalanceClassification(
      selectedId.value,
      positions.value.map((position) => ({
        position_id: position.id,
        class_name: mappingDraft.value[position.id] || null,
      })),
    )
    await loadDetail(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function addTargetRow() {
  targetRows.value.push({ class_name: '', target_share: '', tolerance_pp: '5' })
}

function removeTargetRow(index: number) {
  targetRows.value.splice(index, 1)
}

async function submitVersion() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  const codes = [
    ...(constraintNoNewTrades.value ? (['no_new_trades'] as const) : []),
    ...(constraintExpenseLimit.value ? (['expense_limit'] as const) : []),
    ...(constraintDepositDates.value ? (['deposit_dates'] as const) : []),
  ]
  try {
    await createBalanceVersion(selectedId.value, {
      targets: targetRows.value.filter(
        (row) => row.class_name.trim() !== '' && row.target_share.trim() !== '',
      ),
      review_horizon_days: reviewHorizonDays.value ? Number(reviewHorizonDays.value) : null,
      constraint_codes: codes,
      expense_limit: expenseLimit.value || null,
    })
    targetRows.value = [
      { class_name: '', target_share: '', tolerance_pp: '5' },
      { class_name: '', target_share: '', tolerance_pp: '5' },
    ]
    reviewHorizonDays.value = ''
    constraintNoNewTrades.value = false
    constraintExpenseLimit.value = false
    constraintDepositDates.value = false
    expenseLimit.value = ''
    await loadDetail(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function runValidation(versionId: number) {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    const result = await validateBalanceVersion(selectedId.value, versionId)
    issues.value = result.issues
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitActivate(versionId: number) {
  if (selectedId.value === null) return
  errorMessage.value = ''
  issues.value = []
  try {
    await activateBalanceVersion(selectedId.value, versionId, true)
    activateConfirmId.value = null
    await loadDetail(selectedId.value)
    await loadConfigs()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
    await runValidation(versionId)
  }
}

onMounted(async () => {
  loading.value = true
  try {
    await Promise.all([
      loadConfigs(),
      (async () => (accounts.value = await listCapitalAccounts()))(),
      (async () => (notifications.value = await listBalanceNotifications()))(),
      (async () => {
        const prefs = await getBalanceNotificationPrefs()
        signalNotificationsEnabled.value = prefs.enabled_kinds.includes('signal_created')
      })(),
    ])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="comparison-view" aria-labelledby="balance-title">
    <h2 id="balance-title">{{ t('balance.title') }}</h2>
    <p class="panel-description">{{ t('balance.intro') }}</p>
    <p class="panel-description" data-testid="balance-reg-note">{{ t('balance.regulatoryNote') }}</p>

    <form class="comparison-controls" data-testid="balance-config-form" @submit.prevent="submitConfig">
      <label>
        {{ t('balance.name') }}
        <input v-model="newName" type="text" required />
      </label>
      <label>
        {{ t('balance.note') }}
        <input v-model="newNote" type="text" />
      </label>
      <button type="submit">{{ t('balance.create') }}</button>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="loading" class="panel-description">{{ t('state.loading') }}</p>

    <table v-if="configs.length" class="comparison-table" data-testid="balance-configs-table">
      <caption class="panel-description">{{ t('balance.listCaption') }}</caption>
      <thead>
        <tr>
          <th scope="col">{{ t('balance.name') }}</th>
          <th scope="col">{{ t('balance.status') }}</th>
          <th scope="col">{{ t('balance.actions') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="config in configs" :key="config.id">
          <td>{{ config.name }}</td>
          <td>{{ t(`balance.status.${config.status}`) }}</td>
          <td>
            <template v-if="config.status === 'open'">
              <button type="button" @click="selectConfig(config.id)">{{ t('balance.open') }}</button>
              <template v-if="archiveConfirmId === config.id">
                <button type="button" @click="submitArchive(config.id)">
                  {{ t('balance.archiveConfirm') }}
                </button>
                <button type="button" @click="archiveConfirmId = null">
                  {{ t('balance.archiveCancel') }}
                </button>
              </template>
              <button v-else type="button" @click="archiveConfirmId = config.id">
                {{ t('balance.archive') }}
              </button>
            </template>
            <template v-else>—</template>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else-if="!loading" class="panel-description">{{ t('balance.empty') }}</p>

    <template v-if="detail">
      <section aria-labelledby="balance-current-title">
        <h3 id="balance-current-title">{{ t('balance.currentTitle') }}</h3>
        <template v-if="snapshot">
          <p class="panel-description" data-testid="balance-current-note">
            {{ t('balance.regulatoryNote') }}
          </p>
          <p class="panel-description" data-testid="balance-current-meta">
            {{ t('balance.asOf') }}: {{ snapshot.as_of }} ·
            {{ t('balance.targetCurrency') }}: {{ snapshot.target_currency }} ·
            {{ t('balance.dataState') }}:
            {{ t(`balance.snapshotStatus.${snapshot.status}`) }}
            <template v-if="snapshot.stale_positions">
              · {{ t('balance.stalePositions') }}: {{ snapshot.stale_positions }}
            </template>
            · {{ t('balance.snapshotSource') }}
          </p>
          <p v-if="snapshot.limitations.length" class="panel-description" data-testid="balance-limitations">
            {{ t('balance.limitations') }}: {{ snapshot.limitations.join(', ') }}
          </p>
          <table class="comparison-table" data-testid="balance-current-table">
            <caption class="panel-description">{{ t('balance.currentCaption') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('balance.className') }}</th>
                <th scope="col">{{ t('balance.targetShareShort') }}</th>
                <th scope="col">{{ t('balance.currentShare') }}</th>
                <th scope="col">{{ t('balance.deviation') }}</th>
                <th scope="col">{{ t('balance.breach') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in snapshot.classes" :key="item.class_name">
                <td>{{ item.class_name }}</td>
                <td>{{ item.target_share }} ±{{ item.tolerance_pp }} {{ t('balance.pp') }}</td>
                <td>{{ item.share ?? '—' }}</td>
                <td>
                  <template v-if="item.deviation_pp !== null">
                    {{ item.deviation_pp }} {{ t('balance.pp') }}
                  </template>
                  <template v-else>—</template>
                </td>
                <td>
                  <template v-if="item.breached !== null">
                    {{ item.breached ? t('balance.breached') : t('balance.withinBand') }}
                  </template>
                  <template v-else>—</template>
                </td>
              </tr>
            </tbody>
          </table>
          <p class="panel-description" data-testid="balance-current-total">
            {{ t('balance.total') }}:
            <template v-if="snapshot.total !== null">{{ snapshot.total }} {{ snapshot.target_currency }}</template>
            <template v-else>{{ t('balance.totalUnknown') }}</template>
          </p>
        </template>
        <p v-else class="panel-description" data-testid="balance-current-empty">
          {{ t('balance.currentEmpty') }}
        </p>
      </section>

      <section v-if="snapshot" aria-labelledby="balance-signals-title">
        <h3 id="balance-signals-title">{{ t('balance.signalsTitle') }}</h3>
        <p class="panel-description" data-testid="balance-signals-note">
          {{ t('balance.signalsNote') }}
        </p>
        <p class="panel-description">{{ t('balance.regulatoryNote') }}</p>
        <button
          type="button"
          data-testid="balance-evaluate-signals"
          @click="runSignalEvaluation"
        >
          {{ t('balance.evaluateSignals') }}
        </button>
        <table v-if="signals.length" class="comparison-table" data-testid="balance-signals-table">
          <caption class="panel-description">{{ t('balance.signalsCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('balance.className') }}</th>
              <th scope="col">{{ t('balance.asOf') }}</th>
              <th scope="col">{{ t('balance.signalRevision') }}</th>
              <th scope="col">{{ t('balance.status') }}</th>
              <th scope="col">{{ t('balance.signalWhat') }}</th>
              <th scope="col">{{ t('balance.deviation') }}</th>
              <th scope="col">{{ t('balance.decision') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="signal in signals" :key="signal.id">
              <td>{{ signal.class_name }}</td>
              <td>{{ signal.as_of }}</td>
              <td>{{ signal.revision }}</td>
              <td>{{ t(`balance.signalStatus.${signal.status}`) }}</td>
              <td>
                {{ signal.detail.current_share ?? '—' }} → {{ t('balance.targetShareShort').toLowerCase() }}
                {{ signal.detail.target_share }} ±{{ signal.detail.tolerance_pp }} {{ t('balance.pp') }}
                · {{ t(`balance.snapshotStatus.${signal.detail.snapshot_status}`) }}
                <template v-if="signal.detail.limitations.length">
                  · {{ signal.detail.limitations.join(', ') }}
                </template>
              </td>
              <td>
                <template v-if="signal.detail.deviation_pp !== null">
                  {{ signal.detail.deviation_pp }} {{ t('balance.pp') }}
                </template>
                <template v-else>—</template>
              </td>
              <td>
                <template v-if="latestDecisions.get(signal.id)">
                  {{ t(`balance.decisionKind.${latestDecisions.get(signal.id)!.decision}`) }}
                  <template v-if="latestDecisions.get(signal.id)!.comment">
                    — {{ latestDecisions.get(signal.id)!.comment }}
                  </template>
                </template>
                <template v-else-if="signal.status === 'open'">
                  <button
                    type="button"
                    data-testid="balance-decide-confirmed"
                    @click="decide(signal.id, 'confirmed')"
                  >
                    {{ t('balance.decide.confirmed') }}
                  </button>
                  <button type="button" @click="decide(signal.id, 'later')">
                    {{ t('balance.decide.later') }}
                  </button>
                  <template v-if="dismissTargetId === signal.id">
                    <input
                      v-model="dismissComment"
                      type="text"
                      data-testid="balance-dismiss-comment"
                      :placeholder="t('balance.dismissComment')"
                    />
                    <button
                      type="button"
                      data-testid="balance-dismiss-submit"
                      @click="decide(signal.id, 'dismissed', dismissComment)"
                    >
                      {{ t('balance.dismissSubmit') }}
                    </button>
                  </template>
                  <button v-else type="button" @click="dismissTargetId = signal.id">
                    {{ t('balance.decide.dismissed') }}
                  </button>
                </template>
                <template v-else>—</template>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="panel-description" data-testid="balance-signals-empty">
          {{ t('balance.signalsEmpty') }}
        </p>
        <ul v-if="decisions.length" class="panel-description" data-testid="balance-decisions-history">
          <li v-for="decision in decisions" :key="decision.id">
            {{ decision.created_at }} · #{{ decision.signal_id }} ·
            {{ t(`balance.decisionKind.${decision.decision}`) }}
            <template v-if="decision.comment">— {{ decision.comment }}</template>
          </li>
        </ul>
      </section>

      <section v-if="snapshot" aria-labelledby="balance-whatif-title">
        <h3 id="balance-whatif-title">{{ t('balance.whatifTitle') }}</h3>
        <p class="panel-description">{{ t('balance.whatifIntro') }}</p>
        <form class="comparison-controls" data-testid="balance-whatif-form" @submit.prevent="runWhatIf">
          <div v-for="(row, index) in operationRows" :key="index" class="target-row">
            <label>
              {{ t('balance.operationKind') }}
              <select v-model="row.kind">
                <option value="buy">{{ t('balance.operationKind.buy') }}</option>
                <option value="sell">{{ t('balance.operationKind.sell') }}</option>
                <option value="early_close">{{ t('balance.operationKind.early_close') }}</option>
              </select>
            </label>
            <label>
              {{ t('balance.className') }}
              <select v-model="row.class_name">
                <option value="">{{ t('balance.noClass') }}</option>
                <option v-for="name in activeClassNames" :key="name" :value="name">{{ name }}</option>
              </select>
            </label>
            <label>
              {{ t('balance.operationAmount') }}
              <input v-model="row.amount" type="text" inputmode="decimal" />
            </label>
            <button type="button" @click="removeOperationRow(index)">{{ t('balance.removeClass') }}</button>
          </div>
          <button type="button" data-testid="balance-add-operation" @click="addOperationRow">
            {{ t('balance.addOperation') }}
          </button>
          <label>
            {{ t('balance.availableCash') }}
            <input v-model="whatifAvailableCash" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('balance.fee') }}
            <input v-model="whatifFee" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('balance.spread') }}
            <input v-model="whatifSpread" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('balance.taxableIncome') }}
            <input v-model="whatifTaxableIncome" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('balance.earlyClosePenalty') }}
            <input v-model="whatifPenalty" type="text" inputmode="decimal" />
          </label>
          <button type="submit">{{ t('balance.simulate') }}</button>
        </form>

        <template v-if="whatifEvaluation">
          <p class="panel-description">{{ t('balance.regulatoryNote') }}</p>
          <p
            class="panel-description"
            :class="{ 'error-text': !whatifEvaluation.result.applicable }"
            data-testid="balance-whatif-status"
            role="status"
          >
            {{ whatifEvaluation.result.applicable ? t('balance.whatifApplicable') : t('balance.whatifBlocked') }}
            <template v-if="whatifEvaluation.result.blocked.length">
              — {{ whatifEvaluation.result.blocked.join(', ') }}
            </template>
          </p>
          <table class="comparison-table" data-testid="balance-whatif-table">
            <caption class="panel-description">{{ t('balance.afterOperations') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('balance.className') }}</th>
                <th scope="col">{{ t('balance.targetShareShort') }}</th>
                <th scope="col">{{ t('balance.currentShare') }}</th>
                <th scope="col">{{ t('balance.deviation') }}</th>
                <th scope="col">{{ t('balance.breach') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in whatifEvaluation.result.classes" :key="item.class_name">
                <td>{{ item.class_name }}</td>
                <td>{{ item.target_share }} ±{{ item.tolerance_pp }} {{ t('balance.pp') }}</td>
                <td>{{ item.share ?? '—' }}</td>
                <td>
                  <template v-if="item.deviation_pp !== null">
                    {{ item.deviation_pp }} {{ t('balance.pp') }}
                  </template>
                  <template v-else>—</template>
                </td>
                <td>
                  <template v-if="item.breached !== null">
                    {{ item.breached ? t('balance.breached') : t('balance.withinBand') }}
                  </template>
                  <template v-else>—</template>
                </td>
              </tr>
            </tbody>
          </table>
          <dl class="panel-description" data-testid="balance-whatif-expenses">
            <dt>{{ t('balance.cashNeeded') }}</dt>
            <dd>{{ whatifEvaluation.result.cash_needed }} {{ whatifEvaluation.target_currency }}</dd>
            <dt>{{ t('balance.fee') }}</dt>
            <dd>{{ whatifEvaluation.result.expenses.fee ?? t('balance.expenseUnknown') }}</dd>
            <dt>{{ t('balance.spread') }}</dt>
            <dd>{{ whatifEvaluation.result.expenses.spread ?? t('balance.expenseUnknown') }}</dd>
            <dt>{{ t('balance.earlyClosePenalty') }}</dt>
            <dd>{{ whatifEvaluation.result.expenses.penalty ?? t('balance.expenseUnknown') }}</dd>
            <dt>{{ t('balance.tax') }}</dt>
            <dd>
              {{ whatifEvaluation.result.expenses.tax ?? t('balance.expenseUnknown') }}
              <template v-if="whatifEvaluation.result.expenses.tax_rule_version">
                ({{ whatifEvaluation.result.expenses.tax_rule_version }})
              </template>
            </dd>
            <dt>{{ t('balance.expensesTotal') }}</dt>
            <dd>{{ whatifEvaluation.result.expenses.total ?? t('balance.expenseUnknown') }}</dd>
          </dl>
          <ul class="panel-description" data-testid="balance-whatif-assumptions">
            <li v-for="assumption in whatifEvaluation.result.assumptions" :key="assumption">
              {{ assumption }}
            </li>
          </ul>
          <form class="comparison-controls" data-testid="balance-plan-form" @submit.prevent="submitPlan">
            <label>
              {{ t('balance.planName') }}
              <input v-model="planName" type="text" required />
            </label>
            <button type="submit">{{ t('balance.savePlan') }}</button>
          </form>
        </template>

        <section aria-labelledby="balance-plans-title">
          <h4 id="balance-plans-title">{{ t('balance.plansTitle') }}</h4>
          <table v-if="plans.length" class="comparison-table" data-testid="balance-plans-table">
            <caption class="panel-description">{{ t('balance.plansCaption') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('balance.planName') }}</th>
                <th scope="col">{{ t('balance.asOf') }}</th>
                <th scope="col">{{ t('balance.version') }}</th>
                <th scope="col">{{ t('balance.expensesTotal') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="plan in plans" :key="plan.id">
                <td>{{ plan.name }}</td>
                <td>{{ plan.as_of }}</td>
                <td>{{ plan.version_id }}</td>
                <td>{{ plan.result.expenses.total ?? t('balance.expenseUnknown') }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="panel-description" data-testid="balance-plans-empty">
            {{ t('balance.plansEmpty') }}
          </p>
        </section>
      </section>

      <section aria-labelledby="balance-scope-title">
        <h3 id="balance-scope-title">{{ t('balance.scopeTitle') }}</h3>
        <form class="comparison-controls" data-testid="balance-scope-form" @submit.prevent="submitScope">
          <label v-for="account in accounts" :key="account.id">
            <input v-model="scopeIds" type="checkbox" :value="account.id" />
            {{ account.name }} ({{ account.organization || account.currency }})
          </label>
          <button type="submit">{{ t('balance.scopeSave') }}</button>
        </form>
      </section>

      <section aria-labelledby="balance-version-title">
        <h3 id="balance-version-title">{{ t('balance.versionTitle') }}</h3>
        <form
          class="comparison-controls"
          data-testid="balance-version-form"
          @submit.prevent="submitVersion"
        >
          <div v-for="(row, index) in targetRows" :key="index" class="target-row">
            <label>
              {{ t('balance.className') }}
              <input v-model="row.class_name" type="text" />
            </label>
            <label>
              {{ t('balance.targetShare') }}
              <input v-model="row.target_share" type="text" inputmode="decimal" />
            </label>
            <label>
              {{ t('balance.tolerance') }}
              <input v-model="row.tolerance_pp" type="text" inputmode="decimal" />
            </label>
            <button type="button" @click="removeTargetRow(index)">{{ t('balance.removeClass') }}</button>
          </div>
          <button type="button" @click="addTargetRow">{{ t('balance.addClass') }}</button>
          <label>
            {{ t('balance.reviewHorizon') }}
            <input v-model="reviewHorizonDays" type="number" min="1" />
          </label>
          <fieldset class="constraints">
            <legend>{{ t('balance.constraints') }}</legend>
            <label>
              <input v-model="constraintNoNewTrades" type="checkbox" />
              {{ t('balance.constraint.no_new_trades') }}
            </label>
            <label>
              <input v-model="constraintExpenseLimit" type="checkbox" />
              {{ t('balance.constraint.expense_limit') }}
            </label>
            <label>
              <input v-model="constraintDepositDates" type="checkbox" />
              {{ t('balance.constraint.deposit_dates') }}
            </label>
          </fieldset>
          <label>
            {{ t('balance.expenseLimit') }}
            <input v-model="expenseLimit" type="text" inputmode="decimal" />
          </label>
          <button type="submit">{{ t('balance.saveVersion') }}</button>
        </form>

        <table v-if="detail.versions.length" class="comparison-table" data-testid="balance-versions-table">
          <caption class="panel-description">{{ t('balance.versionsCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('balance.version') }}</th>
              <th scope="col">{{ t('balance.status') }}</th>
              <th scope="col">{{ t('balance.targets') }}</th>
              <th scope="col">{{ t('balance.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="version in detail.versions" :key="version.id">
              <td>{{ version.version }}</td>
              <td>{{ t(`balance.versionStatus.${version.status}`) }}</td>
              <td>
                <template v-for="target in version.targets" :key="target.class_name">
                  {{ target.class_name }}: {{ target.target_share }} ±{{ target.tolerance_pp }} {{ t('balance.pp') }};
                </template>
              </td>
              <td>
                <template v-if="version.status === 'draft'">
                  <button type="button" @click="runValidation(version.id)">
                    {{ t('balance.validate') }}
                  </button>
                  <template v-if="activateConfirmId === version.id">
                    <button type="button" @click="submitActivate(version.id)">
                      {{ t('balance.activateConfirm') }}
                    </button>
                    <button type="button" @click="activateConfirmId = null">
                      {{ t('balance.activateCancel') }}
                    </button>
                  </template>
                  <button v-else type="button" @click="activateConfirmId = version.id">
                    {{ t('balance.activate') }}
                  </button>
                </template>
                <template v-else>—</template>
              </td>
            </tr>
          </tbody>
        </table>

        <ul v-if="issues.length" class="error-list" data-testid="balance-issues" role="alert">
          <li v-for="issue in issues" :key="issue.field">{{ issue.code }} — {{ issue.detail }}</li>
        </ul>
      </section>

      <section v-if="positions.length" aria-labelledby="balance-mapping-title">
        <h3 id="balance-mapping-title">{{ t('balance.mappingTitle') }}</h3>
        <p class="panel-description">{{ t('balance.mappingIntro') }}</p>
        <form
          class="comparison-controls"
          data-testid="balance-mapping-form"
          @submit.prevent="submitClassification"
        >
          <table class="comparison-table" data-testid="balance-mapping-table">
            <caption class="panel-description">{{ t('balance.mappingCaption') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('balance.position') }}</th>
                <th scope="col">{{ t('balance.className') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="position in positions" :key="position.id">
                <td>#{{ position.id }} {{ position.asset_ref }} ({{ position.unit }})</td>
                <td>
                  <select v-model="mappingDraft[position.id]">
                    <option value="">{{ t('balance.noClass') }}</option>
                    <option v-for="name in classNames" :key="name" :value="name">{{ name }}</option>
                  </select>
                </td>
              </tr>
            </tbody>
          </table>
          <button type="submit">{{ t('balance.mappingSave') }}</button>
        </form>
      </section>
      <p v-else class="panel-description">{{ t('balance.mappingEmpty') }}</p>
    </template>

    <section aria-labelledby="balance-notifications-title">
      <h3 id="balance-notifications-title">{{ t('balance.notificationsTitle') }}</h3>
      <p class="panel-description">{{ t('balance.notificationsNote') }}</p>
      <label>
        <input
          type="checkbox"
          data-testid="balance-notif-toggle"
          :checked="signalNotificationsEnabled"
          @change="toggleSignalNotifications"
        />
        {{ t('balance.notifToggle') }}
      </label>
      <ul v-if="notifications.length" data-testid="balance-notifications-list">
        <li v-for="notification in notifications" :key="notification.id">
          {{ t(`balance.notificationKind.${notification.kind}`) }}:
          {{ notification.payload.class_name }}
          {{ notification.payload.deviation_pp ?? '—' }} {{ t('balance.pp') }} ·
          {{ notification.payload.as_of }}
          <template v-if="notification.read_at">— {{ t('balance.notificationRead') }}</template>
          <button v-else type="button" @click="submitMarkRead(notification.id)">
            {{ t('balance.markRead') }}
          </button>
        </li>
      </ul>
      <p v-else class="panel-description" data-testid="balance-notifications-empty">
        {{ t('balance.notificationsEmpty') }}
      </p>
    </section>
  </section>
</template>
