import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { usePreferences } from '../preferences'
import GlossaryView from './GlossaryView.vue'

describe('GlossaryView', () => {
  beforeEach(() => {
    usePreferences().setLocale('en')
  })

  it('explains research types, metrics and reproducibility', () => {
    const wrapper = mount(GlossaryView)

    expect(wrapper.text()).toContain('Historical backtest')
    expect(wrapper.text()).toContain('Monte Carlo')
    expect(wrapper.text()).toContain('R and R multiples')
    expect(wrapper.text()).toContain('stop_loss_pct normalizes R but does not execute a stop-loss')
    expect(wrapper.text()).toContain('Raw trades')
  })

  it('renders the full guide in Russian without untranslated keys', async () => {
    const wrapper = mount(GlossaryView)
    await usePreferences().setLocale('ru')

    expect(wrapper.text()).toContain('Руководство по VectorX')
    expect(wrapper.text()).not.toContain('guide.')
    expect(wrapper.text()).toContain('R и R-кратные')
    expect(wrapper.text()).toContain('не исполняет stop-loss')
  })
})
