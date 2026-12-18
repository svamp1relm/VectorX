import { describe, expect, it, vi } from 'vitest'

describe('auth mode', () => {
  it('is enabled by the pilot build flag', async () => {
    vi.stubEnv('VITE_AUTH_REQUIRED', 'true')
    vi.resetModules()
    const auth = await import('./auth')

    expect(auth.authRequired).toBe(true)
    expect(auth.authStatus.value).toBe('unauthenticated')
    auth.setAuthSession('token', {
      id: 1,
      email: 'participant@example.com',
      role: 'user',
      is_active: true,
      created_at: '2026-12-18T00:00:00Z',
    })
    expect(auth.getAuthToken()).toBe('token')
    auth.clearAuthSession(true)
    expect(auth.authStatus.value).toBe('expired')
    expect(auth.getAuthToken()).toBeNull()
  })

  it('keeps the local demo mode unauthenticated by default', async () => {
    vi.stubEnv('VITE_AUTH_REQUIRED', 'false')
    vi.resetModules()
    const auth = await import('./auth')

    expect(auth.authRequired).toBe(false)
    expect(auth.authStatus.value).toBe('authenticated')
    expect(auth.getAuthToken()).toBeNull()
  })
})
