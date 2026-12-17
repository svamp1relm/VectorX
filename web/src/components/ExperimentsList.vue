<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { listExperiments } from '../api'
import { formatDate, formatNumber, formatPercent } from '../format'
import { usePreferences } from '../preferences'
import type { ExperimentSummaryItem } from '../types'
import ResearchWorkspace from './ResearchWorkspace.vue'

const emit = defineEmits<{ select: [id: number] }>()
const { locale, t } = usePreferences()

const experiments = ref<ExperimentSummaryItem[]>([])
const loading = ref(true)
const error = ref<string | null>(null)

async function load() {
  if (loading.value && experiments.value.length > 0) return
  loading.value = true
  error.value = null
  try {
    experiments.value = await listExperiments()
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="research-list">
    <header class="page-intro">
      <p class="eyebrow">{{ t('list.eyebrow') }}</p>
      <h1>{{ t('list.title') }}</h1>
      <p class="page-intro__lead">{{ t('list.intro') }}</p>
    </header>

    <div class="research-types">
      <article>
        <h2>{{ t('list.historicalTitle') }}</h2>
        <p>{{ t('list.historicalText') }}</p>
      </article>
      <article>
        <h2>{{ t('list.monteCarloTitle') }}</h2>
        <p>{{ t('list.monteCarloText') }}</p>
      </article>
    </div>

    <ResearchWorkspace @select="emit('select', $event)" />

    <p v-if="loading" role="status">{{ t('state.loading') }}</p>
    <div v-else-if="error" class="error-state" role="alert">
      <p>{{ error }}</p>
      <button type="button" @click="load">{{ t('actions.retry') }}</button>
    </div>
    <section v-else-if="experiments.length === 0" class="empty-state">
      <h2>{{ t('list.emptyTitle') }}</h2>
      <p>{{ t('list.emptyText') }}</p>
      <div class="empty-state__command">
        <strong>{{ t('list.emptyDemo') }}</strong>
        <code>./scripts/seed_demo.sh</code>
      </div>
      <div class="empty-state__command">
        <strong>{{ t('list.emptyCli') }}</strong>
        <code>vectorx run configs/experiments/btc_1h.yaml</code>
      </div>
    </section>
    <div v-else class="experiment-list">
      <article v-for="experiment in experiments" :key="experiment.id" class="experiment-item">
        <div class="experiment-item__heading">
          <div>
            <p class="eyebrow">{{ t(`type.${experiment.spec_type}`) }}</p>
            <h2>{{ experiment.name }}</h2>
          </div>
          <span class="status-badge" :class="`status-badge--${experiment.status}`">
            {{ t(`status.${experiment.status}`) }}
          </span>
        </div>
        <p class="experiment-item__date">
          {{ t('list.created') }}: {{ formatDate(experiment.created_at, locale) }}
        </p>
        <dl class="experiment-item__metrics">
          <div>
            <dt>{{ t(experiment.mean_cagr === null ? 'list.totalReturn' : 'list.cagr') }}</dt>
            <dd>
              {{ formatPercent(experiment.mean_cagr ?? experiment.mean_total_return, locale) }}
            </dd>
          </div>
          <div>
            <dt>{{ t('table.runs') }}</dt>
            <dd>{{ formatNumber(experiment.runs, locale, 0) }}</dd>
          </div>
          <div>
            <dt>{{ t('list.lossProbability') }}</dt>
            <dd>{{ formatPercent(experiment.p_negative, locale) }}</dd>
          </div>
          <div v-if="experiment.spec_type === 'monte_carlo'">
            <dt>{{ t('list.ruinProbability') }}</dt>
            <dd>{{ formatPercent(experiment.p_ruined, locale) }}</dd>
          </div>
        </dl>
        <button
          type="button"
          class="primary-action"
          :data-testid="`experiment-row-${experiment.id}`"
          @click="emit('select', experiment.id)"
        >
          {{ t('actions.openResult') }}
        </button>
      </article>
    </div>
  </div>
</template>
