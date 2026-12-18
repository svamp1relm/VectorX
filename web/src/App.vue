<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import AccountsView from './components/AccountsView.vue'
import AutomationView from './components/AutomationView.vue'
import BalanceView from './components/BalanceView.vue'
import BatchDetail from './components/BatchDetail.vue'
import BatchesList from './components/BatchesList.vue'
import ComparisonView from './components/ComparisonView.vue'
import ExperimentDetail from './components/ExperimentDetail.vue'
import ExperimentsList from './components/ExperimentsList.vue'
import GlossaryView from './components/GlossaryView.vue'
import OutOfSampleView from './components/OutOfSampleView.vue'
import RobustnessView from './components/RobustnessView.vue'
import SavingsView from './components/SavingsView.vue'
import { authRequired, authStatus, authUser } from './auth'
import { login, logout } from './api'
import { usePreferences } from './preferences'

type View =
  | 'experiments'
  | 'batches'
  | 'compare'
  | 'savings'
  | 'accounts'
  | 'balance'
  | 'automation'
  | 'guide'
type ResearchCheck = 'oos' | 'robustness' | null

const view = ref<View>('experiments')
const selectedId = ref<number | null>(null)
const selectedBatchId = ref<number | null>(null)
const selectedExperimentName = ref('')
const activeCheck = ref<ResearchCheck>(null)
const { locale, theme, setLocale, setTheme, t } = usePreferences()
const loginEmail = ref('')
const loginPassword = ref('')
const loginError = ref('')

const isAuthGate = computed(
  () => authRequired && authStatus.value !== 'authenticated',
)

const routeNames: View[] = [
  'experiments',
  'batches',
  'compare',
  'savings',
  'accounts',
  'balance',
  'automation',
  'guide',
]

function viewFromHash(): View | null {
  const route = window.location.hash.slice(1)
  return routeNames.includes(route as View) ? (route as View) : null
}

function syncHashRoute() {
  window.history.replaceState(null, '', `#${view.value}`)
}

function handleHashChange() {
  const route = viewFromHash()
  if (route !== null) view.value = route
}

function resetSelection() {
  selectedId.value = null
  selectedBatchId.value = null
  selectedExperimentName.value = ''
  activeCheck.value = null
}

function showExperiments() {
  view.value = 'experiments'
  resetSelection()
}

function showBatches() {
  view.value = 'batches'
  resetSelection()
}

function showCompare() {
  view.value = 'compare'
  resetSelection()
}

function showSavings() {
  view.value = 'savings'
  resetSelection()
}

function showAccounts() {
  view.value = 'accounts'
  resetSelection()
}

function showBalance() {
  view.value = 'balance'
  resetSelection()
}

function showAutomation() {
  view.value = 'automation'
  resetSelection()
}

function showGuide() {
  view.value = 'guide'
  resetSelection()
}

async function submitLogin() {
  loginError.value = ''
  try {
    await login(loginEmail.value.trim(), loginPassword.value)
    loginPassword.value = ''
  } catch (error) {
    loginError.value = error instanceof Error ? error.message : String(error)
  }
}

async function handleLogout() {
  try {
    await logout()
  } catch {
    // A revoked or expired session already switches the app to the login gate.
  }
}

function selectExperiment(id: number) {
  selectedId.value = id
  activeCheck.value = null
}

function openCheck(check: Exclude<ResearchCheck, null>, name: string) {
  selectedExperimentName.value = name
  activeCheck.value = check
}

watch(view, syncHashRoute)

onMounted(() => {
  const route = viewFromHash()
  if (route !== null) {
    view.value = route
  } else {
    syncHashRoute()
  }
  window.addEventListener('hashchange', handleHashChange)
})

onUnmounted(() => {
  window.removeEventListener('hashchange', handleHashChange)
})
</script>

