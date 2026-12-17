import { expect, test, type APIRequestContext } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'

const signalCsv = [
  'timestamp,open,high,low,close,volume',
  '2024-01-01T00:00:00Z,100,100,100,100,1000',
  '2024-01-01T01:00:00Z,100,100,100,100,1000',
  '2024-01-01T02:00:00Z,100,100,100,100,1000',
  '2024-01-01T03:00:00Z,100,101,100,101,1000',
  '2024-01-01T04:00:00Z,110,111,110,111,1000',
].join('\n')

async function prepareSnapshot(request: APIRequestContext, symbol: string) {
  const imported = await request.post(`${apiBase}/research/market-data`, {
    data: {
      symbol,
      timeframe: '1h',
      market: 'crypto',
      source_code: 'SRC-010',
      calendar_id: '24x7',
      as_of: new Date().toISOString(),
      content: signalCsv,
      note: 'automation e2e',
    },
  })
  expect(imported.ok()).toBeTruthy()
  return (await imported.json()) as { id: number; symbol: string }
}

async function selectStrategy(request: APIRequestContext) {
  const selected = await request.post(`${apiBase}/research/strategy-selections`, {
    data: {
      strategy_type: 'moving_average_crossover',
      strategy_version: 1,
      confirm: true,
    },
  })
  expect(selected.ok()).toBeTruthy()
}

async function createActiveConfig(
  request: APIRequestContext,
  snapshotId: number,
  symbol: string,
  name: string,
) {
  const created = await request.post(`${apiBase}/automation/configs`, {
    data: {
      name,
      provider: 'sandbox',
      account_ref: 'sandbox:local',
      strategy: {
        type: 'moving_average_crossover',
        version: 1,
        fast_period: 2,
        slow_period: 3,
        stop_loss_pct: 0.01,
      },
      snapshot_id: snapshotId,
      allowed_symbols: [symbol],
      order_quantity: '2',
      max_order_notional: '1000',
      daily_notional_limit: '1000',
      gross_exposure_limit: '1000',
      daily_order_limit: 3,
      max_data_age_minutes: 60,
    },
  })
  expect(created.ok()).toBeTruthy()
  const config = (await created.json()) as { id: number }
  const activated = await request.post(
    `${apiBase}/automation/configs/${config.id}/activate`,
    { data: { confirm: true } },
  )
  expect(activated.ok()).toBeTruthy()
  return config.id
}

test('creates, activates and stops a sandbox automation from the UI', async ({
  page,
  request,
}) => {
  const snapshot = await prepareSnapshot(request, 'AUTOMATIONUSDT')
  await selectStrategy(request)
  await page.goto('/')
  await page
    .getByTestId('view-switch')
    .getByRole('button', { name: 'Automation' })
    .click()

  await expect(page.getByTestId('automation-view')).toContainText(
    'Sandbox only — no real orders',
  )
  await expect(page.getByTestId('automation-gates-table')).toContainText(
    'Sandbox only',
  )

  await page.getByTestId('automation-config-name').fill('e2e sandbox automation')
  await page.getByTestId('automation-snapshot').selectOption(String(snapshot.id))
  await page.getByTestId('automation-order-quantity').fill('2')
  await page.getByTestId('automation-config-form').getByRole('button').click()
  await expect(page.getByTestId('automation-config-table')).toContainText(
    'e2e sandbox automation',
  )
  await expect(page.getByTestId('automation-selected-meta')).toContainText('Draft')
  await expect(page.getByTestId('automation-selected-meta')).toContainText('No')

  await page.getByTestId('automation-activation-confirm').check()
  await page.getByTestId('automation-activation-form').getByRole('button').click()
  await expect(page.getByTestId('automation-selected-meta')).toContainText('Active')

  await page.getByTestId('automation-idempotency-key').fill('e2e-stable-key')
  await page.getByTestId('automation-command-form').getByRole('button').click()
  await expect(page.getByTestId('automation-command-result')).toContainText('filled')
  await expect(page.getByTestId('automation-orders-table')).toContainText(
    'sandbox:e2e-stable-key',
  )
  await expect(page.getByTestId('automation-journal-table')).toContainText(
    'command_created',
  )

  await page.getByTestId('automation-command-form').getByRole('button').click()
  const orderRows = page.getByTestId('automation-orders-table').getByRole('row')
  await expect(orderRows.filter({ hasText: 'sandbox:e2e-stable-key' })).toHaveCount(1)

  await page
    .getByTestId('automation-config-actions')
    .getByRole('button', { name: 'Stop new commands' })
    .click()
  await expect(page.getByTestId('automation-selected-meta')).toContainText('Stopped')
  await expect(page.getByTestId('automation-journal-table')).toContainText(
    'personal_stop',
  )
})

test('global stop blocks new sandbox commands', async ({ page, request }) => {
  const snapshot = await prepareSnapshot(request, 'GLOBALSTOPUSDT')
  await selectStrategy(request)
  const configId = await createActiveConfig(
    request,
    snapshot.id,
    snapshot.symbol,
    'e2e global stop',
  )
  await page.goto('/')
  await page
    .getByTestId('view-switch')
    .getByRole('button', { name: 'Automation' })
    .click()
  await page
    .getByTestId('automation-config-table')
    .getByRole('row', { name: 'e2e global stop' })
    .getByRole('button')
    .click()

  await page.getByTestId('automation-global-stop-confirm').check()
  await page.getByTestId('automation-global-stop-form').getByRole('button').click()
  await expect(page.getByTestId('automation-view')).toContainText(
    'Global stop is active: new commands are blocked.',
  )
  await expect(page.getByTestId('automation-global-stop-status')).toContainText(
    'Global stop is active: new commands are blocked.',
  )

  await page.getByTestId('automation-idempotency-key').fill('after-global-stop')
  await page.getByTestId('automation-command-form').getByRole('button').click()
  await expect(page.getByTestId('automation-view')).toContainText('GLOBAL_STOP_ACTIVE')
  const orders = await request.get(`${apiBase}/automation/configs/${configId}/orders`)
  expect(orders.ok()).toBeTruthy()
  expect((await orders.json()).length).toBe(0)
})
