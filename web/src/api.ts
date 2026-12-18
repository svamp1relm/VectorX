// Thin HTTP client for the VectorX API (api/main.py). No computation here —
// only fetch + JSON parsing; the backend computes everything.

import type {
  AnalysisResult,
  AutomationCommandResult,
  AutomationConfig,
  AutomationConfigCreatePayload,
  AutomationEvent,
  AutomationOrder,
  AutomationReadiness,
  BatchCreateRequest,
  BatchDetail,
  BatchSummary,
  BlockBootstrapRequest,
  BlockBootstrapResult,
  BalanceClassification,
  BalanceConfig,
  BalanceConfigDetail,
  BalanceDecisionKind,
  BalanceNotification,
  BalanceNotificationPrefs,
  BalancePlan,
  BalanceSignal,
  BalanceSignalDecision,
  BalanceSnapshot,
  BalanceValidationIssue,
  BalanceWhatIfEvaluation,
  BalanceWhatIfInputs,
  BalanceWhatIfOperation,
  BalanceVersion,
  BalanceVersionCreatePayload,
  CapitalAccount,
  CapitalAccountCreatePayload,
  CapitalAccountValuation,
  CapitalConnection,
  CapitalConnectionCreatePayload,
  CapitalConnectionSyncSummary,
  CapitalDashboard,
  CapitalFxRate,
  CapitalImportCreatePayload,
  CapitalImportPreview,
  CapitalPosition,
  CapitalPositionCorrectionPayload,
  CapitalPositionCreatePayload,
  CapitalPositionVersion,
  CapitalReconciliation,
  CapitalReconciliationResolution,
  CatalogAccount,
  CatalogCalendarDay,
  CatalogDataPoint,
  CatalogDepositTerms,
  CatalogDepositPublication,
  CatalogKeyRateSeries,
  CatalogMetalTerms,
  CatalogOfzTerms,
  CatalogQuote,
  CatalogSnapshot,
  CatalogSource,
  CatalogTaxRuleResponse,
  ComparisonRequestPayload,
  ComparisonResponse,
  EarlyExitRequestPayload,
  EarlyExitResponse,
  EquityPoint,
  ExperimentDetail,
  ExperimentSpec,
  ExperimentSummaryItem,
  ExpectancyComparisonResult,
  OutOfSampleRequest,
  OutOfSampleResult,
  RunResult,
  ResearchMarketDataCreatePayload,
  ResearchMarketDataSnapshot,
  ResearchMarketProfile,
  ResearchStrategyCatalog,
  ResearchStrategySelection,
  ResearchStrategySelectionPayload,
  SavingsComparisonRequestPayload,
  SavingsComparisonResponse,
  SavingsDeposit,
  SavingsDepositExtensionResponse,
  SavingsDepositPayload,
  SavingsNotification,
  SavingsNotificationPreference,
  SensitivityRequest,
  SensitivityResult,
  WalkForwardRequest,
  WalkForwardResult,
} from './types'
import {
  clearAuthSession,
  getAuthToken,
  setAuthSession,
  startAuthenticating,
  type AuthUser,
} from './auth'

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8001'

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown } | null
    if (body && body.detail !== undefined) {
      return typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    }
  } catch {
    // response body wasn't JSON (or was empty); fall through to the generic message
  }
  return response.statusText || 'no error detail provided'
}

async function requestJson<T>(
  method: 'GET' | 'POST' | 'PUT',
  path: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getAuthToken()
  if (token !== null) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  const response =
    method === 'GET' && token === null
      ? await fetch(`${API_BASE}${path}`)
      : await fetch(`${API_BASE}${path}`, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
        })
  if (!response.ok) {
    if (response.status === 401 && token !== null) {
      clearAuthSession(true)
    }
    throw new Error(
      `VectorX API request failed: ${response.status} ${path}: ${await parseErrorDetail(response)}`,
    )
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

async function getJson<T>(path: string): Promise<T> {
  return requestJson<T>('GET', path)
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>('POST', path, body)
}

async function putJson<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>('PUT', path, body)
}

