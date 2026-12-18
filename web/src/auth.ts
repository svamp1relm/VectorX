import { ref } from 'vue'

export type AuthStatus = 'unauthenticated' | 'authenticating' | 'authenticated' | 'expired'

export interface AuthUser {
  id: number
  email: string
  role: 'user' | 'admin'
  is_active: boolean
  created_at: string
}

export const authRequired = import.meta.env.VITE_AUTH_REQUIRED === 'true'
export const authStatus = ref<AuthStatus>(authRequired ? 'unauthenticated' : 'authenticated')
export const authUser = ref<AuthUser | null>(null)

let authToken: string | null = null

export function getAuthToken(): string | null {
  return authToken
}

export function setAuthSession(token: string, user: AuthUser): void {
  authToken = token
  authUser.value = user
  authStatus.value = 'authenticated'
}

export function clearAuthSession(expired = false): void {
  authToken = null
  authUser.value = null
  authStatus.value = expired ? 'expired' : 'unauthenticated'
}

export function startAuthenticating(): void {
  authStatus.value = 'authenticating'
}

export function resetAuthForTests(): void {
  authToken = null
  authUser.value = null
  authStatus.value = authRequired ? 'unauthenticated' : 'authenticated'
}
