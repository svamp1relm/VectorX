import { expect, test, type APIRequestContext } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'

async function expectDemoCatalog(request: APIRequestContext) {
  const response = await request.get(
    `${apiBase}/catalog/pilot/deposit-terms?on_date=2026-12-16`,
  )
  expect(response.ok()).toBeTruthy()
  const points = (await response.json()) as Array<{ value?: { product_name?: string } }>
  expect(points).toHaveLength(3)
}

test('compares the demo deposit catalog and a bank offer in the UI', async ({
  page,
  request,
}) => {
  await expectDemoCatalog(request)
  await page.setViewportSize({ width: 375, height: 667 })
  await page.goto('/')

  const savingsButton = page.getByRole('button', { name: 'Savings', exact: true })
  await savingsButton.focus()
  await savingsButton.press('Enter')
  await expect(savingsButton).toBeFocused()
  await expect(page.getByTestId('savings-form')).toBeVisible()

  await page.getByLabel('Amount (RUB)').fill('100 000')
  await page.getByLabel('Opening date').fill('2026-12-16')
  await page.getByLabel('Money needed by').fill('2027-12-16')
  await page.getByRole('textbox', { name: 'Bank' }).fill('My Bank')
  await page.getByLabel('Product').fill('Renewal')
  await page.getByLabel('Annual rate, %').fill('18')
  await page.getByLabel('Term, days').fill('365')
  await page.getByLabel('Confirmed fee (RUB)').fill('0')
  await page
    .getByTestId('savings-form')
    .getByRole('button', { name: 'Compare deposits' })
    .click()

  await expect(page.getByTestId('savings-group-2027-03-16')).toContainText(
    'Funds availability date is unknown',
  )
  await expect(page.getByTestId('savings-group-2027-06-15')).toContainText(
    'Демо: Простой вклад',
  )
  const yearGroup = page.getByTestId('savings-group-2027-12-16')
  await expect(yearGroup).toContainText('Демо: Вклад с капитализацией')
  await expect(yearGroup).toContainText('Entered by you')
  await expect(yearGroup).toContainText('Tax is not calculated')

  await yearGroup
    .locator('tr')
    .filter({ hasText: 'Демо: Вклад с капитализацией' })
    .first()
    .getByRole('button', { name: 'Record opened deposit' })
    .click()
  const depositForm = page.getByTestId('savings-deposit-form')
  await expect(depositForm).toBeVisible()
  await depositForm.getByRole('button', { name: 'Save deposit' }).click()

  const deposits = page.getByTestId('savings-deposits')
  await expect(deposits).toContainText('Демо: Вклад с капитализацией')
  await expect(deposits).toContainText('100 000,00')

  await page.getByTestId('add-existing-deposit').click()
  await depositForm.getByLabel('Bank').fill('My Bank')
  await depositForm.getByLabel('Product').fill('Existing deposit')
  await depositForm.getByLabel('Placed amount (RUB)').fill('50 000')
  await depositForm.getByLabel('Maturity date').fill('2027-03-01')
  await depositForm.getByRole('button', { name: 'Save deposit' }).click()
  await expect(deposits).toContainText('My Bank — Existing deposit')
  await expect(deposits).toContainText('50 000,00')

  await page
    .getByTestId('savings-deposits')
    .getByRole('button', { name: 'Edit' })
    .first()
    .click()
  await depositForm.getByLabel('Placed amount (RUB)').fill('51 000')
  await depositForm.getByRole('button', { name: 'Save correction' }).click()
  await expect(deposits).toContainText('51 000,00')

  await page
    .getByTestId('savings-deposits')
    .getByRole('button', { name: 'Close' })
    .first()
    .click()
  await depositForm.getByRole('button', { name: 'Mark closed' }).click()
  await expect(deposits.getByTestId('deposit-2')).not.toBeVisible()

  const pageFitsNarrowScreen = await page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth + 1,
  )
  expect(pageFitsNarrowScreen).toBe(true)
})
