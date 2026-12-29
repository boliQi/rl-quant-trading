<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChartColumn, ChevronLeft, ChevronRight } from '@lucide/vue'
import { pct, tone } from '../format'
import type { RiskRow } from '../candidateRisk'
const props = defineProps<{ item: RiskRow; benchmark: string; cost: number; period: number }>()
const at = ref(-1)
const vals = computed(() => props.item.values)
// Keep the same dates in focus when comparing names or switching fees.
watch(
  vals,
  (rows, previous) => {
    const day = previous?.[at.value]?.date
    const i = day ? rows.findIndex((v) => v.date.every((d, j) => d === day[j])) : -1
    at.value = i < 0 ? rows.length - 1 : i
  },
  { immediate: true },
)
const value = computed(() => vals.value[at.value])
const pos = (i: number) => (500 * (i + 0.5)) / vals.value.length
const scale = computed(() => {
  const y = vals.value.map((v) => v.net)
  const hi = Math.max(0, ...y)
  const lo = Math.min(0, ...y)
  const map = (x: number) => 5 + (100 * (hi - x)) / Math.max(hi - lo, 0.000001)
  return { zero: map(0), map }
})
function set(n: number) {
  at.value = Math.max(0, Math.min(vals.value.length - 1, n))
}
function inspect(e: PointerEvent) {
  const box = (e.currentTarget as SVGElement).getBoundingClientRect()
  if (box.width > 0) set(Math.floor(((e.clientX - box.left) / box.width) * vals.value.length))
}
function worst() {
  set(vals.value.findIndex((r) => r.net === props.item.adverse))
}
</script>
<template>
  <section v-if="value" class="candidate-distribution" aria-label="已完成区间的历史盈亏">
    <div class="metrics">
      <span>
        盈利时均值
        <strong :class="tone(item.gain)">{{ pct(item.gain) }}</strong>
      </span>
      <span>
        未盈利均值
        <strong :class="tone(item.decline)">{{ pct(item.decline) }}</strong>
      </span>
      <span>
        净赚且跑赢
        <strong>{{ item.both }} / {{ item.n }}</strong>
      </span>
    </div>
    <div class="chart-top">
      <span>
        <ChartColumn />
        每期净盈亏
      </span>
      <button class="link" @click="worst">定位最弱一期</button>
    </div>
    <svg
      viewBox="0 0 500 110"
      preserveAspectRatio="none"
      class="pnl"
      role="slider"
      tabindex="0"
      :aria-valuenow="at + 1"
      :aria-valuemin="1"
      :aria-valuemax="item.n"
      :aria-valuetext="value.date[1] + ' 至 ' + value.date[2] + '，净盈亏 ' + pct(value.net)"
      aria-label="依次查看历史盈亏"
      @pointermove="inspect"
      @pointerdown="inspect"
      @keydown.left.prevent="set(at - 1)"
      @keydown.right.prevent="set(at + 1)"
      @keydown.home.prevent="set(0)"
      @keydown.end.prevent="set(item.n - 1)"
    >
      <line x1="0" x2="500" :y1="scale.zero" :y2="scale.zero" stroke="var(--sub)" opacity=".55" />
      <rect
        v-for="(v, i) in vals"
        :key="v.date[0]"
        :x="pos(i) - Math.min(33, 382 / item.n) / 2"
        :width="Math.min(33, 382 / item.n)"
        :y="Math.min(scale.zero, scale.map(v.net))"
        :height="Math.max(1, Math.abs(scale.zero - scale.map(v.net)))"
        :rx="item.n < 40 ? 2 : 0"
        fill="currentColor"
        :class="tone(v.net)"
        :opacity="at === i ? 1 : 0.66"
      />
      <line
        :x1="pos(at)"
        :x2="pos(at)"
        y1="0"
        y2="110"
        stroke="var(--text)"
        stroke-width="1.2"
        stroke-dasharray="3 3"
      />
      <circle :cx="pos(at)" :cy="scale.map(value.net)" r="4.5" fill="var(--text)" />
    </svg>
    <div class="range-mark">
      <span>{{ vals[0].date[1] }}</span>
      <span>{{ vals.at(-1)!.date[2] }}</span>
    </div>
    <div class="chosen">
      <button aria-label="上一个历史区间" :disabled="at <= 0" @click="set(at - 1)"><ChevronLeft /></button>
      <span>{{ value.date[1] }} 至 {{ value.date[2] }}</span>
      <button aria-label="下一个历史区间" :disabled="at === item.n - 1" @click="set(at + 1)">
        <ChevronRight />
      </button>
    </div>
    <div class="report">
      <span>
        个股
        <b :class="tone(value.net)">{{ pct(value.net) }}</b>
      </span>
      <span>
        {{ benchmark }}
        <b :class="tone(value.index)">{{ pct(value.index) }}</b>
      </span>
    </div>
    <p class="details">
      <span v-if="item.percentile != null">20 日波动分位 {{ pct(item.percentile, 0, false, false) }} ·</span>
      每段 {{ period }} 个交易日 · 往返 {{ cost }} 基点
      <br />
      仅反映个股历史波动，未按入选计划筛选
    </p>
  </section>
</template>
<style scoped>
.candidate-distribution {
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1;
}
.metrics,
.report,
.chart-top,
.range-mark,
.chosen,
.chart-top > span {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  color: var(--sub);
  font-size: 12px;
}
.metrics {
  margin-top: 1px;
}
.metrics span:nth-child(2) {
  text-align: center;
}
.metrics span:last-child {
  text-align: right;
}
.metrics strong {
  font-size: 16px;
  display: block;
  margin-top: 4px;
  font-variant-numeric: tabular-nums;
}
.metrics strong:not(.up, .down, .muted) {
  color: var(--text);
}
.chart-top {
  margin-top: 6px;
}
.chart-top > span {
  color: var(--text);
  font-weight: 600;
}
.chart-top svg {
  width: 15px;
  color: var(--accent);
}
.chart-top .link {
  font-size: 12px;
}
.pnl {
  width: 100%;
  height: 96px;
  flex: 1 0 86px;
  overflow: hidden;
  cursor: crosshair;
  touch-action: pan-y;
}
.pnl:focus-visible {
  outline: 2px solid var(--accent);
}
.range-mark {
  font-size: 11px;
  margin-top: -4px;
}
.chosen {
  gap: 5px;
  background: var(--flat);
  border-radius: 7px;
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.chosen button {
  display: grid;
  place-items: center;
  min-width: 28px;
  min-height: 28px;
  border-radius: 6px;
  color: var(--sub);
}
.chosen button:disabled {
  opacity: 0.38;
}
@media (pointer: coarse) {
  .chosen button {
    min-width: 38px;
    min-height: 38px;
  }
}
.chosen button:enabled:hover {
  background: var(--brand-faint);
  color: var(--accent);
}
.chosen svg {
  width: 16px;
}
.report {
  flex-wrap: wrap;
}
.details {
  font-size: 11px;
  line-height: 1.5;
  color: var(--sub);
  margin: 0;
}
@container preview (width<305px) {
  .chosen,
  .report,
  .metrics {
    font-size: 11px;
  }
  .metrics strong {
    font-size: 14px;
  }
}
</style>
