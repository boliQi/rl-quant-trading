<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight } from '@lucide/vue'
import { descriptions, titles, primary, challengers, rankText, type Comparison } from '../sorting'
import { inspectSorting } from '../state'
import type { Market } from '../types'
import { num } from '../format'

const props = defineProps<{ data: Comparison; market: Market; horizon: number; compact?: boolean }>()
const items = computed(() => [...primary, 'blend', ...challengers].filter((k) => props.data.places[k]))
const spread = computed(() => {
  const keys = primary
    .filter((k) => props.data.places[k])
    .sort((a, b) => props.data.places[a] - props.data.places[b])
  return { first: keys[0], last: keys.at(-1)! }
})
const relative = (k: string) =>
  (100 * (props.data.total - props.data.places[k])) / Math.max(1, props.data.total - 1)
</script>
<template>
  <div class="rank-profile" :class="{ compact }">
    <header class="between wrap">
      <strong>
        量价名次
        <small>共 {{ num(data.total, 0) }} 只</small>
      </strong>
      <button class="link" @click="inspectSorting(market, horizon === 5 ? '5' : '63')">
        排序对照
        <ArrowUpRight />
      </button>
    </header>
    <div class="rank-grid">
      <div
        v-for="key in items"
        :key="key"
        class="rank-row"
        :class="{ used: key === data.method, alt: challengers.includes(key) }"
        :title="descriptions[key]"
      >
        <span>{{ titles[key] }}</span>
        <div class="rail"><i :style="{ width: relative(key) + '%' }"></i></div>
        <b>{{ num(data.places[key], 0) }}</b>
        <small v-if="!compact">{{ rankText(data.places[key], data.total) }}</small>
      </div>
    </div>
    <div class="rank-caption">
      <span class="used">{{ titles[data.method] }}用于本期评分</span>
      <span>蓝色为试验排序</span>
    </div>
    <p v-if="compact && spread.first && spread.last" class="rank-gap">
      <span>基础信号分歧</span>
      <b
        :title="
          titles[spread.first] +
          '排第 ' +
          num(data.places[spread.first], 0) +
          '，' +
          titles[spread.last] +
          '排第 ' +
          num(data.places[spread.last], 0)
        "
      >
        {{ titles[spread.first] }}与{{ titles[spread.last] }}相差
        {{ num(data.places[spread.last] - data.places[spread.first], 0) }} 位
      </b>
    </p>
    <p v-else-if="!compact" class="rank-desc">
      <template v-if="data.places[spread.first] !== data.places[spread.last]">
        四个基础信号中，{{ titles[spread.first] }}排第 {{ num(data.places[spread.first], 0) }}，{{
          titles[spread.last]
        }}排第 {{ num(data.places[spread.last], 0) }}。
      </template>
      横条越长，量价名次越靠前。范围包含进入量价计算但未通过后续检查的股票。名次不代表收益概率，综合评分另计财务与事件等信息。
    </p>
  </div>
</template>
<style scoped>
.rank-gap {
  display: flex;
  align-items: baseline;
  gap: 3px 8px;
  justify-content: space-between;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: var(--sub);
}
.rank-gap b {
  font-weight: 540;
  color: var(--text);
}
.rank-profile {
  font-size: 13px;
  color: var(--sub);
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
}
.rank-profile strong {
  color: var(--ink);
  font-size: 14px;
}
.rank-profile small {
  font-size: 12px;
  color: var(--muted);
  font-weight: 450;
}
.rank-profile header small {
  margin-left: 5px;
}
.rank-grid {
  display: grid;
  gap: 8px;
}
.rank-row {
  display: grid;
  align-items: center;
  gap: 13px;
  grid-template-columns: 90px minmax(30px, 1fr) 48px 78px;
}
.rank-row b,
.rank-row small {
  text-align: right;
}
.rank-row b {
  font-size: 13px;
  font-weight: 600;
}
.rail {
  height: 6px;
  overflow: hidden;
  background: var(--line);
  border-radius: 3px;
}
.rail i {
  display: block;
  height: 100%;
  min-width: 1px;
  background: var(--muted);
  border-radius: inherit;
}
.rank-row.alt i {
  background: var(--blue);
}
.used,
.used b {
  color: var(--brand);
  font-weight: 600;
}
.used i {
  background: var(--brand);
}
.rank-caption {
  display: flex;
  gap: 8px 15px;
  flex-wrap: wrap;
  font-size: 12px;
}
.rank-caption span {
  display: flex;
  align-items: center;
  gap: 5px;
}
.rank-caption span::before {
  content: '';
  background: var(--blue);
  height: 7px;
  width: 7px;
  border-radius: 2px;
}
.rank-caption .used::before {
  background: var(--brand);
}
.rank-desc {
  font-size: 12px;
  line-height: 1.75;
}
.rank-profile.compact {
  flex: 1;
  gap: 7px;
}
.compact .rank-grid {
  gap: 4px;
}
.compact .rank-row {
  font-size: 12px;
  grid-template-columns: 76px minmax(0, 1fr) 44px;
  gap: 8px;
}
.compact header strong,
.compact .rank-row b,
.compact .link {
  font-size: 12px;
}
.compact .rank-caption,
.compact small {
  font-size: 11px;
}
@media (max-width: 470px) {
  .rank-row {
    font-size: 12px;
    grid-template-columns: 74px minmax(24px, 1fr) 44px 66px;
    gap: 5px;
  }
  .rank-row small {
    font-size: 11px;
  }
}
</style>
