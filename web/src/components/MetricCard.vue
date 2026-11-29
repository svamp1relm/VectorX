<script setup lang="ts">
defineOptions({ inheritAttrs: false })

defineProps<{
  label: string
  value: string | number
  help?: string
}>()
</script>

<template>
  <article class="metric-card">
    <p class="metric-card__label">{{ label }}</p>
    <strong class="metric-card__value" v-bind="$attrs">{{ value }}</strong>
    <p v-if="help" class="metric-card__help">{{ help }}</p>
  </article>
</template>