interface LoginResponse {
  token: string
  token_type: 'bearer'
  user: AuthUser
}

export async function login(email: string, password: string): Promise<AuthUser> {
  startAuthenticating()
  try {
    const session = await requestJson<LoginResponse>('POST', '/auth/login', {
      email,
      password,
    })
    setAuthSession(session.token, session.user)
    return session.user
  } catch (error) {
    clearAuthSession()
    throw error
  }
}

export async function logout(): Promise<void> {
  await requestJson<void>('POST', '/auth/logout', {})
  clearAuthSession()
}

export function listExperiments(): Promise<ExperimentSummaryItem[]> {
  return getJson<ExperimentSummaryItem[]>('/experiments')
}

export function getExperiment(id: number): Promise<ExperimentDetail> {
  return getJson<ExperimentDetail>(`/experiments/${id}`)
}

export function createExperiment(payload: ExperimentSpec): Promise<ExperimentDetail> {
  return postJson<ExperimentDetail>('/experiments', payload)
}

export function getResults(id: number): Promise<RunResult[]> {
  return getJson<RunResult[]>(`/experiments/${id}/results`)
}

export function getRun(id: number, runId: number): Promise<RunResult> {
  return getJson<RunResult>(`/experiments/${id}/runs/${runId}`)
}

export function listBatches(): Promise<BatchSummary[]> {
  return getJson<BatchSummary[]>('/batches')
}

export function createBatch(payload: BatchCreateRequest): Promise<BatchDetail> {
  return postJson<BatchDetail>('/batches', payload)
}

export function getBatch(id: number): Promise<BatchDetail> {
  return getJson<BatchDetail>(`/batches/${id}`)
}

export function getAnalysis(id: number): Promise<AnalysisResult> {
  return getJson<AnalysisResult>(`/experiments/${id}/analysis`)
}

export function getEquity(id: number, runId = 0): Promise<EquityPoint[]> {
  return getJson<EquityPoint[]>(`/experiments/${id}/equity?run_id=${runId}`)
}

export function compareExpectancy(payload: {
  monteCarloExperimentId: number
  historicalExperimentId: number
  referenceRiskFraction: number
}): Promise<ExpectancyComparisonResult> {
  return postJson<ExpectancyComparisonResult>('/comparisons/expectancy', {
    monte_carlo_experiment_id: payload.monteCarloExperimentId,
    historical_experiment_id: payload.historicalExperimentId,
    reference_risk_fraction: payload.referenceRiskFraction,
  })
}

export function runOutOfSample(payload: OutOfSampleRequest): Promise<OutOfSampleResult> {
  return postJson<OutOfSampleResult>('/out-of-sample', payload)
}

export function runSensitivity(payload: SensitivityRequest): Promise<SensitivityResult> {
  return postJson<SensitivityResult>('/robustness/sensitivity', payload)
}

export function runWalkForward(payload: WalkForwardRequest): Promise<WalkForwardResult> {
  return postJson<WalkForwardResult>('/robustness/walk-forward', payload)
}

export function getBlockBootstrap(
  id: number,
  payload: BlockBootstrapRequest,
): Promise<BlockBootstrapResult> {
  const query = new URLSearchParams({
    block_size: String(payload.blockSize),
    seed: String(payload.seed),
    confidence: String(payload.confidence),
    n_resamples: String(payload.nResamples),
    cost_basis: payload.costBasis ?? 'gross_r',
  })
  return getJson<BlockBootstrapResult>(
    `/experiments/${id}/robustness/block-bootstrap?${query}`,
  )
}

export function exportUrl(id: number, format: 'json' | 'markdown'): string {
  return `${API_BASE}/experiments/${id}/export?format=${format}`
}

// --- Research product contour (stage 6, S4) -----------------------------------

export function listResearchMarkets(): Promise<ResearchMarketProfile[]> {
  return getJson<ResearchMarketProfile[]>('/research/markets')
}

