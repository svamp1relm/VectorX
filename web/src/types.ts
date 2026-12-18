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
  source: 'csv' | 'snapshot'
  path: string | null
  symbol: string
  timeframe: string
  snapshot_id: number | null
}

interface StrategyRiskSpec {
  stop_loss_pct: number
}

export interface MovingAverageCrossoverStrategySpec extends StrategyRiskSpec {
  type: 'moving_average_crossover'
  version: number
  fast_period: number
  slow_period: number
}

export interface BuyAndHoldStrategySpec extends StrategyRiskSpec {
  type: 'buy_and_hold'
  version: number
}

export interface RandomEntryStrategySpec extends StrategyRiskSpec {
  type: 'random_entry'
  version: number
  entry_probability: number
  exit_probability: number
}

export interface BreakoutStrategySpec extends StrategyRiskSpec {
  type: 'breakout'
  version: number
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

// ---- Research product contour (stage 6, S4) ---------------------------------

export interface ResearchMarketProfile {
  market: 'equities' | 'crypto'
  calendar_ids: string[]
  source_codes: string[]
  experimental: boolean
  risks: string[]
}

export interface ResearchStrategyVersion {
  strategy_type: string
  version: number
  title: string
  logic: string
  parameters: string[]
  restrictions: string[]
  supported_markets: string[]
  costs: string
  benchmark: boolean
  risks: string[]
}

export interface ResearchStrategyCatalog {
  catalog_version: number
  strategies: ResearchStrategyVersion[]
}

export interface ResearchMarketDataSnapshot {
  id: number
  symbol: string
  timeframe: string
  market: 'equities' | 'crypto'
  source_code: string
  calendar_id: string
  content_hash: string
  as_of: string
  created_at: string
  candle_count: number
  start: string | null
  end: string | null
  note: string
}

export interface ResearchMarketDataCreatePayload {
  symbol: string
  timeframe: string
  market: 'equities' | 'crypto'
  source_code: string
  calendar_id: string
  as_of: string
  content: string
  note?: string
}

export interface ResearchStrategySelection {
  id: number
  strategy_type: string
  strategy_version: number
  selected_at: string
  automation_authorized: boolean
  note: string
}

export interface ResearchStrategySelectionPayload {
  strategy_type: string
  strategy_version: number
  confirm: boolean
}

// ---- Sandbox automation (stage 7, S5) ---------------------------------------

export interface AutomationGate {
  kind: 'product' | 'regulatory' | 'architecture' | 'security'
  status: 'approved' | 'sandbox_only' | 'pending'
  detail: string
}

export interface AutomationReadiness {
  provider: 'sandbox'
  sandbox_available: boolean
  production_available: boolean
  global_stop_active: boolean
  gates: AutomationGate[]
  risks: string[]
  note: string
}

export interface AutomationLimits {
  order_quantity: string
  max_order_notional: string
  daily_notional_limit: string
  gross_exposure_limit: string
  daily_order_limit: number
  max_data_age_minutes: number
}

export type AutomationConfigStatus = 'draft' | 'active' | 'paused' | 'stopped'
export type AutomationOrderStatus =
  | 'created'
  | 'submitted'
  | 'filled'
  | 'partially_filled'
  | 'canceled'
  | 'failed'
  | 'unknown'

export interface AutomationConfig {
  id: number
  name: string
  provider: 'sandbox'
  account_ref: string
  status: AutomationConfigStatus
  strategy_type: string
  strategy_version: number
  strategy: HistoricalStrategySpec
  snapshot_id: number
  allowed_symbols: string[]
  limits: AutomationLimits
  created_at: string
  activated_at: string | null
  stopped_at: string | null
  sandbox_only: boolean
  real_orders_enabled: boolean
}

export interface AutomationSignal {
  signal_id: string
  config_id: number
  strategy_type: string
  strategy_version: number
  symbol: string
  side: 'buy' | 'sell'
  signal_timestamp: string
  execution_timestamp: string
  execution_price: string
  source_data_version: string
  reason: string
}

export interface AutomationOrder {
  id: number
  config_id: number
  idempotency_key: string
  signal_id: string
  symbol: string
  side: 'buy' | 'sell'
  quantity: string
  price: string
  notional: string
  status: AutomationOrderStatus
  external_order_id: string | null
  filled_quantity: string
  average_price: string | null
  signal: AutomationSignal
  created_at: string
  updated_at: string
  reconciled_at: string | null
  sandbox_only: boolean
}

export interface AutomationEvent {
  id: number
  config_id: number
  order_id: number | null
  kind: string
  payload: Record<string, unknown>
  created_at: string
}

export interface AutomationCommandResult {
  config: AutomationConfig
  signal: AutomationSignal | null
  order: AutomationOrder | null
  command_created: boolean
  reason: string
}

export interface AutomationConfigCreatePayload {
  name: string
  provider: 'sandbox'
  account_ref: string
  strategy: HistoricalStrategySpec
  snapshot_id: number
  allowed_symbols: string[]
  order_quantity: string
  max_order_notional: string
  daily_notional_limit: string
  gross_exposure_limit: string
  daily_order_limit: number
  max_data_age_minutes: number
}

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
  data_version: string | null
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
  source_data_version: string
  data_start: string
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
  bank_name: string
  product_name: string
  variant_code: string | null
  currency: string
  min_amount: string | null
  max_amount: string | null
  annual_rate: string | null
  year_basis: number | null
  term_days: number | null
  accrual_method: string | null
  payout_date_rule: string | null
  capitalization: Record<string, unknown> | null
  fees: Record<string, unknown> | null
  availability_terms: Record<string, unknown> | null
  rounding: Record<string, unknown> | null
  early_redemption_terms: Record<string, unknown> | null
  insurance_status: 'insured' | 'not_insured' | 'unknown'
  valid_from: string
  valid_to: string | null
  version: number
  snapshot_id: number
}

