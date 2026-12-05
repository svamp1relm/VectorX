<script setup lang="ts">
// Manual capital accounting (stage 4, S2.1): accounts, versioned positions,
// drafts and archiving with an explicit confirmation. No computation here —
// the backend validates, versions and stores everything.
import { onMounted, ref } from 'vue'
import {
  addCapitalPosition,
  archiveCapitalAccount,
  checkCapitalPosition,
  confirmCapitalImport,
  connectCapitalAccount,
  correctCapitalPosition,
  createCapitalAccount,
  createCapitalImport,
  getCapitalDashboard,
  getCapitalPositionHistory,
  listCapitalAccounts,
  listCapitalConnections,
  listCapitalPositions,
  listCapitalReconciliations,
  resolveCapitalReconciliation,
  revokeCapitalConnection,
  syncCapitalConnection,
} from '../api'
import { usePreferences } from '../preferences'
import type {
  CapitalAccount,
  CapitalAccountKind,
  CapitalAssetKind,
  CapitalConnection,
  CapitalDashboard,
  CapitalImportPreview,
  CapitalPosition,
  CapitalPositionVersion,
  CapitalReconciliation,
  CapitalReconciliationResolution,
} from '../types'

const { t } = usePreferences()

const accountKinds: CapitalAccountKind[] = [
  'cash',
  'deposit',
  'brokerage',
  'metal',
  'crypto',
  'other',
]
const assetKinds: CapitalAssetKind[] = [
  'currency',
  'deposit',
  'security',
  'metal',
  'crypto',
  'unsupported',
]

const accounts = ref<CapitalAccount[]>([])
const dashboard = ref<CapitalDashboard | null>(null)
const connections = ref<CapitalConnection[]>([])
const loading = ref(false)
const errorMessage = ref('')
const selectedId = ref<number | null>(null)
const positions = ref<CapitalPosition[]>([])
const history = ref<Record<number, CapitalPositionVersion[]>>({})

const newOrganization = ref('')
const newKind = ref<CapitalAccountKind>('cash')
const newName = ref('')
const newCurrency = ref('RUB')
const newNote = ref('')
const allowDuplicate = ref(false)

const posAssetKind = ref<CapitalAssetKind>('currency')
const posAssetRef = ref('')
const posUnit = ref('')
const posQuantity = ref('')
const posPrice = ref('')
const posPriceCurrency = ref('')
const posPriceAsOf = ref('')
const posDraft = ref(false)

const correctingId = ref<number | null>(null)
const correctionQuantity = ref('')
const correctionNote = ref('')

const archiveConfirmId = ref<number | null>(null)

const connAccountId = ref<number | null>(null)
const connProvider = ref('demo-broker')
const connToken = ref('')
const connScopes = ref('balances:read, positions:read')
const connRevokeConfirmId = ref<number | null>(null)
const connectionProviders = ['demo-broker']