export function listResearchStrategies(): Promise<ResearchStrategyCatalog> {
  return getJson<ResearchStrategyCatalog>('/research/strategies')
}

export function listResearchMarketData(): Promise<ResearchMarketDataSnapshot[]> {
  return getJson<ResearchMarketDataSnapshot[]>('/research/market-data')
}

export function createResearchMarketData(
  payload: ResearchMarketDataCreatePayload,
): Promise<ResearchMarketDataSnapshot> {
  return postJson<ResearchMarketDataSnapshot>('/research/market-data', payload)
}

export function selectResearchStrategyVersion(
  payload: ResearchStrategySelectionPayload,
): Promise<ResearchStrategySelection> {
  return postJson<ResearchStrategySelection>('/research/strategy-selections', payload)
}

export function getLatestResearchStrategySelection(): Promise<ResearchStrategySelection | null> {
  return getJson<ResearchStrategySelection | null>('/research/strategy-selections/latest')
}

export function getAutomationReadiness(): Promise<AutomationReadiness> {
  return getJson<AutomationReadiness>('/automation/readiness')
}

export function listAutomationConfigs(): Promise<AutomationConfig[]> {
  return getJson<AutomationConfig[]>('/automation/configs')
}

export function createAutomationConfig(
  payload: AutomationConfigCreatePayload,
): Promise<AutomationConfig> {
  return postJson<AutomationConfig>('/automation/configs', payload)
}

export function activateAutomationConfig(configId: number): Promise<AutomationConfig> {
  return postJson<AutomationConfig>(`/automation/configs/${configId}/activate`, {
    confirm: true,
  })
}

export function pauseAutomationConfig(configId: number): Promise<AutomationConfig> {
  return postJson<AutomationConfig>(`/automation/configs/${configId}/pause`, {})
}

export function resumeAutomationConfig(configId: number): Promise<AutomationConfig> {
  return postJson<AutomationConfig>(`/automation/configs/${configId}/resume`, {
    confirm: true,
  })
}

export function stopAutomationConfig(configId: number): Promise<AutomationConfig> {
  return postJson<AutomationConfig>(`/automation/configs/${configId}/stop`, {})
}

export function setAutomationGlobalStop(): Promise<{
  active: boolean
  changed: boolean
  new_commands_blocked: boolean
  note: string
}> {
  return postJson('/automation/global-stop', { confirm: true })
}

export function listAutomationOrders(configId: number): Promise<AutomationOrder[]> {
  return getJson<AutomationOrder[]>(`/automation/configs/${configId}/orders`)
}

export function submitAutomationCommand(
  configId: number,
  idempotencyKey: string,
): Promise<AutomationCommandResult> {
  return postJson<AutomationCommandResult>(
    `/automation/configs/${configId}/commands`,
    { idempotency_key: idempotencyKey },
  )
}

export function reconcileAutomationOrder(orderId: number): Promise<AutomationOrder> {
  return postJson<AutomationOrder>(`/automation/orders/${orderId}/reconcile`, {})
}

export function cancelAutomationOrder(orderId: number): Promise<AutomationOrder> {
  return postJson<AutomationOrder>(`/automation/orders/${orderId}/cancel`, {
    confirm: true,
  })
}

export function listAutomationJournal(configId: number): Promise<AutomationEvent[]> {
  return getJson<AutomationEvent[]>(`/automation/configs/${configId}/journal`)
}

// --- Catalog contour (stage 2) ----------------------------------------------

export function listCatalogSources(): Promise<CatalogSource[]> {
  return getJson<CatalogSource[]>('/catalog/sources')
}

export function importCatalogSnapshot(payload: {
  source_code: string
  content: string
  description?: string
}): Promise<CatalogSnapshot> {
  return postJson<CatalogSnapshot>('/catalog/snapshots', payload)
}

export function listCatalogSnapshots(): Promise<CatalogSnapshot[]> {
  return getJson<CatalogSnapshot[]>('/catalog/snapshots')
}

