import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import MetricCard from './MetricCard.vue'

describe('MetricCard', () => {
  it('renders the value with forwarded test attributes on the value element', () => {
    const wrapper = mount(MetricCard, {
      props: { label: 'Total trades', value: '0', help: 'All runs' },
      attrs: { 'data-testid': 'total-trades-value' },
    })

    expect(wrapper.get('[data-testid="total-trades-value"]').text()).toBe('0')
    expect(wrapper.text()).toContain('All runs')
  })
})
