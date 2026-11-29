<script setup lang="ts">
import { usePreferences } from '../preferences'
import InfoNote from './InfoNote.vue'

const { t } = usePreferences()

const sections = [
  {
    title: 'guide.typesTitle',
    terms: [
      ['guide.historicalTitle', 'guide.historicalText'],
      ['guide.monteCarloTitle', 'guide.monteCarloText'],
      ['guide.oosTitle', 'guide.oosText'],
      ['guide.sensitivityTitle', 'guide.sensitivityText'],
      ['guide.walkForwardTitle', 'guide.walkForwardText'],
      ['guide.bootstrapTitle', 'guide.bootstrapText'],
    ],
  },
  {
    title: 'guide.metricsTitle',
    terms: [
      ['guide.rTitle', 'guide.rText'],
      ['guide.grossNetTitle', 'guide.grossNetText'],
      ['guide.expectancyTitle', 'guide.expectancyText'],
      ['guide.ciTitle', 'guide.ciText'],
      ['guide.drawdownTitle', 'guide.drawdownText'],
      ['guide.profitFactorTitle', 'guide.profitFactorText'],
      ['guide.riskRatiosTitle', 'guide.riskRatiosText'],
    ],
  },
  {
    title: 'guide.technicalTitle',
    terms: [
      ['guide.runTitle', 'guide.runText'],
      ['guide.seedTitle', 'guide.seedText'],
      ['guide.probabilitiesTitle', 'guide.probabilitiesText'],
      ['guide.rawTradesTitle', 'guide.rawTradesText'],
    ],
  },
]
</script>

<template>
  <div class="guide-view">
    <header class="page-intro">
      <p class="eyebrow">{{ t('guide.eyebrow') }}</p>
      <h1>{{ t('guide.title') }}</h1>
      <p class="page-intro__lead">{{ t('guide.description') }}</p>
    </header>

    <InfoNote :title="t('guide.limitsTitle')" :text="t('guide.limitsText')" />

    <section v-for="section in sections" :key="section.title" class="guide-section">
      <h2>{{ t(section.title) }}</h2>
      <div class="guide-grid">
        <article v-for="[title, text] in section.terms" :key="title" class="guide-term">
          <h3>{{ t(title) }}</h3>
          <p>{{ t(text) }}</p>
        </article>
      </div>
    </section>
  </div>
</template>