async function loadConnections() {
  try {
    connections.value = await listCapitalConnections()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitConnection() {
  if (connAccountId.value === null) return
  errorMessage.value = ''
  try {
    await connectCapitalAccount({
      account_id: connAccountId.value,
      provider: connProvider.value,
      token: connToken.value,
      scopes: connScopes.value
        .split(',')
        .map((scope) => scope.trim())
        .filter((scope) => scope !== ''),
    })
    connToken.value = ''
    await loadConnections()
    await loadDashboard()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitConnectionSync(connection: CapitalConnection) {
  errorMessage.value = ''
  try {
    await syncCapitalConnection(connection.id)
    await loadConnections()
    await loadDashboard()
    if (selectedId.value !== null) {
      positions.value = await listCapitalPositions(selectedId.value)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitConnectionRevoke(connection: CapitalConnection) {
  errorMessage.value = ''
  try {
    await revokeCapitalConnection(connection.id, true)
    connRevokeConfirmId.value = null
    await loadConnections()
    await loadDashboard()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function accountName(accountId: number): string {
  return accounts.value.find((account) => account.id === accountId)?.name ?? `#${accountId}`
}

const reconciliations = ref<CapitalReconciliation[]>([])
const recPositionId = ref<number | null>(null)
const recExpected = ref('')
const recNote = ref('')
const recResolveArmed = ref<{ id: number; resolution: CapitalReconciliationResolution } | null>(
  null,
)

async function loadReconciliations(accountId: number) {
  try {
    reconciliations.value = await listCapitalReconciliations(accountId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitReconciliationCheck() {
  if (selectedId.value === null || recPositionId.value === null) return
  errorMessage.value = ''
  try {
    await checkCapitalPosition(selectedId.value, {
      position_id: recPositionId.value,
      expected_quantity: recExpected.value,
      note: recNote.value,
    })
    recExpected.value = ''
    recNote.value = ''
    await loadReconciliations(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitReconciliationResolve(
  item: CapitalReconciliation,
  resolution: CapitalReconciliationResolution,
) {
  errorMessage.value = ''
  try {
    await resolveCapitalReconciliation(item.id, resolution, true)
    recResolveArmed.value = null
    if (selectedId.value !== null) {
      await loadReconciliations(selectedId.value)
      positions.value = await listCapitalPositions(selectedId.value)
      await loadDashboard()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function positionLabel(positionId: number): string {
  const position = positions.value.find((p) => p.id === positionId)
  return position ? `${position.asset_ref} (${position.unit})` : `#${positionId}`
}

const importFilename = ref('')
const importContent = ref('')
const importMapping = ref('')
const importPreview = ref<CapitalImportPreview | null>(null)

function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  importFilename.value = file.name
  const reader = new FileReader()
  reader.onload = () => {
    importContent.value = String(reader.result ?? '')
  }
  reader.readAsText(file)
}

function parseMapping(): Record<string, string> {
  const mapping: Record<string, string> = {}
  for (const pair of importMapping.value.split(',')) {
    const [canonical, source] = pair.split('=').map((part) => part.trim())
    if (canonical && source) mapping[canonical] = source
  }
  return mapping
}

async function submitImportPreview() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    importPreview.value = await createCapitalImport({
      account_id: selectedId.value,
      filename: importFilename.value || 'paste.csv',
      content: importContent.value,
      mapping: parseMapping(),
    })
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitImportConfirm(mode: 'all' | 'valid_only') {
  if (importPreview.value === null || selectedId.value === null) return
  errorMessage.value = ''
  try {
    importPreview.value = await confirmCapitalImport(importPreview.value.session.id, mode)
    if (importPreview.value.session.status === 'confirmed') {
      positions.value = await listCapitalPositions(selectedId.value)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function discardImportPreview() {
  importPreview.value = null
  importContent.value = ''
  importFilename.value = ''
  importMapping.value = ''
}

function downloadErrorReport() {
  const preview = importPreview.value
  if (!preview) return
  const header = 'row_no,status,reason,payload'
  const lines = preview.rows
    .filter((row) => row.status === 'error')
    .map((row) =>
      [row.row_no, row.status, `"${(row.reason ?? '').replaceAll('"', '""')}"`, JSON.stringify(row.payload)].join(','),
    )
  const blob = new Blob([[header, ...lines].join('\n')], { type: 'text/csv' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `import-${preview.session.id}-errors.csv`
  link.click()
  URL.revokeObjectURL(link.href)
}

async function loadDashboard() {
  try {
    dashboard.value = await getCapitalDashboard()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function loadAccounts() {
  loading.value = true
  errorMessage.value = ''
  try {
    accounts.value = await listCapitalAccounts(true)
    if (selectedId.value !== null && !accounts.value.some((a) => a.id === selectedId.value)) {
      selectedId.value = null
      positions.value = []
    }
    await loadDashboard()
    await loadConnections()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
}

async function submitAccount() {
  errorMessage.value = ''
  try {
    const account = await createCapitalAccount({
      organization: newOrganization.value,
      kind: newKind.value,
      name: newName.value,
      currency: newCurrency.value,
      note: newNote.value,
      allow_duplicate: allowDuplicate.value,
    })
    newName.value = ''
    newNote.value = ''
    allowDuplicate.value = false
    await loadAccounts()
    selectAccount(account.id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function selectAccount(id: number) {
  selectedId.value = id
  history.value = {}
  correctingId.value = null
  importPreview.value = null
  errorMessage.value = ''
  try {
    positions.value = await listCapitalPositions(id)
    await loadDashboard()
    await loadReconciliations(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitPosition() {
  if (selectedId.value === null) return
  errorMessage.value = ''
  try {
    await addCapitalPosition(selectedId.value, {
      asset_kind: posAssetKind.value,
      asset_ref: posAssetRef.value,
      unit: posUnit.value,
      quantity: posQuantity.value,
      price: posPrice.value.trim() === '' ? null : posPrice.value,
      price_currency: posPriceCurrency.value.trim() === '' ? null : posPriceCurrency.value,
      price_as_of: posPriceAsOf.value === '' ? null : posPriceAsOf.value,
      status: posDraft.value ? 'draft' : 'confirmed',
    })
    posAssetRef.value = ''
    posUnit.value = ''
    posQuantity.value = ''
    posPrice.value = ''
    posPriceCurrency.value = ''
    posPriceAsOf.value = ''
    posDraft.value = false
    await selectAccount(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function startCorrection(position: CapitalPosition) {
  correctingId.value = position.id
  correctionQuantity.value = ''
  correctionNote.value = ''
}

async function submitCorrection(position: CapitalPosition) {
  errorMessage.value = ''
  try {
    await correctCapitalPosition(position.id, {
      quantity: correctionQuantity.value,
      note: correctionNote.value,
    })
    correctingId.value = null
    if (selectedId.value !== null) await selectAccount(selectedId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function toggleHistory(position: CapitalPosition) {
  if (history.value[position.id]) {
    const next = { ...history.value }
    delete next[position.id]
    history.value = next
    return
  }
  errorMessage.value = ''
  try {
    history.value = {
      ...history.value,
      [position.id]: await getCapitalPositionHistory(position.id),
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

async function submitArchive(account: CapitalAccount) {
  errorMessage.value = ''
  try {
    await archiveCapitalAccount(account.id, true)
    archiveConfirmId.value = null
    await loadAccounts()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error)
  }
}

function formatPrice(position: CapitalPosition): string {
  const current = position.current
  if (current.price === null) return t('accounts.unknownPrice')
  return `${current.price} ${current.price_currency ?? ''} (${current.price_as_of ?? '—'})`
}

function formatShare(share: string | null): string {
  if (share === null) return '—'
  return `${(Number(share) * 100).toFixed(1)}%`
}

function completenessGaps(data: CapitalDashboard): string[] {
  const c = data.completeness
  const gaps: string[] = []
  if (c.price_unknown) gaps.push(t('dashboard.priceUnknown').replace('{count}', String(c.price_unknown)))
  if (c.fx_unknown) gaps.push(t('dashboard.fxUnknown').replace('{count}', String(c.fx_unknown)))
  if (c.drafts) gaps.push(t('dashboard.drafts').replace('{count}', String(c.drafts)))
  if (c.unsupported) gaps.push(t('dashboard.unsupported').replace('{count}', String(c.unsupported)))
  if (c.stale_prices) gaps.push(t('dashboard.stale').replace('{count}', String(c.stale_prices)))
  if (c.archived_accounts) gaps.push(t('dashboard.archived').replace('{count}', String(c.archived_accounts)))
  if (c.unconnected_accounts) gaps.push(t('dashboard.unconnected').replace('{count}', String(c.unconnected_accounts)))
  return gaps
}

onMounted(loadAccounts)
</script>

<template>
  <section class="comparison-view" aria-labelledby="accounts-title">
    <h1 id="accounts-title">{{ t('accounts.title') }}</h1>
    <p class="panel-description">{{ t('accounts.intro') }}</p>

    <section v-if="dashboard" aria-labelledby="dashboard-title" data-testid="capital-dashboard">
      <h2 id="dashboard-title">{{ t('dashboard.title') }}</h2>
      <p>
        <strong data-testid="dashboard-total">
          <template v-if="dashboard.total !== null">
            {{ dashboard.total }} {{ dashboard.target_currency }}
          </template>
          <template v-else>— {{ t('dashboard.unknownTotal') }}</template>
        </strong>
        <span> {{ t('dashboard.asOf').replace('{date}', dashboard.as_of) }}</span>
      </p>
      <p class="panel-description" data-testid="dashboard-completeness">
        {{ dashboard.complete ? t('dashboard.complete') : t('dashboard.incomplete') }} —
        {{
          t('dashboard.completeness')
            .replace('{valued}', String(dashboard.completeness.positions_valued))
            .replace('{total}', String(dashboard.completeness.positions_total))
        }}<template v-for="gap in completenessGaps(dashboard)" :key="gap">; {{ gap }}</template>
      </p>

      <table v-if="dashboard.accounts.length" class="comparison-table" data-testid="dashboard-accounts">
        <caption class="panel-description">
          {{ t('dashboard.byAccount') }}
        </caption>
        <thead>
          <tr>
            <th>{{ t('accounts.name') }}</th>
            <th>{{ t('dashboard.value') }}</th>
            <th>{{ t('dashboard.share') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="entry in dashboard.accounts" :key="entry.account.id">
            <td>{{ entry.account.name }}</td>
            <td>
              <template v-if="entry.valuation.total !== null">
                {{ entry.valuation.total }} {{ dashboard.target_currency }}
              </template>
              <template v-else>—</template>
            </td>
            <td>{{ formatShare(entry.share) }}</td>
          </tr>
        </tbody>
      </table>

      <table
        v-if="dashboard.shares_by_asset_kind.length"
        class="comparison-table"
        data-testid="dashboard-by-kind"
      >
        <caption class="panel-description">
          {{ t('dashboard.byAssetKind') }}
        </caption>
        <thead>
          <tr>
            <th>{{ t('accounts.assetKind') }}</th>
            <th>{{ t('dashboard.value') }}</th>
            <th>{{ t('dashboard.share') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="share in dashboard.shares_by_asset_kind" :key="share.key">
            <td>{{ t(`accounts.assetKind.${share.key}`) }}</td>
            <td>{{ share.value }} {{ dashboard.target_currency }}</td>
            <td>{{ formatShare(share.share) }}</td>
          </tr>
        </tbody>
      </table>

      <table
        v-if="dashboard.shares_by_organization.length"
        class="comparison-table"
        data-testid="dashboard-by-organization"
      >
        <caption class="panel-description">
          {{ t('dashboard.byOrganization') }}
        </caption>
        <thead>
          <tr>
            <th>{{ t('accounts.organization') }}</th>
            <th>{{ t('dashboard.value') }}</th>
            <th>{{ t('dashboard.share') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="share in dashboard.shares_by_organization" :key="share.key">
            <td>{{ share.key }}</td>
            <td>{{ share.value }} {{ dashboard.target_currency }}</td>
            <td>{{ formatShare(share.share) }}</td>
          </tr>
        </tbody>
      </table>

      <table
        v-if="dashboard.movements.length"
        class="comparison-table"
        data-testid="dashboard-movements"
      >
        <caption class="panel-description">
          {{ t('dashboard.movements') }}
        </caption>
        <thead>
          <tr>
            <th>{{ t('accounts.currency') }}</th>
            <th>{{ t('dashboard.deposits') }}</th>
            <th>{{ t('dashboard.withdrawals') }}</th>
            <th>{{ t('dashboard.net') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="movement in dashboard.movements" :key="movement.currency">
            <td>{{ movement.currency }}</td>
            <td>{{ movement.deposits }}</td>
            <td>{{ movement.withdrawals }}</td>
            <td>{{ movement.net }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <form class="comparison-controls" data-testid="account-form" @submit.prevent="submitAccount">
      <label>
        {{ t('accounts.organization') }}
        <input v-model="newOrganization" type="text" />
      </label>
      <label>
        {{ t('accounts.kind') }}
        <select v-model="newKind">
          <option v-for="kind in accountKinds" :key="kind" :value="kind">
            {{ t(`accounts.kind.${kind}`) }}
          </option>
        </select>
      </label>
      <label>
        {{ t('accounts.name') }}
        <input v-model="newName" type="text" required />
      </label>
      <label>
        {{ t('accounts.currency') }}
        <input v-model="newCurrency" type="text" minlength="3" maxlength="3" required />
      </label>
      <label>
        {{ t('accounts.note') }}
        <input v-model="newNote" type="text" />
      </label>
      <label>
        <input v-model="allowDuplicate" type="checkbox" />
        {{ t('accounts.allowDuplicate') }}
      </label>
      <button type="submit">{{ t('accounts.create') }}</button>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="loading" class="panel-description">{{ t('state.loading') }}</p>

    <table v-if="accounts.length" class="comparison-table" data-testid="accounts-table">
      <thead>
        <tr>
          <th>{{ t('accounts.name') }}</th>
          <th>{{ t('accounts.organization') }}</th>
          <th>{{ t('accounts.kind') }}</th>
          <th>{{ t('accounts.currency') }}</th>
          <th>{{ t('accounts.status') }}</th>
          <th>{{ t('accounts.actions') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="account in accounts" :key="account.id">
          <td>{{ account.name }}</td>
          <td>{{ account.organization || '—' }}</td>
          <td>{{ t(`accounts.kind.${account.kind}`) }}</td>
          <td>{{ account.currency }}</td>
          <td>{{ t(`accounts.status.${account.status}`) }}</td>
          <td>
            <button
              type="button"
              :aria-pressed="selectedId === account.id"
              @click="selectAccount(account.id)"
            >
              {{ t('accounts.open') }}
            </button>
            <template v-if="account.status === 'active'">
              <button
                v-if="archiveConfirmId !== account.id"
                type="button"
                @click="archiveConfirmId = account.id"
              >
                {{ t('accounts.archive') }}
              </button>
              <template v-else>
                <button type="button" @click="submitArchive(account)">
                  {{ t('accounts.archiveConfirm') }}
                </button>
                <button type="button" @click="archiveConfirmId = null">
                  {{ t('accounts.archiveCancel') }}
                </button>
              </template>
            </template>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else-if="!loading" class="panel-description">{{ t('accounts.empty') }}</p>

    <section aria-labelledby="connections-title">
      <h2 id="connections-title">{{ t('connections.title') }}</h2>
      <p class="panel-description">{{ t('connections.intro') }}</p>

      <form
        v-if="accounts.some((a) => a.status === 'active')"
        class="comparison-controls"
        data-testid="connection-form"
        @submit.prevent="submitConnection"
      >
        <label>
          {{ t('connections.account') }}
          <select v-model.number="connAccountId" required>
            <option
              v-for="account in accounts.filter((a) => a.status === 'active')"
              :key="account.id"
              :value="account.id"
            >
              {{ account.name }}
            </option>
          </select>
        </label>
        <label>
          {{ t('connections.provider') }}
          <select v-model="connProvider">
            <option v-for="provider in connectionProviders" :key="provider" :value="provider">
              {{ provider }}
            </option>
          </select>
        </label>
        <label>
          {{ t('connections.token') }}
          <input v-model="connToken" type="password" required autocomplete="off" />
        </label>
        <label>
          {{ t('connections.scopes') }}
          <input v-model="connScopes" type="text" />
        </label>
        <button type="submit">{{ t('connections.connect') }}</button>
      </form>

      <table v-if="connections.length" class="comparison-table" data-testid="connections-table">
        <thead>
          <tr>
            <th>{{ t('connections.account') }}</th>
            <th>{{ t('connections.provider') }}</th>
            <th>{{ t('accounts.status') }}</th>
            <th>{{ t('connections.lastSync') }}</th>
            <th>{{ t('connections.lastError') }}</th>
            <th>{{ t('accounts.actions') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="connection in connections" :key="connection.id">
            <td>{{ accountName(connection.account_id) }}</td>
            <td>{{ connection.provider }}</td>
            <td>{{ t(`connections.status.${connection.status}`) }}</td>
            <td>{{ connection.last_synced_at ?? '—' }}</td>
            <td>{{ connection.last_error ?? '—' }}</td>
            <td>
              <template v-if="connection.status !== 'revoked'">
                <button type="button" @click="submitConnectionSync(connection)">
                  {{ t('connections.syncNow') }}
                </button>
                <button
                  v-if="connRevokeConfirmId !== connection.id"
                  type="button"
                  @click="connRevokeConfirmId = connection.id"
                >
                  {{ t('connections.revoke') }}
                </button>
                <template v-else>
                  <button type="button" @click="submitConnectionRevoke(connection)">
                    {{ t('connections.revokeConfirm') }}
                  </button>
                  <button type="button" @click="connRevokeConfirmId = null">
                    {{ t('accounts.archiveCancel') }}
                  </button>
                </template>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="panel-description">{{ t('connections.empty') }}</p>
    </section>

    <template v-if="selectedId !== null">
      <section aria-labelledby="positions-title">
        <h2 id="positions-title">{{ t('accounts.positionsTitle') }}</h2>

        <form
          class="comparison-controls"
          data-testid="position-form"
          @submit.prevent="submitPosition"
        >
          <label>
            {{ t('accounts.assetKind') }}
            <select v-model="posAssetKind">
              <option v-for="kind in assetKinds" :key="kind" :value="kind">
                {{ t(`accounts.assetKind.${kind}`) }}
              </option>
            </select>
          </label>
          <label>
            {{ t('accounts.assetRef') }}
            <input v-model="posAssetRef" type="text" required />
          </label>
          <label>
            {{ t('accounts.unit') }}
            <input v-model="posUnit" type="text" required />
          </label>
          <label>
            {{ t('accounts.quantity') }}
            <input v-model="posQuantity" type="text" inputmode="decimal" required />
          </label>
          <label>
            {{ t('accounts.price') }}
            <input v-model="posPrice" type="text" inputmode="decimal" />
          </label>
          <label>
            {{ t('accounts.priceCurrency') }}
            <input v-model="posPriceCurrency" type="text" minlength="3" maxlength="3" />
          </label>
          <label>
            {{ t('accounts.priceAsOf') }}
            <input v-model="posPriceAsOf" type="date" />
          </label>
          <label>
            <input v-model="posDraft" type="checkbox" />
            {{ t('accounts.saveAsDraft') }}
          </label>
          <button type="submit">{{ t('accounts.addPosition') }}</button>
        </form>

        <table v-if="positions.length" class="comparison-table" data-testid="positions-table">
          <thead>
            <tr>
              <th>{{ t('accounts.assetKind') }}</th>
              <th>{{ t('accounts.assetRef') }}</th>
              <th>{{ t('accounts.quantity') }}</th>
              <th>{{ t('accounts.price') }}</th>
              <th>{{ t('accounts.status') }}</th>
              <th>{{ t('accounts.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="position in positions" :key="position.id">
              <tr>
                <td>{{ t(`accounts.assetKind.${position.asset_kind}`) }}</td>
                <td>{{ position.asset_ref }} ({{ position.unit }})</td>
                <td>{{ position.current.quantity }}</td>
                <td>{{ formatPrice(position) }}</td>
                <td>{{ t(`accounts.entryStatus.${position.current.status}`) }}</td>
                <td>
                  <button type="button" @click="startCorrection(position)">
                    {{ t('accounts.correct') }}
                  </button>
                  <button type="button" @click="toggleHistory(position)">
                    {{ t('accounts.history') }}
                  </button>
                </td>
              </tr>
              <tr v-if="correctingId === position.id">
                <td colspan="6">
                  <form
                    class="comparison-controls"
                    :data-testid="`correction-form-${position.id}`"
                    @submit.prevent="submitCorrection(position)"
                  >
                    <label>
                      {{ t('accounts.quantity') }}
                      <input v-model="correctionQuantity" type="text" inputmode="decimal" required />
                    </label>
                    <label>
                      {{ t('accounts.note') }}
                      <input v-model="correctionNote" type="text" />
                    </label>
                    <button type="submit">{{ t('accounts.correctSubmit') }}</button>
                  </form>
                </td>
              </tr>
              <tr v-if="history[position.id]">
                <td colspan="6">
                  <ul>
                    <li v-for="entry in history[position.id]" :key="entry.id">
                      v{{ entry.version }} — {{ entry.quantity }}
                      <span v-if="entry.note">({{ entry.note }})</span>
                      — {{ entry.created_at }}
                    </li>
                  </ul>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
        <p v-else class="panel-description">{{ t('accounts.noPositions') }}</p>
      </section>

      <section aria-labelledby="reconciliation-title">
        <h2 id="reconciliation-title">{{ t('reconciliation.title') }}</h2>
        <p class="panel-description">{{ t('reconciliation.intro') }}</p>

        <form
          v-if="positions.length"
          class="comparison-controls"
          data-testid="reconciliation-form"
          @submit.prevent="submitReconciliationCheck"
        >
          <label>
            {{ t('reconciliation.position') }}
            <select v-model.number="recPositionId" required>
              <option v-for="position in positions" :key="position.id" :value="position.id">
                {{ position.asset_ref }} ({{ position.unit }})
              </option>
            </select>
          </label>
          <label>
            {{ t('reconciliation.expected') }}
            <input v-model="recExpected" type="text" inputmode="decimal" required />
          </label>
          <label>
            {{ t('accounts.note') }}
            <input v-model="recNote" type="text" />
          </label>
          <button type="submit">{{ t('reconciliation.check') }}</button>
        </form>

        <table
          v-if="reconciliations.length"
          class="comparison-table"
          data-testid="reconciliations-table"
        >
          <thead>
            <tr>
              <th>{{ t('reconciliation.position') }}</th>
              <th>{{ t('reconciliation.expected') }}</th>
              <th>{{ t('reconciliation.actual') }}</th>
              <th>{{ t('accounts.status') }}</th>
              <th>{{ t('accounts.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in reconciliations" :key="item.id">
              <td>{{ positionLabel(item.position_id) }}</td>
              <td>{{ item.expected }}</td>
              <td>{{ item.actual }}</td>
              <td>
                {{ t(`reconciliation.status.${item.status}`) }}
                <span v-if="item.resolution">
                  — {{ t(`reconciliation.resolution.${item.resolution}`) }}
                </span>
              </td>
              <td>
                <template v-if="item.status === 'mismatch'">
                  <template
                    v-for="resolution in (['statement', 'current'] as const)"
                    :key="resolution"
                  >
                    <button
                      v-if="
                        recResolveArmed?.id === item.id &&
                        recResolveArmed?.resolution === resolution
                      "
                      type="button"
                      :data-testid="`reconciliation-confirm-${resolution}`"
                      @click="submitReconciliationResolve(item, resolution)"
                    >
                      {{ t('reconciliation.confirm') }}
                    </button>
                    <button
                      v-else
                      type="button"
                      @click="recResolveArmed = { id: item.id, resolution }"
                    >
                      {{ t(`reconciliation.resolve.${resolution}`) }}
                    </button>
                  </template>
                </template>
                <span v-else>—</span>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="panel-description">{{ t('reconciliation.empty') }}</p>
      </section>

      <section aria-labelledby="import-title">
        <h2 id="import-title">{{ t('accounts.importTitle') }}</h2>
        <p class="panel-description">{{ t('accounts.importIntro') }}</p>
        <form
          class="comparison-controls"
          data-testid="import-form"
          @submit.prevent="submitImportPreview"
        >
          <label>
            {{ t('accounts.importFile') }}
            <input type="file" accept=".csv,text/csv,text/plain" @change="onImportFile" />
          </label>
          <label>
            {{ t('accounts.importContent') }}
            <textarea v-model="importContent" rows="5" required></textarea>
          </label>
          <label>
            {{ t('accounts.importMapping') }}
            <input
              v-model="importMapping"
              type="text"
              placeholder="asset_kind=Тип, asset_ref=Актив"
            />
          </label>
          <button type="submit" :disabled="importContent.trim() === ''">
            {{ t('accounts.importPreviewSubmit') }}
          </button>
        </form>

        <template v-if="importPreview">
          <table class="comparison-table" data-testid="import-preview-table">
            <thead>
              <tr>
                <th>#</th>
                <th>{{ t('accounts.importRowStatus') }}</th>
                <th>{{ t('accounts.importRowReason') }}</th>
                <th>{{ t('accounts.importRowValues') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in importPreview.rows" :key="row.id">
                <td>{{ row.row_no }}</td>
                <td>{{ t(`accounts.importStatus.${row.status}`) }}</td>
                <td>{{ row.reason ?? '—' }}</td>
                <td>
                  {{ row.payload.asset_kind }} {{ row.payload.asset_ref }}
                  {{ row.payload.quantity }} {{ row.payload.unit }}
                </td>
              </tr>
            </tbody>
          </table>

          <template v-if="importPreview.session.status === 'preview'">
            <button type="button" data-testid="import-confirm-all" @click="submitImportConfirm('all')">
              {{ t('accounts.importConfirmAll') }}
            </button>
            <button type="button" @click="submitImportConfirm('valid_only')">
              {{ t('accounts.importConfirmValid') }}
            </button>
            <button
              v-if="importPreview.rows.some((row) => row.status === 'error')"
              type="button"
              @click="downloadErrorReport"
            >
              {{ t('accounts.importErrorsDownload') }}
            </button>
            <button type="button" @click="discardImportPreview">
              {{ t('accounts.importDiscard') }}
            </button>
          </template>
          <p v-else class="panel-description" data-testid="import-report">
            {{
              t('accounts.importReport')
                .replace('{added}', String(importPreview.session.report.added ?? 0))
                .replace('{duplicates}', String(importPreview.session.report.duplicates_skipped ?? 0))
                .replace('{errors}', String(importPreview.session.report.errors_skipped ?? 0))
            }}
          </p>
        </template>
      </section>
    </template>
  </section>
</template>
