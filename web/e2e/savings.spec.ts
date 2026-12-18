import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import path from 'node:path'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'
const repositoryRoot = path.resolve(process.cwd(), '..')
const authRequired = process.env.E2E_AUTH_REQUIRED === 'true'
const participantOne = {
  email: 'participant-one@example.com',
  password: 'participant-one-password-123',
}
const participantTwo = {
  email: 'participant-two@example.com',
  password: 'participant-two-password-123',
}

function runVectorx(arguments_: string[]): string {
  return execFileSync('uv', ['run', 'vectorx', ...arguments_], {
    cwd: repositoryRoot,
    env: process.env,
    encoding: 'utf8',
  })
}

function isoDateInDays(days: number): string {
  const value = new Date()
  value.setDate(value.getDate() + days)
  return value.toISOString().slice(0, 10)
}

async function expectDemoCatalog(
  request: APIRequestContext,
  participant = participantOne,
) {
  const headers: Record<string, string> = {}
  if (authRequired) {
    const login = await request.post(`${apiBase}/auth/login`, {
      data: participant,
    })
    expect(login.ok()).toBeTruthy()
    const session = (await login.json()) as { token: string }
    headers.Authorization = `Bearer ${session.token}`
  }
  const response = await request.get(
    `${apiBase}/catalog/pilot/deposit-terms?on_date=2026-12-16`,
    { headers },
  )
  expect(response.ok()).toBeTruthy()
  const points = (await response.json()) as Array<{ value?: { product_name?: string } }>
  expect(points).toHaveLength(3)
}

async function loginInUi(
  page: Page,
  participant: { email: string; password: string },
) {
  if (!authRequired) return
  await page.getByRole('button', { name: 'EN', exact: true }).click()
  await expect(page.getByTestId('auth-panel')).toBeVisible()
  await page.getByLabel('Email').fill(participant.email)
  await page.getByLabel('Password').fill(participant.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByTestId('auth-panel')).not.toBeVisible()
}

test('compares the demo deposit catalog and a bank offer in the UI', async ({
  page,
  request,
}) => {
  await expectDemoCatalog(request)
  await page.setViewportSize({ width: 375, height: 667 })
  await page.goto('/')
  await loginInUi(page, participantOne)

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

test('creates one maturity reminder and returns to a fresh comparison', async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 667 })
  await page.goto('/#savings')
  await loginInUi(page, participantTwo)
  await expect(page.getByTestId('savings-form')).toBeVisible()

  const reminderToggle = page.getByTestId('savings-notification-toggle')
  await reminderToggle.click()
  await expect(reminderToggle).toHaveAttribute('aria-checked', 'true')

  await page.getByTestId('add-existing-deposit').click()
  const depositForm = page.getByTestId('savings-deposit-form')
  await depositForm.getByLabel('Bank').fill('Reminder Bank')
  await depositForm.getByLabel('Product').fill('Reminder deposit')
  await depositForm.getByLabel('Placed amount (RUB)').fill('50 000')
  await depositForm.getByLabel('Maturity date').fill(isoDateInDays(3))
  await depositForm.getByRole('button', { name: 'Save deposit' }).click()
  await expect(page.getByTestId('savings-deposits')).toContainText(
    'Reminder Bank — Reminder deposit',
  )

  runVectorx(['jobs', 'run-due'])
  runVectorx(['jobs', 'run-due'])
  await page.reload()
  await loginInUi(page, participantTwo)

  const reminders = page.getByTestId('savings-notifications')
  await expect(reminders).toContainText('The deposit ends soon')
  await expect(reminders.getByRole('listitem')).toHaveCount(1)

  await reminders.getByRole('button', { name: 'Compare with current offers' }).click()
  await expect(page.getByLabel('Amount (RUB)')).toHaveValue(/^50000(?:\.0+)?$/)

  runVectorx([
    'savings-pilot',
    'seed-demo',
    '--file',
    'configs/savings-pilot/demo-deposit-catalog-v2.json',
  ])
  await page
    .getByTestId('savings-form')
    .getByRole('button', { name: 'Compare deposits' })
    .click()
  const simpleGroup = page
    .locator('[data-testid^="savings-group-"]')
    .filter({ hasText: 'Демо: Простой вклад' })
  await expect(simpleGroup).toBeVisible()
  await expect(simpleGroup).toContainText('54 710,96')

  await reminders.getByRole('button', { name: 'Mark as read' }).click()
  await expect(reminders).toContainText('No active reminders')
  runVectorx(['jobs', 'run-due'])
  await page.reload()
  await loginInUi(page, participantTwo)
  await expect(page.getByTestId('savings-notifications')).toContainText(
    'No active reminders',
  )
})
