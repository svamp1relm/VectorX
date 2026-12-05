// Thin HTTP client for the VectorX API (api/main.py). No computation here —
// only fetch + JSON parsing; the backend computes everything.

import type {
  AnalysisResult,
  BatchCreateRequest,
  BatchDetail,
  BatchSummary,
  BlockBootstrapRequest,
  BlockBootstrapResult,
  CatalogAccount,
  CatalogCalendarDay,
  CatalogDataPoint,
  CatalogDepositTerms,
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
  ExperimentSummaryItem,
  ExpectancyComparisonResult,
  OutOfSampleRequest,
  OutOfSampleResult,
  RunResult,
  SensitivityRequest,
  SensitivityResult,
  WalkForwardRequest,
  WalkForwardResult,
} from './types'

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

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`)
  if (!response.ok) {
    throw new Error(`VectorX API request failed: ${response.status} ${path}: ${await parseErrorDetail(response)}`)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(`VectorX API request failed: ${response.status} ${path}: ${await parseErrorDetail(response)}`)
  }
  return (await response.json()) as T
}

export function listExperiments(): Promise<ExperimentSummaryItem[]> {
  return getJson<ExperimentSummaryItem[]>('/experiments')
}

export function getExperiment(id: number): Promise<ExperimentDetail> {
  return getJson<ExperimentDetail>(`/experiments/${id}`)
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

export function earlyExitScenario(payload: EarlyExitRequestPayload): Promise<EarlyExitResponse> {
  return postJson<EarlyExitResponse>('/compare/early-exit', payload)
}
