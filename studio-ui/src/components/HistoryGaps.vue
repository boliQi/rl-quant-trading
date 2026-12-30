<script setup lang="ts">
import { computed } from 'vue'
import { ChevronRight } from '@lucide/vue'
import { num } from '../format'
import { gapLabels, gapHints, gapKeys } from '../historyChecks'
import { openGroup } from '../state'
import type { Coverage } from '../types'

const props = defineProps<{ coverage: Coverage }>()
const items = computed(() =>
  gapKeys
    .map((key) => ({ key, count: props.coverage.historyGroups?.[key] ?? 0 }))
    .filter((item) => item.count > 0),
)
</script>

<template>
  <section v-if="coverage.missingHistories && items.length" class="daily-gaps" aria-label="当期日线缺口">
    <button class="gap-total" @click="openGroup('all', { depth: 'gaps' })">
      <span>
        当期日线待补
        <ChevronRight />
      </span>
      <strong>
        {{ num(coverage.missingHistories, 0) }}
        <small>只</small>
      </strong>
    </button>
    <div class="gap-list">
      <button v-for="g in items" :key="g.key" @click="openGroup('all', { depth: g.key })">
        <span>
          <i :class="g.key"></i>
          {{ gapLabels[g.key] }}
          <b>{{ num(g.count, 0) }}</b>
          <ChevronRight />
        </span>
        <small>{{ gapHints[g.key] }}</small>
      </button>
    </div>
  </section>
</template>

<style scoped>
.daily-gaps {
  display: grid;
  grid-template-columns: minmax(116px, auto) 1fr;
  border: 1px solid var(--line);
  border-radius: 8px;
  margin-top: 12px;
  overflow: hidden;
  font-size: 12px;
}
.daily-gaps button {
  padding: 11px 15px;
  text-align: left;
  color: var(--sub);
  min-width: 0;
}
.daily-gaps button:hover,
.daily-gaps button:focus-visible {
  color: var(--brand);
  background: var(--soft);
}
.daily-gaps button:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: -2px;
}
.daily-gaps span,
.daily-gaps strong {
  display: flex;
  align-items: center;
  gap: 6px;
}
.daily-gaps :deep(svg) {
  width: 14px;
  height: 14px;
  opacity: 0.72;
}
.gap-total {
  background: var(--soft);
}
.gap-total strong {
  font-size: 21px;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  margin-top: 1px;
  align-items: baseline;
}
.daily-gaps small {
  font-size: 12px;
  font-weight: normal;
  line-height: 1.5;
  color: var(--sub);
}
.gap-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(178px, 100%), 1fr));
}
.gap-list button {
  border-left: 1px solid var(--line);
}
.gap-list span {
  font-size: 13px;
  margin-bottom: 3px;
}
.gap-list b {
  color: var(--ink);
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}
.gap-list i {
  display: block;
  width: 3px;
  height: 12px;
  border-radius: 3px;
  background: var(--brand);
}
.gap-list .gapRange {
  background: #d27a23;
}
.gap-list .gapQuote {
  background: #8695a9;
}
.gap-list .gapRecheck {
  background: #8971cc;
}
@media (max-width: 800px) {
  .daily-gaps {
    grid-template-columns: 1fr;
  }
  .gap-total {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .daily-gaps button {
    padding: 8px 10px;
  }
  .gap-list {
    grid-template-columns: repeat(auto-fit, minmax(min(140px, 100%), 1fr));
  }
  .gap-list button {
    border-left: 0;
    border-top: 1px solid var(--line);
  }
  .gap-total strong {
    font-size: 17px;
  }
}
</style>
