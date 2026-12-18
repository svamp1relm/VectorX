import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import path from 'node:path'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'
const repositoryRoot = path.resolve(process.cwd(), '..')
const authRequired = process.env.E2E_AUTH_REQUIRED === 'true'
const runToken = Date.now().toString(36)
const participantOne = {
  email: 'participant-one@example.com',
  password: 'participant-one-password-123',
}
const participantTwo = {
  email: 'participant-two@example.com',
  password: 'participant-two-password-123',
}
const participantOneNearestProduct = `Приёмочный ближайший ${runToken}`
const participantTwoNearestProduct = `Второй участник ${runToken}`

test.skip(!authRequired, 'closed-pilot acceptance requires E2E_AUTH_REQUIRED=true')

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

function formatRuDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-')
  return `${day}.${month}.${year}`
}

async function loginInRussian(
  page: Page,
  participant: { email: string; password: string },
) {
  await expect(page.getByTestId('auth-panel')).toBeVisible()
  await page.getByLabel('Email').fill(participant.email)
  await page.getByLabel('Пароль').fill(participant.password)
  await page.getByRole('button', { name: 'Войти' }).click()
  await expect(page.getByTestId('auth-panel')).not.toBeVisible()
}

async function apiLogin(
  request: APIRequestContext,
  participant: { email: string; password: string },
) {
  const response = await request.post(`${apiBase}/auth/login`, {
    data: participant,
  })
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as { token: string }
}

