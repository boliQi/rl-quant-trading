<script setup lang="ts">
import { computed, useId } from 'vue'
const props = withDefaults(defineProps<{ values: number[]; dotted?: boolean; label?: string }>(), {
  dotted: false,
})
const gradient = 'spark' + useId().replace(/[^a-z0-9]/gi, '')
const line = computed(() => {
  const v = props.values
  const min = Math.min(...v),
    max = Math.max(...v)
  return v
    .map((y, i) =>
      [(i / Math.max(1, v.length - 1)) * 172, 47 - 40 * ((y - min) / (max - min || 1))]
        .map((n) => n.toFixed(2))
        .join(','),
    )
    .join(' ')
})
</script>
<template>
  <svg
    viewBox="0 0 172 56"
    fill="none"
    preserveAspectRatio="none"
    role="img"
    :aria-label="label || '近 40 个交易日走势'"
    v-if="values.length"
  >
    <defs>
      <linearGradient :id="gradient" x1="0" x2="0" y1="0" y2="1" gradientUnits="objectBoundingBox">
        <stop offset="0%" stop-color="currentColor" stop-opacity=".18" />
        <stop offset="100%" stop-color="currentColor" stop-opacity="0" />
      </linearGradient>
    </defs>
    <polygon :points="'0,56 ' + line + ' 172,56'" :fill="'url(#' + gradient + ')'" />
    <polyline
      :points="line"
      stroke="currentColor"
      stroke-width="1.85"
      stroke-linejoin="round"
      stroke-linecap="round"
      vector-effect="non-scaling-stroke"
    />
  </svg>
</template>
