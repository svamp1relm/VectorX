import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import path from 'node:path'

const apiBase = process.env.E2E_API_BASE ?? 'http://127.0.0.1:8001'
const authRequired = process.env.E2E_AUTH_REQUIRED === 'true'
const participant = {
  email: 'participant-one@example.com',
  password: 'participant-one-password-123',
}

test.skip(!authRequired, 'closed-pilot auth checks require E2E_AUTH_REQUIRED=true')

async function apiLogin(request: APIRequestContext) {
  const response = await request.post(`${apiBase}/auth/login`, { data: participant })
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as { token: string }
}

async function useEnglishInterface(page: Page) {
  await page.getByRole('button', { name: 'EN', exact: true }).click()
}

test('the closed pilot hides public recovery, research, and catalog writes', async ({
  request,
}) => {
  expect(
    (await request.get(`${apiBase}/savings-pilot/notifications/preferences`)).status(),
  ).toBe(401)

  const { token } = await apiLogin(request)
  const headers = { Authorization: `Bearer ${token}` }
  const blocked = [
    ['POST', '/auth/register', { email: 'new@example.com', password: 'password123' }],
    ['POST', '/auth/password-reset/request', { email: participant.email }],
    ['POST', '/catalog/tax-rules', { payload: {} }],
    ['POST', '/catalog/tariff-rules', { payload: {} }],
    ['GET', '/experiments', undefined],
    ['GET', '/docs', undefined],
  ] as const

  for (const [method, path, data] of blocked) {
    const response = await request.fetch(`${apiBase}${path}`, { method, data, headers })
    expect(response.status(), `${method} ${path}`).toBe(404)
  }
})

test('login preserves the savings section across a full page reload', async ({ page }) => {
  await page.goto('/#savings')
  await useEnglishInterface(page)
  await expect(page.getByTestId('auth-panel')).toBeVisible()
  await expect(page.getByTestId('savings-form')).not.toBeVisible()

  await page.getByLabel('Email').fill(participant.email)
  await page.getByLabel('Password').fill(participant.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByTestId('savings-form')).toBeVisible()
  expect(page.url()).toContain('#savings')

  await page.reload()
  await expect(page.getByTestId('auth-panel')).toBeVisible()
  await page.getByLabel('Email').fill(participant.email)
  await page.getByLabel('Password').fill(participant.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByTestId('savings-form')).toBeVisible()
  expect(page.url()).toContain('#savings')
})

test('a session revoked by the operator returns the participant to login', async ({ page }) => {
  await page.goto('/#savings')
  await useEnglishInterface(page)
  await page.getByLabel('Email').fill(participant.email)
  await page.getByLabel('Password').fill(participant.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByTestId('savings-form')).toBeVisible()

  const { execFileSync } = await import('node:child_process')
  execFileSync(
    'uv',
    [
      'run',
      'vectorx',
      'identity',
      'revoke-sessions',
      '--email',
      participant.email,
    ],
    {
      cwd: path.resolve(process.cwd(), '..'),
      env: process.env,
      encoding: 'utf8',
    },
  )

  await page.getByTestId('savings-notification-toggle').click()
  await expect(page.getByTestId('auth-panel')).toBeVisible()
  await expect(page.getByTestId('auth-panel')).toContainText('session has expired')
})