export function getCatalogSnapshot(id: number): Promise<CatalogSnapshot> {
  return getJson<CatalogSnapshot>(`/catalog/snapshots/${id}`)
}

export function listCatalogDepositTerms(
  onDate?: string,
): Promise<CatalogDataPoint<CatalogDepositTerms>[]> {
  const query = onDate ? `?on_date=${onDate}` : ''
  return getJson<CatalogDataPoint<CatalogDepositTerms>[]>(`/catalog/deposit-terms${query}`)
}

export function listPilotCatalogDepositTerms(
  onDate?: string,
): Promise<CatalogDataPoint<CatalogDepositTerms>[]> {
  const query = onDate ? `?on_date=${onDate}` : ''
  return getJson<CatalogDataPoint<CatalogDepositTerms>[]>(`/catalog/pilot/deposit-terms${query}`)
}

export function listCatalogDepositPublications(): Promise<CatalogDepositPublication[]> {
  return getJson<CatalogDepositPublication[]>('/catalog/deposit-publications')
}

export function listCatalogMetalTerms(
  onDate?: string,
): Promise<CatalogDataPoint<CatalogMetalTerms>[]> {
  const query = onDate ? `?on_date=${onDate}` : ''
  return getJson<CatalogDataPoint<CatalogMetalTerms>[]>(`/catalog/metal-terms${query}`)
}

export function listCatalogOfzTerms(
  onDate?: string,
): Promise<CatalogDataPoint<CatalogOfzTerms>[]> {
  const query = onDate ? `?on_date=${onDate}` : ''
  return getJson<CatalogDataPoint<CatalogOfzTerms>[]>(`/catalog/ofz-terms${query}`)
}

export function listCatalogQuotes(
  priceKind?: 'actual' | 'scenario' | 'reference',
): Promise<CatalogDataPoint<CatalogQuote>[]> {
  const query = priceKind ? `?price_kind=${priceKind}` : ''
  return getJson<CatalogDataPoint<CatalogQuote>[]>(`/catalog/quotes${query}`)
}

export function listCatalogAccounts(): Promise<CatalogAccount[]> {
  return getJson<CatalogAccount[]>('/catalog/accounts')
}

export function getCatalogKeyRate(): Promise<CatalogKeyRateSeries> {
  return getJson<CatalogKeyRateSeries>('/catalog/key-rate')
}

export function getCatalogTaxRule(
  kind: string,
  jurisdiction: string,
  onDate: string,
): Promise<CatalogTaxRuleResponse> {
  const query = new URLSearchParams({ kind, jurisdiction, on_date: onDate })
  return getJson<CatalogTaxRuleResponse>(`/catalog/tax-rules?${query}`)
}

export function getCatalogCalendar(calendarId: string): Promise<CatalogCalendarDay[]> {
  return getJson<CatalogCalendarDay[]>(`/catalog/calendar/${calendarId}`)
}

export function compareInstruments(
  payload: ComparisonRequestPayload,
): Promise<ComparisonResponse> {
  return postJson<ComparisonResponse>('/compare', payload)
}

export function compareSavingsPilot(
  payload: SavingsComparisonRequestPayload,
): Promise<SavingsComparisonResponse> {
  return postJson<SavingsComparisonResponse>('/savings-pilot/compare', payload)
}

export function listSavingsDeposits(
  includeClosed = false,
): Promise<SavingsDeposit[]> {
  const query = includeClosed ? '?include_closed=true' : ''
  return getJson<SavingsDeposit[]>(`/savings-pilot/deposits${query}`)
}

export function createSavingsDeposit(
  payload: SavingsDepositPayload,
): Promise<SavingsDeposit> {
  return postJson<SavingsDeposit>('/savings-pilot/deposits', {
    ...payload,
    request_key: payload.request_key ?? newRequestKey(),
  })
}

