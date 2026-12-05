// TypeScript mirrors of api/serialization.py's JSON shapes. The frontend
// never recomputes anything — these are read-only view models.

export interface HistogramBins {
  edges: number[]
  counts: number[]
}

export interface ExperimentSummary {
  runs: number
  mean_total_return: number
  median_total_return: number
  stdev_total_return: number
  mean_cagr: number | null
  median_cagr: number | null
  stdev_cagr: number | null
  mean_monthly_return_equivalent: number | null
  median_monthly_return_equivalent: number | null
  stdev_monthly_return_equivalent: number | null
  p_negative: number
  p_ruined: number
  total_return_histogram: HistogramBins
  r_multiple_histogram: HistogramBins
  expectancy: ExpectancyComparison | null
}

export interface ExperimentModelSpec {
  p_win: number
  win_r: number
  loss_r: number
  n_trades: number
  risk_unit_fraction: number
}

export interface RiskDefinition {
  unit: 'R'
  normalization_version: 'r-v1'
  method: 'model_r' | 'entry_price_stop_loss_fraction'
  risk_unit_fraction: number
  cost_basis: 'gross_r'
}

export interface ExpectancyEstimate {
  value: number
  canonical_value: number | null
  source: 'theoretical_model' | 'monte_carlo_sample' | 'historical_backtest'
  unit: 'R'
  sample_size: number | null
  planned_sample_size: number | null
  risk_definition: RiskDefinition
}

export interface ExpectancyComparison {
  theoretical: ExpectancyEstimate | null
  sample: ExpectancyEstimate | null
  historical: ExpectancyEstimate | null
}

export interface RiskCompatibility {
  compatible: boolean
  same_risk_definition: boolean
  reference_risk_fraction: number
  mismatches: string[]
}

export interface ComparisonDeltas {
  delta_theoretical_sample: number | null
  delta_theoretical_historical: number | null
  delta_sample_historical: number | null
}

export interface ExpectancyComparisonResult {
  estimates: ExpectancyComparison
  risk_compatibility: RiskCompatibility
  deltas: ComparisonDeltas
  warnings: string[]
}

export interface ExperimentPortfolioSpec {
  initial_capital: number
  risk_per_trade: number
  commission: number
  slippage: number
}

export interface MonteCarloExperimentSpec {
  type: 'monte_carlo'
  name: string
  seed: number
  runs: number
  horizon_months: number | null
  model: ExperimentModelSpec
  portfolio: ExperimentPortfolioSpec
  storage: { store_trades: boolean }
}

export interface HistoricalDataSpec {
  source: string
  path: string
  symbol: string
  timeframe: string
}

interface StrategyRiskSpec {
  stop_loss_pct: number
}

export interface MovingAverageCrossoverStrategySpec extends StrategyRiskSpec {
  type: 'moving_average_crossover'
  fast_period: number
  slow_period: number
}

export interface BuyAndHoldStrategySpec extends StrategyRiskSpec {
  type: 'buy_and_hold'
}

export interface RandomEntryStrategySpec extends StrategyRiskSpec {
  type: 'random_entry'
  entry_probability: number
  exit_probability: number
}

export interface BreakoutStrategySpec extends StrategyRiskSpec {
  type: 'breakout'
  entry_lookback: number
  exit_lookback: number
}

export type HistoricalStrategySpec =
  | MovingAverageCrossoverStrategySpec
  | BuyAndHoldStrategySpec
  | RandomEntryStrategySpec
  | BreakoutStrategySpec

export interface HistoricalBacktestExperimentSpec {
  type: 'historical_backtest'
  name: string
  seed: number
  runs: number
  data: HistoricalDataSpec
  strategy: HistoricalStrategySpec
  portfolio: ExperimentPortfolioSpec
  storage: { store_trades: boolean }
}

// Mirrors vectorx.experiments.spec's discriminated union (Фаза 16a) — narrow
// on `spec.type` before accessing `model`/`data`/`strategy`.
export type ExperimentSpec = MonteCarloExperimentSpec | HistoricalBacktestExperimentSpec

export interface ExperimentSummaryItem {
  id: number
  name: string
  spec_type: 'monte_carlo' | 'historical_backtest'
  seed: number
  runs: number
  status: string
  created_at: string
  experiment_version: number
  code_version: string
  mean_total_return: number
  median_total_return: number
  stdev_total_return: number
  mean_cagr: number | null
  mean_monthly_return_equivalent: number | null
  p_negative: number
  p_ruined: number
}

export interface ExperimentDetail {
  id: number
  name: string
  seed: number
  runs: number
  status: string
  created_at: string
  duration: number
  experiment_version: number
  code_version: string
  spec: ExperimentSpec
  summary: ExperimentSummary
}

