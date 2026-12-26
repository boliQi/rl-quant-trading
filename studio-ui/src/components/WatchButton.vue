<script setup lang="ts">
import { Star } from '@lucide/vue'
import { computed } from 'vue'
import type { Market } from '../types'
import { isWatched, toggleWatch } from '../state'
const props = defineProps<{ m: Market; symbol: string; large?: boolean }>()
const on = computed(() => isWatched(props.m, props.symbol))
</script>
<template>
  <button
    class="icon star"
    :class="{ chosen: on, sm: !large }"
    :title="on ? '移出自选' : '加入自选'"
    :aria-label="(on ? '移出自选 ' : '加入自选 ') + symbol"
    :aria-pressed="on"
    @click.stop="toggleWatch(m, symbol)"
  >
    <Star :fill="on ? 'currentColor' : 'none'" />
  </button>
</template>
<style scoped>
.star {
  color: var(--muted);
}
.star.chosen,
.star:hover:not(:disabled) {
  color: #e3a231;
}
</style>
