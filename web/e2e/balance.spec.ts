import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'
const PRICE_AS_OF = '2026-12-01'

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

async function addPosition(
  request: APIRequestContext,
  accountId: number,
  data: Record<string, string>,
): Promise<number> {
  const response = await request.post(`${apiBase}/accounts/${accountId}/positions`, { data })
  expect(response.status()).toBe(201)
  return ((await response.json()) as { id: number }).id
}

// A breaching portfolio: 700 RUB cash (protective) + 2 g XAU at 150 (growth)
// against a 0.5/0.5 target with a 3 p.p. tolerance — both classes breach.
async function createBreachingConfig(
  request: APIRequestContext,
  name: string,
): Promise<number> {
  const accountId = await createAccount(request, `${name}_account`)
  const cashId = await addPosition(request, accountId, {
    asset_kind: 'currency',
    asset_ref: 'RUB',
    unit: 'currency',
    quantity: '700',
    price: '1',
    price_currency: 'RUB',
    price_as_of: PRICE_AS_OF,
  })
  const metalId = await addPosition(request, accountId, {
    asset_kind: 'metal',
    asset_ref: 'XAU',
    unit: 'gram',
    quantity: '2',
    price: '150',
    price_currency: 'RUB',
    price_as_of: PRICE_AS_OF,
  })

  const configResponse = await request.post(`${apiBase}/balance/configs`, {
    data: { name, note: '' },
  })
  expect(configResponse.status()).toBe(201)
  const configId = ((await configResponse.json()) as { id: number }).id

  const scopeResponse = await request.post(`${apiBase}/balance/configs/${configId}/scope`, {
    data: { account_ids: [accountId] },
  })
  expect(scopeResponse.status()).toBe(200)

  const mappingResponse = await request.post(
    `${apiBase}/balance/configs/${configId}/classifications`,
    {
      data: {
        mappings: [
          { position_id: cashId, class_name: 'protective' },
          { position_id: metalId, class_name: 'growth' },
        ],
      },
    },
  )
  expect(mappingResponse.status()).toBe(200)

  const versionResponse = await request.post(`${apiBase}/balance/configs/${configId}/versions`, {
    data: {
      targets: [
        { class_name: 'protective', target_share: '0.5', tolerance_pp: '3' },
        { class_name: 'growth', target_share: '0.5', tolerance_pp: '3' },
      ],
    },
  })
  expect(versionResponse.status()).toBe(201)
  const versionId = ((await versionResponse.json()) as { id: number }).id

  const activateResponse = await request.post(
    `${apiBase}/balance/configs/${configId}/versions/${versionId}/activate`,
    { data: { confirm: true } },
  )
  expect(activateResponse.status()).toBe(200)
  return configId
}

async function openBalanceConfig(page: Page, name: string) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Target balance', exact: true }).click()
  const row = page.getByTestId('balance-configs-table').getByRole('row', { name })
  await row.getByRole('button', { name: 'Open', exact: true }).click()
}

test('sets a target balance, gets a signal, finds the reason and dismisses it', async ({
  page,
  request,
}) => {
  const name = `e2e_balance_${Date.now()}`
  await createBreachingConfig(request, name)
  await openBalanceConfig(page, name)

  // UX-S3-02: the current balance shows the breach with provenance, never a
  // fabricated zero; the T-007 note is visible.
  await expect(page.getByTestId('balance-current-meta')).toContainText('fresh')
  await expect(page.getByTestId('balance-current-total')).toContainText('1000')
  const currentRows = page.getByTestId('balance-current-table').getByRole('row')
  await expect(currentRows.filter({ hasText: 'protective' })).toContainText('Breached')
  await expect(currentRows.filter({ hasText: 'protective' })).toContainText('20')
  await expect(currentRows.filter({ hasText: 'growth' })).toContainText('-20')
  await expect(page.getByTestId('balance-reg-note')).toContainText('investment adviser')

  // UX-S3-03: evaluate deviations — one open signal per breaching class; the
  // signal explains the reason and never creates a trade.
  await page.getByTestId('balance-evaluate-signals').click()
  await expect(page.getByTestId('balance-signals-note')).toContainText('never creates a trade')
  const signalRows = page.getByTestId('balance-signals-table').getByRole('row')
  const protectiveSignal = signalRows.filter({ hasText: 'protective' })
  await expect(protectiveSignal).toContainText('Open')
  await expect(protectiveSignal).toContainText('0.7')
  await expect(protectiveSignal).toContainText('±3')
  await expect(signalRows.filter({ hasText: 'growth' })).toContainText('-20')

  // A repeated evaluation is a no-op: still exactly one revision per class.
  await page.getByTestId('balance-evaluate-signals').click()
  await expect(signalRows.filter({ hasText: 'protective' })).toHaveCount(1)

  // Dismissal requires a comment; the decision lands in the append-only history.
  await protectiveSignal.getByRole('button', { name: 'Dismiss', exact: true }).click()
  await page.getByTestId('balance-dismiss-comment').fill('e2e: reviewed, rebalancing later')
  await page.getByTestId('balance-dismiss-submit').click()
  await expect(signalRows.filter({ hasText: 'protective' })).toContainText(
    'Dismissed — e2e: reviewed, rebalancing later',
  )
  await expect(page.getByTestId('balance-decisions-history')).toContainText('Dismissed')

  // In-app notification about the new signal is listed locally.
  await expect(page.getByTestId('balance-notifications-list')).toContainText(
    'New deviation signal',
  )
})

test('models a what-if variant with confirmed expenses and an unknown tax', async ({
  page,
  request,
}) => {
  const name = `e2e_whatif_${Date.now()}`
  await createBreachingConfig(request, name)
  await openBalanceConfig(page, name)

  // UX-S3-02: sell 200 protective / buy 200 growth with confirmed fee and
  // spread; the taxable base is not confirmed, so the tax stays unknown and
  // no numeric net result is shown.
  const form = page.getByTestId('balance-whatif-form')
  await page.getByTestId('balance-add-operation').click()
  await page.getByTestId('balance-add-operation').click()
  await form.getByLabel('Operation').nth(0).selectOption('sell')
  await form.getByLabel('Class name').nth(0).selectOption('protective')
  await form.getByLabel('Amount').nth(0).fill('200')
  await form.getByLabel('Operation').nth(1).selectOption('buy')
  await form.getByLabel('Class name').nth(1).selectOption('growth')
  await form.getByLabel('Amount').nth(1).fill('200')
  await form.getByLabel('Available cash (confirmed)').fill('0')
  await form.getByLabel('Commission (confirmed)').fill('10')
  await form.getByLabel('Spread (confirmed)').fill('5')
  await form.getByRole('button', { name: 'Model the variant' }).click()

  await expect(page.getByTestId('balance-whatif-status')).toContainText('applicable')
  const afterRows = page.getByTestId('balance-whatif-table').getByRole('row')
  await expect(afterRows.filter({ hasText: 'protective' })).toContainText('Within band')
  const expenses = page.getByTestId('balance-whatif-expenses')
  await expect(expenses).toContainText('10')
  await expect(expenses).toContainText('unknown')

  // Saving the plan is a scenario record, never an order; it stays in history.
  await page.getByTestId('balance-plan-form').getByLabel('Plan name').fill('e2e plan')
  await page.getByTestId('balance-plan-form').getByRole('button').click()
  await expect(page.getByTestId('balance-plans-table')).toContainText('e2e plan')
})
