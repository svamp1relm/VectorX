import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'
import { usePreferences } from './preferences'

vi.mock('./api', () => ({
  listExperiments: vi.fn().mockResolvedValue([]),
  getExperiment: vi.fn(),
  getResults: vi.fn(),
  getEquity: vi.fn(),
  getAnalysis: vi.fn(),
  compareExpectancy: vi.fn(),
  listBatches: vi.fn().mockResolvedValue([]),
  getBatch: vi.fn(),
  runOutOfSample: vi.fn(),
  runSensitivity: vi.fn(),
  runWalkForward: vi.fn(),
  getBlockBootstrap: vi.fn(),
  exportUrl: vi.fn(() => 'http://example.com/export'),
  listCapitalAccounts: vi.fn().mockResolvedValue([]),
  createCapitalAccount: vi.fn(),
  archiveCapitalAccount: vi.fn(),
  listCapitalPositions: vi.fn().mockResolvedValue([]),
  addCapitalPosition: vi.fn(),
  correctCapitalPosition: vi.fn(),
  getCapitalPositionHistory: vi.fn(),
}))

describe('App', () => {
  const preferences = usePreferences()

  beforeEach(() => {
    window.localStorage.clear()
    window.location.hash = '#experiments'
    preferences.setLocale('en')
    preferences.setTheme('light')
  })

  it('shows the experiments list by default', () => {
    const wrapper = mount(App)

    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'ExperimentDetail' }).exists()).toBe(false)
  })

  it('shows experiment detail after a select event, with the chosen id', async () => {
    const wrapper = mount(App)

    await wrapper.findComponent({ name: 'ExperimentsList' }).vm.$emit('select', 7)

    const detail = wrapper.findComponent({ name: 'ExperimentDetail' })
    expect(detail.exists()).toBe(true)
    expect(detail.props('id')).toBe(7)
  })

  it('returns to the list after a back event', async () => {
    const wrapper = mount(App)
    await wrapper.findComponent({ name: 'ExperimentsList' }).vm.$emit('select', 7)

    await wrapper.findComponent({ name: 'ExperimentDetail' }).vm.$emit('back')

    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'ExperimentDetail' }).exists()).toBe(false)
  })

  it('switches to the batches view and back', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[1].trigger('click')

    expect(wrapper.findComponent({ name: 'BatchesList' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(false)

    await viewSwitch.findAll('button')[0].trigger('click')

    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(true)
  })

  it('opens the comparison view from the main navigation', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[2].trigger('click')

    expect(wrapper.findComponent({ name: 'ComparisonView' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(false)
  })

  it('opens the savings pilot view from the main navigation', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[3].trigger('click')

    expect(wrapper.findComponent({ name: 'SavingsView' }).exists()).toBe(true)
  })

  it('restores the savings section from a non-sensitive hash route', async () => {
    window.location.hash = '#savings'
    const wrapper = mount(App)
    await nextTick()

    expect(wrapper.findComponent({ name: 'SavingsView' }).exists()).toBe(true)
    expect(window.location.hash).toBe('#savings')
  })

  it('opens the accounts view from the main navigation', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[4].trigger('click')

    expect(wrapper.findComponent({ name: 'AccountsView' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'ExperimentsList' }).exists()).toBe(false)
  })

  it('opens the plain-language guide from the main navigation', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[7].trigger('click')

    expect(wrapper.findComponent({ name: 'GlossaryView' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'OutOfSampleView' }).exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'RobustnessView' }).exists()).toBe(false)
  })

  it('opens sandbox automation from the main navigation', async () => {
    const wrapper = mount(App)
    const viewSwitch = wrapper.get('[data-testid="view-switch"]')

    await viewSwitch.findAll('button')[6].trigger('click')

    expect(wrapper.findComponent({ name: 'AutomationView' }).exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'GlossaryView' }).exists()).toBe(false)
  })

  it('opens OOS in the context of the selected experiment and returns to its detail', async () => {
    const wrapper = mount(App)
    await wrapper.findComponent({ name: 'ExperimentsList' }).vm.$emit('select', 7)
    await wrapper.findComponent({ name: 'ExperimentDetail' }).vm.$emit('open-check', 'oos', 'BTC test')

    const oos = wrapper.findComponent({ name: 'OutOfSampleView' })
    expect(oos.exists()).toBe(true)
    expect(oos.props('baseExperimentId')).toBe(7)
    expect(oos.props('baseExperimentName')).toBe('BTC test')

    await oos.vm.$emit('back')
    expect(wrapper.findComponent({ name: 'ExperimentDetail' }).exists()).toBe(true)
  })

  it('opens robustness in the context of the selected experiment', async () => {
    const wrapper = mount(App)
    await wrapper.findComponent({ name: 'ExperimentsList' }).vm.$emit('select', 9)
    await wrapper.findComponent({ name: 'ExperimentDetail' }).vm.$emit('open-check', 'robustness', 'Model test')

    const robustness = wrapper.findComponent({ name: 'RobustnessView' })
    expect(robustness.exists()).toBe(true)
    expect(robustness.props('baseExperimentId')).toBe(9)
    expect(robustness.props('baseExperimentName')).toBe('Model test')
  })

  it('switches the interface language between English and Russian', async () => {
    const wrapper = mount(App)
    const languageSwitch = wrapper.get('[data-testid="language-switch"]')

    expect(languageSwitch.text()).toContain('EN')
    expect(wrapper.text()).toContain('Research')

    await languageSwitch.findAll('button')[1].trigger('click')

    expect(wrapper.text()).toContain('Исследования')
    expect(window.localStorage.getItem('vectorx.locale')).toBe('ru')

    await languageSwitch.findAll('button')[0].trigger('click')

    expect(wrapper.text()).toContain('Research')
  })

  it('switches between light and dark themes', async () => {
    const wrapper = mount(App)
    const themeSwitch = wrapper.get('[data-testid="theme-switch"]')

    expect(document.documentElement.dataset.theme).toBe('light')

    await themeSwitch.findAll('button')[1].trigger('click')

    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(window.localStorage.getItem('vectorx.theme')).toBe('dark')

    await themeSwitch.findAll('button')[0].trigger('click')

    expect(document.documentElement.dataset.theme).toBe('light')
  })
})
