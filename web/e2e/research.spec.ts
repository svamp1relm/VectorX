import { expect, test, type APIRequestContext } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'

async function firstHistoricalExperimentId(request: APIRequestContext): Promise<number> {
  const response = await request.get(`${apiBase}/experiments`)
  expect(response.ok()).toBeTruthy()
  const items = (await response.json()) as Array<{
    id: number
    spec_type: string
  }>
  const historical = items.find((item) => item.spec_type === 'historical_backtest')
  expect(historical).toBeDefined()
  return historical!.id
}

test('imports a snapshot, selects a strategy version and runs a historical study from the UI', async ({
  page,
}) => {
  await page.goto('/')

  await expect(page.getByTestId('research-workspace')).toContainText(
    'not a forecast or promise of future returns',
  )
  await page.getByTestId('research-market').selectOption('crypto')
  await page.getByTestId('research-symbol').fill('E2EUSDT')
  await page.getByTestId('research-timeframe').fill('1h')
  await page.getByTestId('research-as-of').fill('2024-01-01T05:00')
  await page.getByTestId('research-market-content').fill(
    'timestamp,open,high,low,close,volume\n' +
      '2024-01-01T00:00:00Z,100,100,100,100,1000\n' +
      '2024-01-01T01:00:00Z,100,100,100,100,1000\n' +
      '2024-01-01T02:00:00Z,100,100,100,100,1000\n' +
      '2024-01-01T03:00:00Z,100,100,100,100,1000\n' +
      '2024-01-01T04:00:00Z,100,100,100,100,1000\n',
  )
  await page.getByTestId('market-data-form').getByRole('button', { name: 'Import snapshot' }).click()
  await expect(page.getByTestId('research-snapshot-table')).toContainText('E2EUSDT')
  await expect(page.getByTestId('research-snapshot-table')).toContainText('5')

  await page.getByTestId('strategy-selection-confirm').check()
  await page.getByTestId('strategy-selection-submit').click()
  await expect(page.getByTestId('strategy-selection-note')).toContainText(
    'automation is not authorized',
  )

  await page.getByTestId('experiment-name').fill('e2e snapshot study')
  await page.getByTestId('research-run').click()
  await expect(page.getByRole('heading', { name: 'What was tested' })).toBeVisible({
    timeout: 30_000,
  })
  await expect(page.getByTestId('total-trades-value')).toHaveText('0')
  await expect(page.getByTestId('no-trades-note')).toContainText(
    'trade-derived metrics are unavailable',
  )
})

test('opens an experiment from the real PostgreSQL-backed list with the keyboard', async ({ page, request }) => {
  const id = await firstHistoricalExperimentId(request)
  await page.goto('/')
  const openResult = page.getByTestId(`experiment-row-${id}`)
  await openResult.focus()
  await openResult.press('Enter')

  await expect(page.getByRole('heading', { name: 'What was tested' })).toBeVisible()
  await expect(page.getByTestId('total-trades-value')).toBeVisible()
})

test('shows and explains a valid historical run with zero trades', async ({ page, request }) => {
  const response = await request.post(`${apiBase}/experiments`, {
    data: {
      type: 'historical_backtest',
      name: `e2e_flat_${Date.now()}`,
      data: {
        source: 'csv',
        path: 'configs/experiments/data/e2e_flat.csv',
        symbol: 'BTCUSDT',
        timeframe: '1h',
      },
      strategy: {
        type: 'moving_average_crossover',
        fast_period: 2,
        slow_period: 4,
        stop_loss_pct: 0.01,
      },
      portfolio: { initial_capital: 10000, risk_per_trade: 0.01 },
      storage: { store_trades: true },
    },
  })
  expect(response.status()).toBe(201)
  const created = (await response.json()) as { id: number }

  await page.goto('/')
  await page.getByTestId(`experiment-row-${created.id}`).click()
  await expect(page.getByTestId('total-trades-value')).toHaveText('0')
  await expect(page.getByTestId('primary-return-value')).toHaveText('0%')
  await expect(page.getByTestId('total-return-value')).toHaveText('0%')
  await expect(page.getByTestId('monthly-return-value')).toHaveText('0%')
  await expect(
    page.getByTestId('total-return-value').locator('..').locator('.metric-card__help'),
  ).toContainText('Period (years)')
  await expect(page.getByTestId('no-trades-note')).toContainText('trade-derived metrics are unavailable')
})

test('runs parameter sensitivity from the selected experiment context', async ({ page, request }) => {
  const id = await firstHistoricalExperimentId(request)
  await page.goto('/')
  await page.getByTestId(`experiment-row-${id}`).click()
  await page.getByTestId('open-robustness').click()
  await expect(page.getByTestId('robustness-base-id')).toHaveCount(0)
  await page.getByTestId('sensitivity-grid').fill('{"strategy.fast_period":[8,10]}')
  await page.getByTestId('sensitivity-run').click()

  await expect(page.getByTestId('sensitivity-row')).toHaveCount(2, { timeout: 60_000 })
})

test('runs OOS from the selected experiment and renders a train/test delta', async ({ page, request }) => {
  const id = await firstHistoricalExperimentId(request)
  await page.goto('/')
  await page.getByTestId(`experiment-row-${id}`).click()
  await page.getByTestId('open-oos').click()
  await expect(page.getByTestId('oos-base-id')).toHaveCount(0)
  await expect(page.getByTestId('oos-train-start')).toHaveAttribute('type', 'datetime-local')
  await expect(page.getByText('Pick a date and time from the calendar or type them manually')).toBeVisible()
  await page.getByTestId('oos-train-start').fill('2024-09-27T00:00')
  await page.getByTestId('oos-train-end').fill('2025-09-26T23:00')
  await page.getByTestId('oos-test-start').fill('2025-09-27T00:00')
  await page.getByTestId('oos-test-end').fill('2026-09-27T19:00')
  await page.getByTestId('oos-run-button').click()

  await expect(page.getByTestId('oos-delta')).toBeVisible({ timeout: 60_000 })
})

test('does not present failed result loading as zero trades', async ({ page, request }) => {
  const id = await firstHistoricalExperimentId(request)
  await page.route(`**/experiments/${id}/results`, (route) => route.abort())
  await page.goto('/')
  await page.getByTestId(`experiment-row-${id}`).click()

  await expect(page.getByTestId('results-error')).toBeVisible()
  await expect(page.getByTestId('total-trades-value')).toHaveText('—')
})

test('opens the guide and supports Russian locale and dark theme', async ({ page }) => {
  await page.goto('/')
  const guide = page.getByRole('button', { name: 'Guide to VectorX', exact: true })
  await guide.focus()
  await guide.press('Enter')
  await expect(page.getByRole('heading', { name: 'Guide to VectorX', exact: true })).toBeVisible()
  await expect(page.getByText('Research, not live trading', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'RU', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Руководство по VectorX', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Тёмная', exact: true }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})