test('participant one completes the closed-pilot path in Russian', async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 700 })
  await page.goto('/#savings')
  await expect(page.locator('html')).toHaveAttribute('lang', 'ru')
  await page.getByRole('button', { name: 'RU', exact: true }).click()
  await page.getByRole('button', { name: 'Тёмная' }).click()
  await loginInRussian(page, participantOne)
  await expect(page.getByTestId('savings-form')).toBeVisible()
  const reminderToggle = page.getByTestId('savings-notification-toggle')
  const reminders = page.getByTestId('savings-notifications')

  await test.step('compares a bank offer with the published catalog', async () => {
    const amount = page.getByLabel('Сумма, ₽')
    const amountBox = await amount.boundingBox()
    const openingDateBox = await page.getByLabel('Дата открытия').boundingBox()
    expect(amountBox?.width ?? 0).toBeGreaterThan(240)
    expect(openingDateBox?.width ?? 0).toBeGreaterThan(240)
    await amount.fill('100 000,50')
    await amount.click()
    await page.keyboard.press('Tab')
    const openingDate = page.getByLabel('Дата открытия')
    await expect(openingDate).toBeFocused()
    const outlineStyle = await openingDate.evaluate(
      (element) => getComputedStyle(element).outlineStyle,
    )
    expect(outlineStyle).toBe('solid')

    await openingDate.fill('2026-12-16')
    await page.getByLabel('Деньги нужны к').fill('2027-12-16')
    await page.getByRole('textbox', { name: 'Банк' }).fill('Мой банк')
    await page.getByLabel('Продукт').fill('Продление')
    await page.getByLabel('Ставка, %').fill('18')
    await page.getByLabel('Срок, дней').fill('365')
    await page.getByLabel('Подтверждённая комиссия, ₽').fill('0')

    const comparisonRequestPromise = page.waitForRequest(
      (request) =>
        request.method() === 'POST' &&
        request.url().includes('/savings-pilot/compare'),
    )
    await page
      .getByTestId('savings-form')
      .getByRole('button', { name: 'Сравнить вклады' })
      .click()
    const comparisonRequest = await comparisonRequestPromise
    const requestBody = JSON.parse(comparisonRequest.postData() ?? '{}') as {
      amount: string
    }
    expect(requestBody.amount).toBe('100000.50')

    await expect(page.getByTestId('savings-group-2027-03-16')).toContainText(
      'Дата доступности денег неизвестна',
    )
    const yearGroup = page.getByTestId('savings-group-2027-12-16')
    await expect(yearGroup).toContainText('16.12.2027')
    const mobileTableCells = yearGroup.locator('tbody tr').first().locator('td')
    await expect(mobileTableCells).toHaveCount(6)
    const mobileLabels = await mobileTableCells.evaluateAll((cells) =>
      cells.map((cell) => getComputedStyle(cell, '::before').content),
    )
    expect(mobileLabels).toContain('"Предложение"')
    expect(mobileLabels).toContain('"Сумма к окончанию, до налога"')
    expect(mobileLabels).toContain('"Действия"')
    const mobileCellWidths = await mobileTableCells.evaluateAll((cells) =>
      cells.map((cell) => cell.getBoundingClientRect().width),
    )
    expect(Math.min(...mobileCellWidths)).toBeGreaterThan(240)
    const capitalizationRow = yearGroup
      .locator('tr')
      .filter({ hasText: 'Демо: Вклад с капитализацией' })
      .first()
    await expect(capitalizationRow.locator('td').nth(1)).toContainText(
      /\d{3} \d{3},\d{2}/,
    )
    await yearGroup
      .locator('summary')
      .filter({ hasText: 'Методика, издержки и допущения' })
      .first()
      .click()
    await expect(yearGroup).toContainText(
      'Проценты теряются, основная сумма возвращается (условие подтверждено)',
    )
    await expect(yearGroup).toContainText('SRC-003')
    await expect(yearGroup).toContainText('16.12.2026')
    await expect(yearGroup).toContainText('Введено вами')
    await expect(yearGroup).toContainText('Налог не рассчитан')
  })

  await test.step('records the opened deposit and the nearest existing deposit', async () => {
    const yearGroup = page.getByTestId('savings-group-2027-12-16')
    await yearGroup
      .locator('tr')
      .filter({ hasText: 'Демо: Вклад с капитализацией' })
      .first()
      .getByRole('button', { name: 'Записать открытый вклад' })
      .click()
    const depositForm = page.getByTestId('savings-deposit-form')
    await expect(depositForm).toBeVisible()
    await depositForm.getByRole('button', { name: 'Сохранить вклад' }).click()
    const deposits = page.getByTestId('savings-deposits')
    await expect(deposits).toContainText('Демо: Вклад с капитализацией')

    await page.reload()
    const storageKeys = await page.evaluate(() =>
      Object.keys(window.localStorage).sort(),
    )
    expect(storageKeys).toEqual(['vectorx.locale', 'vectorx.theme'])
    expect(page.url()).not.toContain('100000')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    await loginInRussian(page, participantOne)
    await expect(page.getByTestId('savings-deposits')).toContainText(
      'Демо: Вклад с капитализацией',
    )

    await reminderToggle.click()
    await expect(reminderToggle).toHaveAttribute('aria-checked', 'true')
    await page.getByTestId('add-existing-deposit').click()
    await depositForm.getByLabel('Банк').fill('Приёмочный банк')
    await depositForm.getByLabel('Продукт').fill(participantOneNearestProduct)
    await depositForm.getByLabel('Размещённая сумма, ₽').fill('50 000')
    await depositForm.getByLabel('Дата окончания').fill(isoDateInDays(3))
    await depositForm.getByRole('button', { name: 'Сохранить вклад' }).click()
    await expect(deposits.locator('.savings-home__summary')).toContainText(
      participantOneNearestProduct,
    )
    await expect(deposits.locator('.savings-home__summary')).toContainText(
      formatRuDate(isoDateInDays(3)),
    )
    await expect(reminders).toContainText('Вклад скоро заканчивается')
    await expect(reminders.getByRole('listitem')).toHaveCount(1)
  })

  await test.step('returns to one fresh comparison and disables the reminder', async () => {
    runVectorx([
      'savings-pilot',
      'seed-demo',
      '--file',
      'configs/savings-pilot/demo-deposit-catalog-v2.json',
    ])
    runVectorx(['jobs', 'run-due'])
    runVectorx(['jobs', 'run-due'])
    await page.reload()
    await loginInRussian(page, participantOne)

    await expect(reminders).toContainText('Вклад скоро заканчивается')
    await expect(reminders.getByRole('listitem')).toHaveCount(1)
    await reminders
      .getByRole('button', { name: 'Сравнить с актуальными предложениями' })
      .click()
    await expect(page.getByLabel('Сумма, ₽')).toHaveValue('50 000')
    await page
      .getByTestId('savings-form')
      .getByRole('button', { name: 'Сравнить вклады' })
      .click()
    const simpleGroup = page
      .locator('[data-testid^="savings-group-"]')
      .filter({ hasText: 'Демо: Простой вклад' })
    await expect(simpleGroup).toBeVisible()
    await expect(simpleGroup).toContainText('54 710,96')

    await reminders.getByRole('button', { name: 'Отметить прочитанным' }).click()
    await expect(reminders).toContainText('Активных напоминаний нет')
    await reminderToggle.click()
    await expect(reminderToggle).toHaveAttribute('aria-checked', 'false')
    runVectorx(['jobs', 'run-due'])
    await page.reload()
    await loginInRussian(page, participantOne)
    await expect(page.getByTestId('savings-notifications')).toContainText(
      'Активных напоминаний нет',
    )
  })

  const pageFitsNarrowScreen = await page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth + 1,
  )
  expect(pageFitsNarrowScreen).toBe(true)
})