// `profit_factor` can be the string "Infinity"/"-Infinity"/"NaN" (see
// api/serialization.py — JSON has no Infinity literal). `expectancy_theoretical`
// is `null` for historical backtest runs (no p_win/win_r/loss_r model exists).
export interface Metrics {
  trades: number
  wins: number
  losses: number
  win_rate: number | null
  avg_win: number | null
  avg_loss: number | null
  expectancy_theoretical: number | null
  expectancy_sample: number | null
  total_return: number
  period_start: string | null
  period_end: string | null
  period_years: number | null
  cagr: number | null
  monthly_return_equivalent: number | null
  avg_trade: number | null
  variance: number | null
  stdev: number | null
  max_drawdown: number
  profit_factor: number | string | null
  ruined: boolean
  expectancy_sample_net?: number | null
  win_rate_net?: number | null
  profit_factor_net?: number | string | null
}

export interface EquityPoint {
  index: number
  equity: number
  drawdown: number
}

export interface RunResult {
  run_index: number
  derived_seed: number
  metrics: Metrics
  equity_curve?: EquityPoint[]
}

export interface ConfidenceInterval {
  point_estimate: number
  lower: number
  upper: number
  confidence: number
  n_resamples: number
}

export interface RiskAdjustedMetrics {
  sharpe: number | null
  sortino: number | null
  calmar: number | null
}

export interface AnalysisResult {
  analysis_version: number
  confidence_interval: ConfidenceInterval
  risk_adjusted: RiskAdjustedMetrics
  significance_vs_zero: { ci: ConfidenceInterval; significant: boolean }
  confidence_interval_net?: ConfidenceInterval
  risk_adjusted_net?: RiskAdjustedMetrics
  significance_vs_zero_net?: { ci: ConfidenceInterval; significant: boolean }
  calmar_by_run?: { run_index: number; calmar: number | null }[]
}

export interface BatchSummary {
  id: number
  hypothesis: string
  notes: string | null
  created_at: string
  experiment_count: number
}

export interface BatchDetail {
  id: number
  hypothesis: string
  notes: string | null
  created_at: string
  experiments: ExperimentSummaryItem[]
}

export interface BatchCreateRequest {
  hypothesis: string
  notes?: string | null
  base: ExperimentSpec
  grid: Record<string, unknown[]>
}

export interface OutOfSampleRequest {
  base: HistoricalBacktestExperimentSpec
  train_start: string
  train_end: string
  test_start: string
  test_end: string
}

export interface ExpectancyEstimateLite {
  value: number
  canonical_value: number | null
  source: string
  sample_size: number | null
}

export interface OutOfSampleExperimentView {
  name: string
  seed: number
  runs: number
  status: string
  spec: ExperimentSpec
  summary: ExperimentSummary
  data_version?: string
  source_data_version?: string
  time_range?: { start: string; end: string }
  warmup_start?: string
  executable_spec?: boolean
}

export interface OutOfSampleResult {
  train: OutOfSampleExperimentView
  test: OutOfSampleExperimentView
  comparison: {
    train: ExpectancyEstimateLite | null
    test: ExpectancyEstimateLite | null
    risk_compatibility: RiskCompatibility
    delta_train_test: number | null
    warnings: string[]
  }
}

export interface SensitivityRequest {
  hypothesis: string
  base: ExperimentSpec
  grid: Record<string, unknown[]>
}

export interface SensitivityPoint {
  params: Record<string, unknown>
  expectancy_sample: number | null
  sharpe: number | null
  expectancy_sample_net?: number | null
  sharpe_net?: number | null
}

export interface SensitivityResult {
  analysis_version: number
  points: SensitivityPoint[]
}

export interface WalkForwardRequest {
  base: HistoricalBacktestExperimentSpec
  start: string
  end: string
  train_window_days: number
  test_window_days: number
  step_days: number
  reference_risk_fraction: number
}

export interface WalkForwardWindowResult {
  window: {
    train_start: string
    train_end: string
    test_start: string
    test_end: string
  }
  result: OutOfSampleResult
}

export interface WalkForwardResult {
  analysis_version: number
  windows: WalkForwardWindowResult[]
}

export interface BlockBootstrapRequest {
  blockSize: number
  seed: number
  confidence: number
  nResamples: number
  costBasis?: 'gross_r' | 'net_r'
}

export interface BlockBootstrapResult {
  analysis_version: number
  block_size: number
  cost_basis?: 'gross_r' | 'net_r'
  confidence_interval: ConfidenceInterval
}

// --- Catalog contour (stage 2), mirrors api/routers/catalog.py -------------
// Decimals are serialized as strings (ADR-NEXT-04); `null` + a machine
// reason represents an unavailable value, never a substituted zero.

export type CatalogDataStatus = 'ok' | 'partial' | 'stale' | 'quarantined'

export interface CatalogProvenance {
  source_code: string
  as_of: string
  received_at: string
  snapshot_version: string
  normalization_version: string
}

export interface CatalogDataPoint<T> {
  value: T | null
  status: CatalogDataStatus
  reason: string | null
  provenance: CatalogProvenance | null
}

export interface CatalogSource {
  id: number
  code: string
  name: string
  admission: Record<string, unknown> | null
  created_at: string
}

export interface CatalogFieldValue {
  id: number
  entity_kind: string
  entity_ref: string
  field_code: string
  value_numeric: string | null
  value_text: string | null
  value_date: string | null
  currency: string | null
  status: CatalogDataStatus
  status_reason: string | null
}