export function correctSavingsDeposit(
  id: number,
  payload: SavingsDepositPayload,
): Promise<SavingsDeposit> {
  return postJson<SavingsDeposit>(`/savings-pilot/deposits/${id}/corrections`, payload)
}

export function closeSavingsDeposit(
  id: number,
  payload: { confirm: boolean; closed_on?: string | null; reason?: string },
): Promise<SavingsDeposit> {
  return postJson<SavingsDeposit>(`/savings-pilot/deposits/${id}/close`, payload)
}

export function extendSavingsDeposit(
  id: number,
  payload: SavingsDepositPayload,
): Promise<SavingsDepositExtensionResponse> {
  return postJson<SavingsDepositExtensionResponse>(
    `/savings-pilot/deposits/${id}/extension`,
    { ...payload, request_key: payload.request_key ?? newRequestKey(), confirm: true },
  )
}

export function getSavingsNotificationPreference(): Promise<SavingsNotificationPreference> {
  return getJson<SavingsNotificationPreference>(
    '/savings-pilot/notifications/preferences',
  )
}

export function setSavingsNotificationPreference(
  enabled: boolean,
): Promise<SavingsNotificationPreference> {
  return putJson<SavingsNotificationPreference>(
    '/savings-pilot/notifications/preferences',
    { enabled },
  )
}

export function listSavingsNotifications(
  includeHistory = false,
): Promise<SavingsNotification[]> {
  const query = includeHistory ? '?include_history=true' : ''
  return getJson<SavingsNotification[]>(`/savings-pilot/notifications${query}`)
}

export function markSavingsNotificationRead(id: number): Promise<SavingsNotification> {
  return postJson<SavingsNotification>(`/savings-pilot/notifications/${id}/read`, {})
}