<template>
  <a class="skip-link" href="#main-content">{{ t('actions.skipToContent') }}</a>
  <main id="main-content">
    <header class="app-header">
      <div class="brand">
        <img class="brand__mark" src="/favicon.svg" alt="" width="44" height="44" />
        <div>
          <span class="brand__name">{{ t('app.title') }}</span>
          <p>{{ t('app.subtitle') }}</p>
        </div>
      </div>
      <nav class="preference-control" data-testid="view-switch">
        <div class="segmented-control">
          <button type="button" :aria-pressed="view === 'experiments'" :class="{ active: view === 'experiments' }" @click="showExperiments">
            {{ t('list.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'batches'" :class="{ active: view === 'batches' }" @click="showBatches">
            {{ t('batches.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'compare'" :class="{ active: view === 'compare' }" @click="showCompare">
            {{ t('compare.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'savings'" :class="{ active: view === 'savings' }" @click="showSavings">
            {{ t('savings.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'accounts'" :class="{ active: view === 'accounts' }" @click="showAccounts">
            {{ t('accounts.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'balance'" :class="{ active: view === 'balance' }" @click="showBalance">
            {{ t('balance.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'automation'" :class="{ active: view === 'automation' }" @click="showAutomation">
            {{ t('automation.title') }}
          </button>
          <button type="button" :aria-pressed="view === 'guide'" :class="{ active: view === 'guide' }" @click="showGuide">
            {{ t('guide.title') }}
          </button>
        </div>
      </nav>
      <div class="preferences">
        <div v-if="authRequired" class="preference-control session-control">
          <span>{{ authUser?.email ?? t('auth.sessionAnonymous') }}</span>
          <button
            v-if="authStatus === 'authenticated'"
            type="button"
            data-testid="logout"
            @click="handleLogout"
          >
            {{ t('auth.logout') }}
          </button>
        </div>
        <div class="preference-control" data-testid="language-switch">
          <span>{{ t('controls.language') }}</span>
          <div class="segmented-control">
            <button
              type="button"
              :aria-pressed="locale === 'en'"
              :class="{ active: locale === 'en' }"
              @click="setLocale('en')"
            >
              {{ t('controls.english') }}
            </button>
            <button
              type="button"
              :aria-pressed="locale === 'ru'"
              :class="{ active: locale === 'ru' }"
              @click="setLocale('ru')"
            >
              {{ t('controls.russian') }}
            </button>
          </div>
        </div>
        <div class="preference-control" data-testid="theme-switch">
          <span>{{ t('controls.theme') }}</span>
          <div class="segmented-control">
            <button
              type="button"
              :aria-pressed="theme === 'light'"
              :class="{ active: theme === 'light' }"
              @click="setTheme('light')"
            >
              {{ t('controls.light') }}
            </button>
            <button
              type="button"
              :aria-pressed="theme === 'dark'"
              :class="{ active: theme === 'dark' }"
              @click="setTheme('dark')"
            >
              {{ t('controls.dark') }}
            </button>
          </div>
        </div>
      </div>
    </header>

    <section v-if="isAuthGate" class="auth-panel" data-testid="auth-panel" aria-live="polite">
      <h1>{{ t('auth.title') }}</h1>
      <p v-if="authStatus === 'expired'">{{ t('auth.expired') }}</p>
      <p v-else>{{ t('auth.intro') }}</p>
      <form class="auth-form" @submit.prevent="submitLogin">
        <label>
          <span>{{ t('auth.email') }}</span>
          <input
            v-model="loginEmail"
            type="email"
            name="email"
            autocomplete="username"
            required
          />
        </label>
        <label>
          <span>{{ t('auth.password') }}</span>
          <input
            v-model="loginPassword"
            type="password"
            name="password"
            autocomplete="current-password"
            required
          />
        </label>
        <p v-if="loginError" class="error-message" role="alert">{{ loginError }}</p>
        <button class="primary-action" type="submit" :disabled="authStatus === 'authenticating'">
          {{
            authStatus === 'authenticating'
              ? t('state.loading')
              : t('auth.login')
          }}
        </button>
      </form>
    </section>

    <template v-else-if="view === 'experiments'">
      <ExperimentsList v-if="selectedId === null" @select="selectExperiment" />
      <template v-else>
        <ExperimentDetail
          v-if="activeCheck === null"
          :id="selectedId"
          @back="resetSelection"
          @open-check="openCheck"
        />
        <OutOfSampleView
          v-else-if="activeCheck === 'oos'"
          :base-experiment-id="selectedId"
          :base-experiment-name="selectedExperimentName"
          @back="activeCheck = null"
        />
        <RobustnessView
          v-else
          :base-experiment-id="selectedId"
          :base-experiment-name="selectedExperimentName"
          @back="activeCheck = null"
        />
      </template>
    </template>
    <template v-else-if="view === 'batches'">
      <BatchesList v-if="selectedBatchId === null" @select="(id) => (selectedBatchId = id)" />
      <BatchDetail
        v-else
        :id="selectedBatchId"
        @back="selectedBatchId = null"
        @select-experiment="
          (id) => {
            view = 'experiments'
            selectedBatchId = null
            selectExperiment(id)
          }
        "
      />
    </template>
    <ComparisonView v-else-if="view === 'compare'" />
    <SavingsView v-else-if="view === 'savings'" />
    <AccountsView v-else-if="view === 'accounts'" />
    <BalanceView v-else-if="view === 'balance'" />
    <AutomationView v-else-if="view === 'automation'" />
    <GlossaryView v-else />
  </main>
</template>
