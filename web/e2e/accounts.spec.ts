import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext, name: string): Promise<number> {
  const response = await request.post(`${apiBase}/accounts`, {
    data: {
      organization: 'E2E Org',
      kind: 'brokerage',
      name,
      currency: 'RUB',
      note: '',
      allow_duplicate: false,
    },
  })
  expect(response.status()).toBe(201)
  return ((await response.json()) as { id: number }).id
}

async function openAccountsView(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'My capital', exact: true }).click()
}

async function openAccountPositions(page: Page, name: string) {
  const row = page.getByTestId('accounts-table').getByRole('row', { name })
  await row.getByRole('button', { name: 'Positions', exact: true }).click()
}

test('creates an account, adds a valued position and sees it on the capital dashboard', async ({
  page,
}) => {
  const name = `e2e_manual_${Date.now()}`
  await openAccountsView(page)

  const form = page.getByTestId('account-form')
  await form.getByLabel('Organization').fill('E2E Bank')
  await form.getByLabel('Name').fill(name)
  await form.getByLabel('Currency').fill('RUB')
  await form.getByRole('button', { name: 'Add account' }).click()

  await expect(page.getByTestId('accounts-table').getByRole('row', { name })).toBeVisible()

  const positionForm = page.getByTestId('position-form')
  await positionForm.getByLabel('Asset (code/ISIN)').fill('RUB')
  await positionForm.getByLabel('Unit').fill('RUB')
  await positionForm.getByLabel('Quantity').fill('1500')
  await positionForm.getByLabel('Valuation price (optional)').fill('1')
  await positionForm.getByLabel('Price currency').fill('RUB')
  await positionForm.getByLabel('Price date').fill('2026-12-01')
  await positionForm.getByRole('button', { name: 'Add position' }).click()

  await expect(page.getByTestId('positions-table')).toContainText('RUB (RUB)')
  await expect(page.getByTestId('capital-dashboard')).toBeVisible()
  // The e2e database persists across runs, so only the shape is asserted here.
  await expect(page.getByTestId('dashboard-completeness')).toContainText(/Valued \d+ of \d+/)
  const dashboardRow = page.getByTestId('dashboard-accounts').getByRole('row', { name })
  await expect(dashboardRow).toContainText('1500')
})

test('imports a CSV statement with preview, reports re-uploads and never duplicates', async ({
  page,
  request,
}) => {
  const name = `e2e_import_${Date.now()}`
  await createAccount(request, name)
  await openAccountsView(page)
  await openAccountPositions(page, name)

  const csv =
    'asset_kind,asset_ref,unit,quantity,price,price_currency,price_as_of\n' +
    'currency,RUB,RUB,5000,1,RUB,2026-12-01\n'
  const importForm = page.getByTestId('import-form')
  await importForm.getByLabel('File content (CSV)').fill(csv)
  await importForm.getByRole('button', { name: 'Preview import' }).click()
  await expect(page.getByTestId('import-preview-table')).toContainText('Valid')

  await page.getByTestId('import-confirm-all').click()
  await expect(page.getByTestId('import-report')).toContainText('Imported: 1')
  await expect(page.getByTestId('positions-table').getByRole('row')).toHaveCount(2)

  // Same content returns the stored session — no new rows, no duplicates.
  await importForm.getByRole('button', { name: 'Preview import' }).click()
  await expect(page.getByTestId('import-report')).toContainText('Imported: 1')
  await expect(page.getByTestId('positions-table').getByRole('row')).toHaveCount(2)

  // Changed content with the same position identity is reported as a duplicate.
  await importForm
    .getByLabel('File content (CSV)')
    .fill('asset_kind,asset_ref,unit,quantity\ncurrency,RUB,RUB,7000\n')
  await importForm.getByRole('button', { name: 'Preview import' }).click()
  await expect(page.getByTestId('import-preview-table')).toContainText('Duplicate')
})

test('connects a read-only provider, syncs idempotently and stops updating after revoke', async ({
  page,
  request,
}) => {
  const name = `e2e_conn_${Date.now()}`
  await createAccount(request, name)
  await openAccountsView(page)

  const connectionForm = page.getByTestId('connection-form')
  await connectionForm.getByLabel('Account').selectOption({ label: name })
  await connectionForm.getByLabel('Access token').fill('demo-ok')
  await connectionForm.getByRole('button', { name: 'Connect' }).click()

  const connectionRow = page.getByTestId('connections-table').getByRole('row', { name })
  await expect(connectionRow).toContainText('Active')

  await connectionRow.getByRole('button', { name: 'Sync now' }).click()
  await openAccountPositions(page, name)
  await expect(page.getByTestId('positions-table')).toContainText('DEMO (piece)')
  await expect(page.getByTestId('positions-table')).toContainText('100000')

  // A repeated sync is a no-op: no duplicated positions.
  await connectionRow.getByRole('button', { name: 'Sync now' }).click()
  await openAccountPositions(page, name)
  await expect(page.getByTestId('positions-table').getByText('DEMO (piece)')).toHaveCount(1)

  await connectionRow.getByRole('button', { name: 'Revoke', exact: true }).click()
  await connectionRow.getByRole('button', { name: 'Confirm revoke' }).click()
  await expect(connectionRow).toContainText('Revoked')
  await expect(connectionRow.getByRole('button', { name: 'Sync now' })).toHaveCount(0)

  // Synced values stay visible after the revoke.
  await openAccountPositions(page, name)
  await expect(page.getByTestId('positions-table')).toContainText('DEMO (piece)')
})