export interface CatalogSnapshot {
  id: number
  source_id: number
  document_id: number | null
  content_hash: string
  as_of: string
  received_at: string
  status: 'ok' | 'quarantined'
  status_reason: string | null
  normalization_version: string
  created_at: string
  field_values?: CatalogFieldValue[]
}

export interface CatalogDepositTerms {
  id: number
  bank_id: number
  product_name: string
  currency: string
  annual_rate: string | null
  year_basis: number | null
  capitalization: Record<string, unknown> | null
  early_redemption_terms: Record<string, unknown> | null
  insurance_status: 'insured' | 'not_insured' | 'unknown'
  valid_from: string
  valid_to: string | null
  version: number
  snapshot_id: number
}

export interface CatalogMetalTerms {
  id: number
  provider_name: string
  metal: string
  unit: string
  asset_form: 'oms' | 'bar' | 'coin' | 'cfa'
  ask: string | null
  bid: string | null
  currency: string
  valid_from: string
  valid_to: string | null
  version: number
  snapshot_id: number
}

export interface CatalogOfzCashFlow {
  date: string
  amount: string
}

export interface CatalogOfzTerms {
  id: number
  instrument_id: number
  face_value: string | null
  currency: string
  issue_date: string
  maturity_date: string
  redemption_amount: string | null
  coupon_schedule: CatalogOfzCashFlow[]
  amortization_schedule: CatalogOfzCashFlow[]
  valid_from: string
  valid_to: string | null
  version: number
  snapshot_id: number
}

export interface CatalogQuote {
  id: number
  instrument_id: number | null
  metal: string | null
  unit: string | null
  price_kind: 'actual' | 'scenario' | 'reference'
  price: string
  currency: string
  as_of: string
  snapshot_id: number
}

export interface CatalogAccount {
  id: number
  kind: string
  name: string
  currency: string
  created_at: string
}

export interface CatalogKeyRateSeries {
  series: { date: string; rate: string }[]
}

export interface CatalogTaxRule {
  id: number
  kind: string
  jurisdiction: string
  rule_version: string
  valid_from: string
  valid_to: string | null
  payload: Record<string, unknown>
  snapshot_id: number
}

export interface CatalogTaxRuleResponse {
  rule: CatalogTaxRule | null
  reason: string | null
}

export interface CatalogTariffRule {
  id: number
  subject_kind: string
  subject_ref: string
  rule_version: string
  valid_from: string
  valid_to: string | null
  payload: Record<string, unknown>
  snapshot_id: number
}

export interface CatalogTariffRuleResponse {
  rule: CatalogTariffRule | null
  reason: string | null
}

export interface CatalogCalendarDay {
  day: string
  kind: 'workday' | 'weekend' | 'holiday'
}

export type ComparisonInstrumentKind = 'deposit' | 'ofz' | 'metal'
export type ComparisonInflationKind = 'actual' | 'forecast'
export type ComparisonMetric = 'net_return' | 'net_result' | 'ytm'
export type ComparisonStatus = 'ok' | 'unavailable' | 'error'

export interface ComparisonRequestPayload {
  amount: string
  start_date: string
  end_date: string
  kinds?: ComparisonInstrumentKind[]
  inflation_rate?: string | null
  inflation_kind?: ComparisonInflationKind | null
  metric?: ComparisonMetric
}

export interface ComparisonCostBreakdown {
  fees: string | null
  tax: string | null
  spread: string | null
  total: string | null
}

export interface ComparisonExplanation {
  conditions: Record<string, string>
  method_id: string | null
  method_version: string | null
  costs: ComparisonCostBreakdown | null
  assumptions: string[]
  risks: string[]
  provenance: CatalogProvenance | null
  provenance_complete: boolean
  tax_rule_version: string | null
  updated_at: string | null
}

export interface ComparisonRow {
  rank: number | null
  instrument_key: string
  kind: ComparisonInstrumentKind
  title: string
  status: ComparisonStatus
  reasons: string[]
  horizon_days: number
  scenario: boolean
  values: Record<string, string | null>
  guaranteed: Record<string, string | null>
  inflation_kind: ComparisonInflationKind | null
  explanation: ComparisonExplanation
}

export interface ComparisonResponse {
  request: {
    amount: string
    currency: string
    start_date: string
    end_date: string
    kinds: string[]
    inflation_rate: string | null
    inflation_kind: ComparisonInflationKind | null
  }
  metric: ComparisonMetric
  ranked: ComparisonRow[]
  insufficient: ComparisonRow[]
}

export interface EarlyExitRequestPayload {
  kind: ComparisonInstrumentKind
  tax_amount?: string | null
  fee_amount?: string | null
  principal?: string | null
  early_redemption_amount?: string | null
  quantity?: string | null
  remaining_face?: string | null
  scenario_clean_price_percent?: string | null
  scenario_accrued_per_unit?: string | null
  initial_outflow?: string | null
  buy_ask?: string | null
  scenario_bid?: string | null
}

export interface EarlyExitResponse {
  scenario: boolean
  method_id: string
  method_version: string
  status: ComparisonStatus
  reason: string | null
  field: string | null
  values: Record<string, string | null>
}
