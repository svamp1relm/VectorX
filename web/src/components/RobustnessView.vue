<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { usePreferences } from '../preferences'
import SensitivityPanel from './SensitivityPanel.vue'
import WalkForwardPanel from './WalkForwardPanel.vue'
import BlockBootstrapPanel from './BlockBootstrapPanel.vue'
import InfoNote from './InfoNote.vue'

const props = withDefaults(
  defineProps<{
    baseExperimentId?: number | null
    baseExperimentName?: string
  }>(),
  { baseExperimentId: null, baseExperimentName: '' },
)
const emit = defineEmits<{ back: [] }>()
const { t } = usePreferences()
const baseExperimentId = ref<number | null>(props.baseExperimentId)
const sensitivityLoading = ref(false)
const walkForwardLoading = ref(false)
const blockBootstrapLoading = ref(false)
const analysisRunning = computed(
  () => sensitivityLoading.value || walkForwardLoading.value || blockBootstrapLoading.value,
)
const contextual = computed(() => props.baseExperimentId !== null)

watch(
  () => props.baseExperimentId,
  (value) => {
    baseExperimentId.value = value
  },
)
</script>

<template>
  <div class="analysis-view">
    <button v-if="contextual" type="button" class="back-button" @click="emit('back')">
      &larr; {{ t('actions.back') }}
    </button>
    <header class="page-intro page-intro--compact">
      <p class="eyebrow">Robustness</p>
      <h1>{{ t('robustness.title') }}</h1>
    </header>
    <InfoNote :title="t('robustness.title')" :text="t('robustness.description')" />

    <p v-if="contextual" class="context-banner">
      {{ t('robustness.context') }}: <strong>{{ baseExperimentName || `#${baseExperimentId}` }}</strong>
    </p>
    <div v-else class="comparison-controls">
      <label>
        <span>{{ t('oos.baseExperimentId') }}</span>
        <input v-model.number="baseExperimentId" name="robustness-base-id" type="number" autocomplete="off" :disabled="analysisRunning" data-testid="robustness-base-id" />
      </label>
    </div>

    <SensitivityPanel :base-experiment-id="baseExperimentId" @update:loading="sensitivityLoading = $event" />
    <WalkForwardPanel :base-experiment-id="baseExperimentId" @update:loading="walkForwardLoading = $event" />
    <BlockBootstrapPanel :base-experiment-id="baseExperimentId" @update:loading="blockBootstrapLoading = $event" />
  </div>
</template>