export interface CatalogDepositPublication {
  id: number
  deposit_terms_id: number
  published_by: number | null
  published_at: string
  retired_at: string | null
  retired_by: number | null
  status: 'active' | 'retired'
  reason: string | null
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

export interface SavingsManualOfferPayload {
  bank_name: string
  product_name: string
  annual_rate: string
  year_basis: number
  term_days: number
  accrual_method: 'simple' | 'monthly_capitalization'
  payout_date_rule: 'maturity_date' | 'next_business_day'
  fee_amount: string | null
  capitalization?: Record<string, unknown> | null
  rounding?: Record<string, unknown> | null
  early_redemption_terms?: Record<string, unknown> | null
}

export interface SavingsComparisonRequestPayload {
  amount: string
  opening_date: string
  available_by: string
  manual_offer?: SavingsManualOfferPayload | null
}

export interface SavingsComparisonRow {
  offer_key: string
  deposit_terms_id: number | null
  source: 'catalog' | 'manual'
  bank_name: string
  product_name: string
  variant_code: string | null
  status: ComparisonStatus
  reasons: string[]
  comparable: boolean
  maturity_date: string | null
  funds_available_date: string | null
  values: Record<string, string | null>
  early_redemption_terms: Record<string, unknown> | null
  explanation: ComparisonExplanation
  provenance: CatalogProvenance | null
  entered_by_user: boolean
  checked_at: string | null
}

export interface SavingsComparisonGroup {
  maturity_date: string
  rank: null
  rows: SavingsComparisonRow[]
}

export interface SavingsComparisonResponse {
  request: {
    amount: string
    currency: 'RUB'
    opening_date: string
    available_by: string
    manual_offer_present: boolean
  }
  method_id: string
  method_version: string
  checked_at: string
  groups: SavingsComparisonGroup[]
  unavailable: SavingsComparisonRow[]
  notes: string[]
}

export interface SavingsDepositPayload {
  request_key?: string
  bank_name: string
  product_name?: string
  amount: string
  opening_date?: string | null
  maturity_date?: string | null
  deposit_terms_id?: number | null
  note?: string
}

export type SavingsDepositStatus = 'active' | 'closed' | 'extended'
export type SavingsDepositMaturityState =
  | 'active'
  | 'closed'
  | 'extended'
  | 'unknown'
  | 'overdue'
  | 'today'
  | 'upcoming'

export interface SavingsDeposit {
  id: number
  bank_name: string
  product_name: string
  amount: string
  currency: 'RUB'
  opening_date: string | null
  maturity_date: string | null
  status: SavingsDepositStatus
  maturity_state: SavingsDepositMaturityState
  deposit_terms_id: number | null
  account_id: number
  position_id: number
  closed_at: string | null
  closed_on: string | null
  closed_reason: string | null
  created_at: string
  updated_at: string
}

export type SavingsNotificationStatus = 'active' | 'read' | 'inactive'

export interface SavingsNotification {
  id: number
  owner_id: number | null
  deposit_id: number
  maturity_date: string
  status: SavingsNotificationStatus
  reason: string
  created_at: string
  read_at: string | null
  deactivated_at: string | null
  deposit: SavingsDeposit
}

export interface SavingsNotificationPreference {
  enabled: boolean
  updated_at: string | null
}

export interface SavingsDepositExtensionResponse {
  old: SavingsDeposit
  new: SavingsDeposit
  created: boolean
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

// ---- Capital accounts (stage 4, S2.1) ------------------------------------
// Decimals are strings (ADR-NEXT-04); an unknown price is null, never zero.

export type CapitalAccountKind =
  | 'cash'
  | 'deposit'
  | 'brokerage'
  | 'metal'
  | 'crypto'
  | 'other'

export type CapitalAssetKind =
  | 'currency'
  | 'deposit'
  | 'security'
  | 'metal'
  | 'crypto'
  | 'unsupported'

export interface CapitalAccount {
  id: number
  organization: string
  kind: CapitalAccountKind
  name: string
  currency: string
  status: 'active' | 'archived'
  note: string
  created_at: string
  archived_at: string | null
}

export interface CapitalPositionVersion {
  id: number
  position_id: number
  version: number
  supersedes_id: number | null
  quantity: string
  price: string | null
  price_currency: string | null
  price_as_of: string | null
  source_code: string
  status: 'draft' | 'confirmed'
  note: string
  created_at: string
}

export interface CapitalPosition {
  id: number
  account_id: number
  asset_kind: CapitalAssetKind
  asset_ref: string
  unit: string
  created_at: string
  current: CapitalPositionVersion
}

export interface CapitalAccountCreatePayload {
  organization?: string
  kind: CapitalAccountKind
  name: string
  currency: string
  note?: string
  allow_duplicate?: boolean
}

export interface CapitalPositionCreatePayload {
  asset_kind: CapitalAssetKind
  asset_ref: string
  unit: string
  quantity: string
  price?: string | null
  price_currency?: string | null
  price_as_of?: string | null
  status?: 'draft' | 'confirmed'
  note?: string
}

export interface CapitalPositionCorrectionPayload {
  quantity: string
  price?: string | null
  price_currency?: string | null
  price_as_of?: string | null
  note?: string
}

// ---- Import sessions (stage 4, step 2, S2.2) ------------------------------

export interface CapitalImportSession {
  id: number
  account_id: number
  filename: string
  format: string
  content_hash: string
  mapping: Record<string, string>
  status: 'preview' | 'confirmed'
  report: {
    total_rows?: number
    added?: number
    duplicates_skipped?: number
    errors_skipped?: number
  }
  created_at: string
  confirmed_at: string | null
}

export interface CapitalImportRow {
  id: number
  row_no: number
  status: 'valid' | 'error' | 'duplicate' | 'imported'
  reason: string | null
  payload: Record<string, string>
  position_id: number | null
}

export interface CapitalImportPreview {
  session: CapitalImportSession
  rows: CapitalImportRow[]
}

export interface CapitalImportCreatePayload {
  account_id: number
  filename: string
  content: string
  mapping?: Record<string, string>
}

// ---- Valuation (stage 4, step 3) -------------------------------------------

export interface CapitalFxRate {
  id: number
  base_currency: string
  quote_currency: string
  rate: string
  as_of: string
  source_code: string
  created_at: string
}

export type CapitalValuationStatus =
  | 'ok'
  | 'price_unknown'
  | 'fx_unknown'
  | 'draft_excluded'
  | 'unsupported'

export interface CapitalPositionValuation {
  position_id: number
  asset_kind: CapitalAssetKind
  asset_ref: string
  unit: string
  quantity: string
  value_original: string | null
  value_currency: string | null
  value_target: string | null
  fx_rate: string | null
  fx_as_of: string | null
  fx_source: string | null
  status: CapitalValuationStatus
  reason: string | null
}

export interface CapitalAccountValuation {
  account_id: number
  target_currency: string
  as_of: string
  total: string | null
  complete: boolean
  positions: CapitalPositionValuation[]
}

// ---- Capital dashboard (stage 4, step 5, S2.3) ------------------------------

export interface CapitalDashboardShare {
  key: string
  value: string
  share: string | null
}

export interface CapitalDashboardAccountEntry {
  account: CapitalAccount
  valuation: CapitalAccountValuation
  share: string | null
}

export interface CapitalDashboardMovement {
  currency: string
  deposits: string
  withdrawals: string
  net: string
}

export interface CapitalCompleteness {
  positions_total: number
  positions_valued: number
  price_unknown: number
  fx_unknown: number
  drafts: number
  unsupported: number
  stale_prices: number
  archived_accounts: number
  unconnected_accounts: number
}

export interface CapitalDashboard {
  target_currency: string
  as_of: string
  total: string | null
  complete: boolean
  accounts: CapitalDashboardAccountEntry[]
  shares_by_asset_kind: CapitalDashboardShare[]
  shares_by_organization: CapitalDashboardShare[]
  movements: CapitalDashboardMovement[]
  completeness: CapitalCompleteness
}

// ---- Read-only connections (stage 4, step 6, S2.4) ---------------------------

export type CapitalConnectionStatus =
  | 'active'
  | 'sync_error'
  | 'token_expired'
  | 'insufficient_scopes'
  | 'discrepancy'
  | 'revoked'

export interface CapitalConnection {
  id: number
  account_id: number
  provider: string
  status: CapitalConnectionStatus
  scopes: string[]
  last_synced_at: string | null
  last_error: string | null
  created_at: string
  revoked_at: string | null
}

export interface CapitalConnectionCreatePayload {
  account_id: number
  provider: string
  token: string
  scopes?: string[]
}

export interface CapitalConnectionSyncSummary {
  connection_id: number
  status: CapitalConnectionStatus
  positions_added: number
  versions_added: number
  positions_unchanged: number
}

// ---- Reconciliation (stage 4, step 7, S2.3) ----------------------------------

export type CapitalReconciliationStatus = 'match' | 'mismatch' | 'resolved'
export type CapitalReconciliationResolution = 'statement' | 'current'

export interface CapitalReconciliation {
  id: number
  account_id: number
  position_id: number
  expected: string
  actual: string
  status: CapitalReconciliationStatus
  resolution: CapitalReconciliationResolution | null
  note: string
  source_code: string
  created_at: string
  resolved_at: string | null
}

// ---- Target balance (stage 5, S3.1) -----------------------------------------
// Shares are fractions (`0.70` means 70%), tolerances are percentage points.
// Every rule is defined and confirmed by the user (REG-03).

export type BalanceConfigStatus = 'open' | 'archived'
export type BalanceVersionStatus = 'draft' | 'active' | 'superseded'
export type BalanceConstraintCode = 'no_new_trades' | 'expense_limit' | 'deposit_dates'

export interface BalanceConfig {
  id: number
  name: string
  note: string
  status: BalanceConfigStatus
  created_at: string
  archived_at: string | null
}

export interface BalanceClassTarget {
  class_name: string
  target_share: string
  tolerance_pp: string
}

export interface BalanceVersion {
  id: number
  config_id: number
  version: number
  supersedes_id: number | null
  status: BalanceVersionStatus
  targets: BalanceClassTarget[]
  review_horizon_days: number | null
  constraints: {
    codes: BalanceConstraintCode[]
    expense_limit: string | null
  }
  created_at: string
  activated_at: string | null
}

export interface BalanceClassification {
  id: number
  position_id: number
  class_name: string
  created_at: string
}

export interface BalanceConfigDetail {
  config: BalanceConfig
  versions: BalanceVersion[]
  account_ids: number[]
  classifications: BalanceClassification[]
}

export interface BalanceValidationIssue {
  code: string
  field: string
  detail: string
}

export interface BalanceVersionCreatePayload {
  targets: BalanceClassTarget[]
  review_horizon_days?: number | null
  constraint_codes?: BalanceConstraintCode[]
  expense_limit?: string | null
}

// ---- Current balance snapshot (stage 5, step 2, S3.2) ----------------------
// Computed only on the backend; the frontend displays shares, deviations and
// the data state as received. `share`/`deviation_pp`/`breached` are null when
// the valued total is unknown — never a substituted zero.

export type BalanceSnapshotStatus = 'ok' | 'degraded' | 'unavailable'

export interface BalanceClassDeviation {
  class_name: string
  target_share: string
  tolerance_pp: string
  value: string
  share: string | null
  deviation_pp: string | null
  breached: boolean | null
}

export interface BalanceSnapshot {
  config_id: number
  version_id: number
  as_of: string
  target_currency: string
  status: BalanceSnapshotStatus
  complete: boolean
  total: string | null
  classes: BalanceClassDeviation[]
  limitations: string[]
  stale_positions: number
}

// ---- What-if rebalancing (stage 5, step 3, S3.3) -----------------------------
// Variants are evaluated only on the backend; a variant with unconfirmed
// expense inputs has no numeric net result (null totals, machine reasons) —
// it is never shown as net/clean/optimal.

export type BalanceWhatIfOperationKind = 'buy' | 'sell' | 'early_close'

export interface BalanceWhatIfOperation {
  kind: BalanceWhatIfOperationKind
  class_name: string
  amount: string
}

export interface BalanceWhatIfInputs {
  available_cash: string
  fee?: string | null
  spread?: string | null
  taxable_income?: string | null
  early_close_penalty?: string | null
}

export interface BalanceWhatIfExpenses {
  fee: string | null
  spread: string | null
  penalty: string | null
  tax: string | null
  tax_rule_version: string | null
  total: string | null
  reasons: string[]
}

export interface BalanceWhatIfResult {
  classes: BalanceClassDeviation[]
  total_after: string | null
  cash_needed: string
  expenses: BalanceWhatIfExpenses
  blocked: string[]
  applicable: boolean
  limitations: string[]
  assumptions: string[]
}

export interface BalanceWhatIfEvaluation {
  config_id: number
  version_id: number
  as_of: string
  target_currency: string
  result: BalanceWhatIfResult
}

export interface BalancePlan {
  id: number
  config_id: number
  version_id: number
  name: string
  as_of: string
  target_currency: string
  operations: BalanceWhatIfOperation[]
  inputs: BalanceWhatIfInputs
  result: BalanceWhatIfResult
  created_at: string
}

// ---- Deviation signals (stage 5, step 4, S3.2) -------------------------------
// A signal explains a threshold breach and never creates a trade. The history
// is append-only: recalculated revisions stay visible with their mark.

export type BalanceSignalStatus = 'open' | 'recalculated'

export interface BalanceSignalDetail {
  class_name: string
  current_share: string | null
  target_share: string
  deviation_pp: string | null
  tolerance_pp: string
  class_value: string
  total: string | null
  snapshot_status: BalanceSnapshotStatus
  as_of: string
  limitations: string[]
  stale_positions: number
  actions: string[]
  risks: string[]
  no_trade: boolean
}

export interface BalanceSignal {
  id: number
  config_id: number
  version_id: number
  class_name: string
  as_of: string
  revision: number
  status: BalanceSignalStatus
  detail: BalanceSignalDetail
  created_at: string
}

// ---- Signal decisions and in-app notifications (stage 5, step 5, REG-10 v1) ---
// Decisions are append-only and apply to one signal revision — never a
// consent to future signals. Notifications are local in-app messages only;
// external channels require a separate consent.

export type BalanceDecisionKind = 'confirmed' | 'dismissed' | 'later'

export interface BalanceSignalDecision {
  id: number
  signal_id: number
  decision: BalanceDecisionKind
  comment: string
  created_at: string
}

export interface BalanceNotification {
  id: number
  kind: string
  signal_id: number
  payload: {
    config_id: number
    class_name: string
    as_of: string
    deviation_pp: string | null
    tolerance_pp: string
    no_trade: boolean
  }
  created_at: string
  read_at: string | null
}

export interface BalanceNotificationPrefs {
  enabled_kinds: string[]
  updated_at: string
}
