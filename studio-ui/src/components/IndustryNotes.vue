<script setup lang="ts">
import { ArrowUpRight, ChartNoAxesColumn, ChevronRight } from '@lucide/vue'
import { go, industryFocus } from '../state'
import { num, pct, safeLink, dt } from '../format'
import type { Indicator, Market } from '../types'

const props = defineProps<{
  market: Market
  sector: string
  question: string
  records: Indicator[]
  historical?: boolean
  inline?: boolean
}>()
function inspect() {
  industryFocus.value = props.sector
  go('industry', props.market)
}
const change = (v: Indicator) =>
  v.change != null
    ? pct(v.change, 1)
    : num(v.delta, 3, true) + (v.unit === '%' && v.delta != null ? ' 个百分点' : '')
</script>
<template>
  <section class="industry-notes">
    <div class="between wrap">
      <h3 class="title-icon">
        <ChartNoAxesColumn />
        产业与经营假设
      </h3>
      <button v-if="!historical && !inline" class="link" @click="inspect">
        对照同行
        <ChevronRight />
      </button>
    </div>
    <p>{{ question }}</p>
    <div v-if="records.length" class="observations">
      <a
        v-for="v in records"
        :key="v.key"
        :href="safeLink(v.url)"
        target="_blank"
        rel="noopener noreferrer"
        :title="[v.caption || v.name, v.source, '采集于 ' + dt(v.observed, true), '打开原始来源'].join(' · ')"
      >
        <span class="between">
          <b>{{ v.name }}</b>
          <ArrowUpRight />
        </span>
        <div class="rows wrap">
          <strong>{{ num(v.value, Math.abs(v.value) < 10 ? 3 : 2) }}</strong>
          <small>{{ v.unit }}</small>
        </div>
        <small>{{ v.period }} · 较上{{ v.frequency }} {{ change(v) }}</small>
        <small>{{ v.source }}</small>
      </a>
    </div>
    <small v-else>本次研究没有匹配到可用的行业读数。</small>
    <small v-if="records.length">按行业匹配，未核实公司实际敞口。这些观察值不参与选股打分。</small>
  </section>
</template>
<style scoped>
.industry-notes p {
  color: var(--ink);
  font-size: 13px;
  line-height: 1.8;
  margin: 9px 0;
}
.industry-notes > small {
  display: block;
  line-height: 1.65;
  margin-top: 9px;
}
.observations {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.observations a {
  padding: 11px 13px;
  border: 1px solid var(--line);
  border-radius: 9px;
  min-width: 0;
  line-height: 1.5;
  display: grid;
  gap: 1px;
  background: var(--flat);
  color: var(--ink);
}
.observations a:hover {
  border-color: var(--brand-edge);
  background: var(--brand-faint);
}
.observations b {
  font-size: 13px;
  font-weight: 550;
}
.observations strong {
  font-size: 18px;
  font-weight: 600;
}
.observations .rows {
  gap: 5px;
}
.observations .lucide {
  height: 14px;
  width: 14px;
  color: var(--brand);
}
.observations small {
  color: var(--sub);
  font-size: 12px;
}
@media (max-width: 470px) {
  .observations {
    grid-template-columns: 1fr;
  }
}
</style>
