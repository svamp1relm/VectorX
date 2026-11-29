<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string
    text?: string
    tone?: 'info' | 'warning'
  }>(),
  { text: '', tone: 'info' },
)
</script>

<template>
  <aside class="info-note" :class="`info-note--${tone}`">
    <strong>{{ title }}</strong>
    <p v-if="text">{{ text }}</p>
    <slot />
  </aside>
</template>