test('participant two repeats the path and cannot read participant one data', async ({
  page,
  request,
}) => {
  const participantOneSession = await apiLogin(request, participantOne)
  const participantOneDeposits = await request.get(
    `${apiBase}/savings-pilot/deposits?include_closed=true`,
    { headers: { Authorization: `Bearer ${participantOneSession.token}` } },
  )
  expect(participantOneDeposits.ok()).toBeTruthy()
  const participantOneItems = (await participantOneDeposits.json()) as Array<{
    id: number
    product_name: string
  }>
  const nearest = participantOneItems.find(
    (item) => item.product_name === participantOneNearestProduct,
  )
  expect(nearest).toBeDefined()

  const participantTwoSession = await apiLogin(request, participantTwo)
  const foreignDeposit = await request.get(
    `${apiBase}/savings-pilot/deposits/${nearest!.id}`,
    { headers: { Authorization: `Bearer ${participantTwoSession.token}` } },
  )
  expect(foreignDeposit.status()).toBe(404)

  await page.setViewportSize({ width: 375, height: 667 })
  await page.goto('/#savings')
  await loginInRussian(page, participantTwo)
  await expect(page.getByTestId('savings-deposits')).not.toContainText(
    participantOneNearestProduct,
  )

  await page.getByLabel('Сумма, ₽').fill('75 000,75')
  await page.getByLabel('Дата открытия').fill('2026-12-16')
  await page.getByLabel('Деньги нужны к').fill('2027-12-16')
  await page.getByRole('textbox', { name: 'Банк' }).fill('Второй банк')
  await page.getByLabel('Продукт').fill('Продление второго участника')
  await page.getByLabel('Ставка, %').fill('17,5')
  await page.getByLabel('Срок, дней').fill('365')
  await page.getByLabel('Подтверждённая комиссия, ₽').fill('0')
  await page
    .getByTestId('savings-form')
    .getByRole('button', { name: 'Сравнить вклады' })
    .click()
  const yearGroup = page.getByTestId('savings-group-2027-12-16')
  await expect(yearGroup).toContainText('Демо: Вклад с капитализацией')
  await yearGroup
    .locator('tr')
    .filter({ hasText: 'Демо: Вклад с капитализацией' })
    .first()
    .getByRole('button', { name: 'Записать открытый вклад' })
    .click()
  const depositForm = page.getByTestId('savings-deposit-form')
  await depositForm.getByRole('button', { name: 'Сохранить вклад' }).click()
  await expect(page.getByTestId('savings-deposits')).toContainText(
    'Демо: Вклад с капитализацией',
  )

  await page.getByTestId('add-existing-deposit').click()
  await depositForm.getByLabel('Банк').fill('Второй банк')
  await depositForm.getByLabel('Продукт').fill(participantTwoNearestProduct)
  await depositForm.getByLabel('Размещённая сумма, ₽').fill('30 000,50')
  await depositForm.getByLabel('Дата окончания').fill(isoDateInDays(5))
  await depositForm.getByRole('button', { name: 'Сохранить вклад' }).click()
  await expect(page.getByTestId('savings-deposits')).toContainText(
    participantTwoNearestProduct,
  )
  await expect(page.getByTestId('savings-deposits')).not.toContainText(
    participantOneNearestProduct,
  )
})