function newRequestKey(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `savings-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

export function earlyExitScenario(payload: EarlyExitRequestPayload): Promise<EarlyExitResponse> {
  return postJson<EarlyExitResponse>('/compare/early-exit', payload)
}

// ---- Capital accounts (stage 4, S2.1) ------------------------------------

export function listCapitalAccounts(includeArchived = false): Promise<CapitalAccount[]> {
  const query = includeArchived ? '?include_archived=true' : ''
  return getJson<CapitalAccount[]>(`/accounts${query}`)
}

export function createCapitalAccount(
  payload: CapitalAccountCreatePayload,
): Promise<CapitalAccount> {
  return postJson<CapitalAccount>('/accounts', payload)
}

export function archiveCapitalAccount(id: number, confirm: boolean): Promise<CapitalAccount> {
  return postJson<CapitalAccount>(`/accounts/${id}/archive`, { confirm })
}

export function listCapitalPositions(accountId: number): Promise<CapitalPosition[]> {
  return getJson<CapitalPosition[]>(`/accounts/${accountId}/positions`)
}

export function addCapitalPosition(
  accountId: number,
  payload: CapitalPositionCreatePayload,
): Promise<CapitalPosition> {
  return postJson<CapitalPosition>(`/accounts/${accountId}/positions`, payload)
}

export function correctCapitalPosition(
  positionId: number,
  payload: CapitalPositionCorrectionPayload,
): Promise<CapitalPositionVersion> {
  return postJson<CapitalPositionVersion>(`/positions/${positionId}/corrections`, payload)
}

export function getCapitalPositionHistory(
  positionId: number,
): Promise<CapitalPositionVersion[]> {
  return getJson<CapitalPositionVersion[]>(`/positions/${positionId}/history`)
}

// ---- Import sessions (stage 4, step 2, S2.2) -------------------------------

export function createCapitalImport(
  payload: CapitalImportCreatePayload,
): Promise<CapitalImportPreview> {
  return postJson<CapitalImportPreview>('/accounts/imports', payload)
}

export function confirmCapitalImport(
  importId: number,
  mode: 'all' | 'valid_only',
): Promise<CapitalImportPreview> {
  return postJson<CapitalImportPreview>(`/accounts/imports/${importId}/confirm`, { mode })
}

// ---- Valuation (stage 4, step 3) --------------------------------------------

export function addCapitalFxRate(payload: {
  base_currency: string
  quote_currency: string
  rate: string
  as_of: string
}): Promise<CapitalFxRate> {
  return postJson<CapitalFxRate>('/accounts/fx-rates', payload)
}

export function listCapitalFxRates(): Promise<CapitalFxRate[]> {
  return getJson<CapitalFxRate[]>('/accounts/fx-rates')
}

export function getCapitalAccountValuation(
  accountId: number,
  targetCurrency = 'RUB',
  onDate?: string,
): Promise<CapitalAccountValuation> {
  const query = new URLSearchParams({ target_currency: targetCurrency })
  if (onDate) query.set('on_date', onDate)
  return getJson<CapitalAccountValuation>(`/accounts/${accountId}/valuation?${query}`)
}

// ---- Capital dashboard (stage 4, step 5) ------------------------------------

export function getCapitalDashboard(targetCurrency = 'RUB'): Promise<CapitalDashboard> {
  const query = new URLSearchParams({ target_currency: targetCurrency })
  return getJson<CapitalDashboard>(`/accounts/dashboard?${query}`)
}

// ---- Read-only connections (stage 4, step 6) ---------------------------------

export function listCapitalConnections(): Promise<CapitalConnection[]> {
  return getJson<CapitalConnection[]>('/accounts/connections')
}

export function connectCapitalAccount(
  payload: CapitalConnectionCreatePayload,
): Promise<CapitalConnection> {
  return postJson<CapitalConnection>('/accounts/connections', payload)
}

export function syncCapitalConnection(
  connectionId: number,
): Promise<CapitalConnectionSyncSummary> {
  return postJson<CapitalConnectionSyncSummary>(
    `/accounts/connections/${connectionId}/sync`,
    {},
  )
}

export function revokeCapitalConnection(
  connectionId: number,
  confirm: boolean,
): Promise<CapitalConnection> {
  return postJson<CapitalConnection>(`/accounts/connections/${connectionId}/revoke`, {
    confirm,
  })
}

// ---- Reconciliation (stage 4, step 7) -----------------------------------------

export function checkCapitalPosition(
  accountId: number,
  payload: { position_id: number; expected_quantity: string; note?: string },
): Promise<CapitalReconciliation> {
  return postJson<CapitalReconciliation>(`/accounts/${accountId}/reconciliations`, payload)
}

export function listCapitalReconciliations(
  accountId: number,
): Promise<CapitalReconciliation[]> {
  return getJson<CapitalReconciliation[]>(`/accounts/${accountId}/reconciliations`)
}

export function resolveCapitalReconciliation(
  reconciliationId: number,
  resolution: CapitalReconciliationResolution,
  confirm: boolean,
): Promise<CapitalReconciliation> {
  return postJson<CapitalReconciliation>(
    `/accounts/reconciliations/${reconciliationId}/resolve`,
    { resolution, confirm },
  )
}

// ---- Target balance (stage 5, S3.1) -----------------------------------------
// The user defines and confirms every rule; the backend validates and
// activates — the frontend only displays (REG-03).

export function listBalanceConfigs(includeArchived = false): Promise<BalanceConfig[]> {
  const query = includeArchived ? '?include_archived=true' : ''
  return getJson<BalanceConfig[]>(`/balance/configs${query}`)
}

export function createBalanceConfig(payload: {
  name: string
  note?: string
}): Promise<BalanceConfig> {
  return postJson<BalanceConfig>('/balance/configs', payload)
}

export function getBalanceConfigDetail(id: number): Promise<BalanceConfigDetail> {
  return getJson<BalanceConfigDetail>(`/balance/configs/${id}`)
}

export function archiveBalanceConfig(id: number, confirm: boolean): Promise<BalanceConfig> {
  return postJson<BalanceConfig>(`/balance/configs/${id}/archive`, { confirm })
}

export function createBalanceVersion(
  configId: number,
  payload: BalanceVersionCreatePayload,
): Promise<BalanceVersion> {
  return postJson<BalanceVersion>(`/balance/configs/${configId}/versions`, payload)
}

export function setBalanceScope(configId: number, accountIds: number[]): Promise<{ account_ids: number[] }> {
  return postJson<{ account_ids: number[] }>(`/balance/configs/${configId}/scope`, {
    account_ids: accountIds,
  })
}

export function setBalanceClassification(
  configId: number,
  mappings: { position_id: number; class_name: string | null }[],
): Promise<{ classifications: BalanceClassification[] }> {
  return postJson<{ classifications: BalanceClassification[] }>(
    `/balance/configs/${configId}/classifications`,
    { mappings },
  )
}

export function validateBalanceVersion(
  configId: number,
  versionId: number,
): Promise<{ issues: BalanceValidationIssue[] }> {
  return getJson<{ issues: BalanceValidationIssue[] }>(
    `/balance/configs/${configId}/versions/${versionId}/validate`,
  )
}

export function activateBalanceVersion(
  configId: number,
  versionId: number,
  confirm: boolean,
): Promise<BalanceVersion> {
  return postJson<BalanceVersion>(
    `/balance/configs/${configId}/versions/${versionId}/activate`,
    { confirm },
  )
}

export function getBalanceCurrent(configId: number): Promise<BalanceSnapshot> {
  return getJson<BalanceSnapshot>(`/balance/configs/${configId}/current`)
}

export function evaluateBalanceWhatIf(
  configId: number,
  payload: {
    operations: BalanceWhatIfOperation[]
    inputs: BalanceWhatIfInputs
    on_date?: string | null
  },
): Promise<BalanceWhatIfEvaluation> {
  return postJson<BalanceWhatIfEvaluation>(`/balance/configs/${configId}/what-if`, payload)
}

export function saveBalancePlan(
  configId: number,
  payload: {
    name: string
    operations: BalanceWhatIfOperation[]
    inputs: BalanceWhatIfInputs
    on_date?: string | null
  },
): Promise<BalancePlan> {
  return postJson<BalancePlan>(`/balance/configs/${configId}/plans`, payload)
}

export function listBalancePlans(configId: number): Promise<BalancePlan[]> {
  return getJson<BalancePlan[]>(`/balance/configs/${configId}/plans`)
}

export function listBalanceSignals(configId: number): Promise<BalanceSignal[]> {
  return getJson<BalanceSignal[]>(`/balance/configs/${configId}/signals`)
}

export function evaluateBalanceSignals(
  configId: number,
): Promise<{ created: BalanceSignal[] }> {
  return postJson<{ created: BalanceSignal[] }>(
    `/balance/configs/${configId}/signals/evaluate`,
    {},
  )
}

export function decideBalanceSignal(
  signalId: number,
  payload: { decision: BalanceDecisionKind; comment?: string },
): Promise<BalanceSignalDecision> {
  return postJson<BalanceSignalDecision>(`/balance/signals/${signalId}/decisions`, payload)
}

export function listBalanceDecisions(configId: number): Promise<BalanceSignalDecision[]> {
  return getJson<BalanceSignalDecision[]>(`/balance/configs/${configId}/decisions`)
}

export function listBalanceNotifications(): Promise<BalanceNotification[]> {
  return getJson<BalanceNotification[]>('/balance/notifications')
}

export function markBalanceNotificationRead(id: number): Promise<BalanceNotification> {
  return postJson<BalanceNotification>(`/balance/notifications/${id}/read`, {})
}

export function getBalanceNotificationPrefs(): Promise<BalanceNotificationPrefs> {
  return getJson<BalanceNotificationPrefs>('/balance/notifications/prefs')
}

export function setBalanceNotificationPrefs(enabledKinds: string[]): Promise<BalanceNotificationPrefs> {
  return putJson<BalanceNotificationPrefs>('/balance/notifications/prefs', {
    enabled_kinds: enabledKinds,
  })
}
