<script setup lang="ts">
import { market, page, go, home } from '../state'
import { labels, markets, shortDate } from '../format'
defineProps<{ dates?: boolean }>()
</script>
<template>
  <div class="segment" aria-label="市场">
    <button
      v-for="m in markets"
      :key="m"
      :class="{ on: m === market }"
      :aria-pressed="m === market"
      @click="go(page, m)"
    >
      {{ labels[m] }}
      <span v-if="dates">{{ shortDate(home?.markets[m].asOf) }}</span>
    </button>
  </div>
</template>
<style scoped>
.segment span {
  font-size: 11px;
  font-weight: 460;
  margin-left: 6px;
  color: var(--muted);
}
@media (max-width: 780px) {
  .segment span {
    display: none;
  }
}
</style>
