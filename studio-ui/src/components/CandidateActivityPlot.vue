<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, RotateCcw } from '@lucide/vue'
import { basis, fundingValue, type FundingTable, type Funding } from '../candidateActivity'
import { amount, shortDate, safeLink, dt } from '../format'
import { openStock } from '../state'
const props = defineProps<{ book: FundingTable; item: Funding }>()
const meta = computed(() => basis[props.book.market])
const section = ref(1)
const count = computed(() => Math.min(meta.value.periods[section.value], props.book.days.length))
const at = ref(0)
const week = computed(() => props.book.market === 'hk')
const index = computed(() => props.item.series[at.value])
const steps = computed(() =>
  meta.value.periods
    .map((n, j) => ({ n, j }))
    .filter(({ j }) => j === 0 || props.book.days.length > meta.value.periods[j - 1]),
)
watch(
  () => props.book,
  () => {
    at.value = 0
    section.value = steps.value.length > 1 ? 1 : 0
  },
  { immediate: true },
)
watch(section, () => (at.value = Math.min(at.value, Math.max(0, count.value - 1))))
const width = 360,
  top = 10,
  height = 109
const chart = computed(() => {
  const data = props.item.series.slice(0, count.value)
  const x = (i: number) => (count.value === 1 ? width / 2 : 4 + (width - 8) * (1 - i / (count.value - 1)))
  const nums = data.flatMap((q) => (q ? [q[0]] : [])).sort((a, b) => a - b)
  const min = nums[0],
    max = nums.at(-1)!
  const y = (v: number) => top + height * (min === max ? 0.5 : (max - v) / (max - min))
  const dots = data.map((p, i) => ({ x: x(i), y: p ? y(p[0]) : null, i }))
  let line = '',
    move = true
  for (const p of dots) {
    if (p.y == null) {
      move = true
      continue
    }
    if (p.i > 0 && !props.book.adjacent[p.i - 1]) move = true
    line += (move ? 'M' : 'L') + p.x.toFixed(2) + ' ' + p.y.toFixed(2)
    move = false
  }
  const marks = dots.filter(
    (p, i) =>
      p.y != null &&
      (nums.length <= 10 ||
        ((!data[i + 1] || !props.book.adjacent[i]) && (!data[i - 1] || !props.book.adjacent[i - 1]))),
  )
  const active = dots[at.value]
  const middle = nums.length
    ? (nums[Math.floor(nums.length / 2)] + nums[Math.floor((nums.length - 1) / 2)]) / 2
    : null
  return { n: nums.length, active, line, marks, middle: middle == null ? null : y(middle), min, max }
})
const val = (x: number | undefined | null) => fundingValue(props.book.market, 0, x ?? null, 2)
const label = computed(() => props.book.days[at.value] + ' ' + (index.value ? val(index.value[0]) : '无记录'))
function select(value: number) {
  at.value = Math.max(0, Math.min(value, count.value - 1))
}
function move(event: PointerEvent) {
  if (event.type === 'pointermove' && event.pointerType === 'touch' && !event.buttons) return
  const r = (event.currentTarget as HTMLElement).querySelector('svg')?.getBoundingClientRect()
  if (!r?.width) return
  select(
    Math.round((count.value - 1) * (1 - (((event.clientX - r.left) / r.width) * width - 4) / (width - 8))),
  )
}
function open() {
  openStock(props.book.market, props.item.symbol, 'activity', undefined, props.book.days[at.value], true)
}
</script>

<template>
  <section class="funding-plot" aria-label="候选资金走势">
    <div class="between wrap flow-nav">
      <b>
        {{ meta.primary }}
        <small v-if="meta.unit !== '%'">· {{ meta.unit }}</small>
      </b>
      <div class="range" role="group" aria-label="资金回看">
        <button v-for="{ n, j } in steps" :key="n" :aria-pressed="section === j" @click="section = j">
          {{ Math.min(n, book.days.length) }} {{ week ? '周' : '日' }}
        </button>
      </div>
    </div>
    <div class="between flow-now" aria-live="polite">
      <strong :class="{ muted: !index }">{{ index ? val(index[0]) : '本期无记录' }}</strong>
      <div class="rows browse">
        <button class="icon sm" aria-label="上一份报告" :disabled="at >= count - 1" @click="select(at + 1)">
          <ChevronLeft />
        </button>
        <button class="as-of" aria-label="返回最新报告" :disabled="!at" @click="select(0)">
          {{ book.days[at] }}
          <RotateCcw v-if="at" />
        </button>
        <button class="icon sm" aria-label="下一份报告" :disabled="!at" @click="select(at - 1)">
          <ChevronRight />
        </button>
      </div>
    </div>
    <div
      class="chart-box"
      role="slider"
      tabindex="0"
      :aria-label="meta.primary + '记录'"
      :aria-valuemin="1"
      :aria-valuemax="count"
      :aria-valuenow="count - at"
      :aria-valuetext="label"
      @pointerdown="move"
      @pointermove="move"
      @keydown.left.prevent="select(at + 1)"
      @keydown.right.prevent="select(at - 1)"
      @keydown.home.prevent="select(count - 1)"
      @keydown.end.prevent="select(0)"
    >
      <svg v-if="chart.n && chart.active" viewBox="0 0 360 128" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 10 H360 M0 64 H360 M0 119 H360" class="grid" />
        <path v-if="chart.middle != null" :d="'M0 ' + chart.middle + ' H360'" class="middle" />
        <path :d="chart.line" class="curve" />
        <circle v-for="p in chart.marks" :key="p.i" :cx="p.x" :cy="p.y ?? 0" r="2" class="mark" />
        <path :d="'M' + chart.active.x + ' 0 V128'" class="cross" />
        <circle v-if="chart.active.y != null" :cx="chart.active.x" :cy="chart.active.y" r="4" class="pin" />
      </svg>
      <span v-else>所选范围内没有可核实的记录</span>
      <span v-if="chart.n" class="ticks" :class="{ constant: chart.max === chart.min }" aria-hidden="true">
        <span>{{ val(chart.max) }}</span>
        <span v-if="chart.min !== chart.max">{{ val(chart.min) }}</span>
      </span>
    </div>
    <div class="between plot-date">
      <span>{{ shortDate(book.days[count - 1]) }}</span>
      <span v-if="chart.n">{{ chart.n }} / {{ count }} 期 · 虚线为区间中位</span>
      <span>{{ shortDate(book.days[0]) }}</span>
    </div>
    <div class="readout">
      <span>
        <small>{{ meta.secondary }}</small>
        <b>{{ index ? (book.market === 'cn' && index[1] > 0 ? '+' : '') + amount(index[1], 2) : '—' }}</b>
        <small v-if="index">{{ meta.secondUnit }}</small>
      </span>
      <span v-if="meta.third">
        <small>{{ meta.third }}</small>
        <b>{{ index ? amount(index[2], 2) : '—' }}</b>
        <small v-if="index">{{ meta.secondUnit }}</small>
      </span>
      <button class="link" @click="open">
        逐期明细
        <ArrowUpRight />
      </button>
    </div>
    <div class="between cite">
      <a :href="safeLink(book.url)" target="_blank" rel="noopener noreferrer" title="查看最新一期来源">
        {{ book.source }}
        <ArrowUpRight />
      </a>
      <span :title="dt(book.fetched, true) + ' 北京时间'">{{ shortDate(book.day) }} 统计</span>
    </div>
  </section>
</template>
<style scoped>
.funding-plot {
  display: flex;
  flex-direction: column;
  font-size: 12px;
  gap: 7px;
  font-variant-numeric: tabular-nums;
  min-width: 0;
}
.flow-nav {
  gap: 7px;
}
.flow-nav b {
  font-size: 13px;
}
.range {
  display: flex;
  gap: 9px;
}
.range button {
  font-size: 12px;
  color: var(--sub);
  padding: 4px 3px;
  border-radius: 5px;
}
.range button[aria-pressed='true'] {
  color: var(--brand);
  background: var(--brand-bg);
  font-weight: 650;
}
.flow-now strong {
  font-size: 20px;
  letter-spacing: -0.25px;
}
.flow-now strong.muted {
  font-size: 13px;
  color: var(--sub);
}
.browse {
  gap: 0;
}
.browse button {
  min-height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.browse button:disabled {
  color: var(--sub);
}
.browse .as-of {
  font-size: 12px;
  color: var(--brand);
  gap: 3px;
}
.as-of svg,
.cite svg,
.readout svg {
  width: 13px;
  height: 13px;
  vertical-align: middle;
}
.chart-box {
  position: relative;
  height: clamp(110px, 34cqi, 155px);
  cursor: crosshair;
  touch-action: pan-y;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  place-items: center;
  color: var(--sub);
}
.ticks {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 4px 0 4px 6px;
  font-size: 10.5px;
  line-height: 1.2;
  text-align: right;
}
.ticks.constant {
  justify-content: center;
}
.chart-box svg {
  width: 100%;
  height: 100%;
  overflow: visible;
}
.chart-box path {
  fill: none;
  vector-effect: non-scaling-stroke;
  stroke-width: 1px;
}
.grid {
  stroke: var(--line);
}
.middle {
  stroke: var(--sub);
  opacity: 0.7;
  stroke-dasharray: 3 4;
}
.chart-box .curve {
  stroke: var(--accent);
  stroke-width: 1.8px;
  stroke-linejoin: round;
}
.mark {
  fill: var(--accent);
}
.cross {
  stroke: var(--accent);
  opacity: 0.6;
  stroke-dasharray: 2 2;
}
.pin {
  stroke: var(--accent);
  stroke-width: 2;
  fill: var(--surface);
}
.plot-date,
.cite {
  color: var(--sub);
  font-size: 11px;
  gap: 5px;
  flex-wrap: wrap;
}
.plot-date {
  margin-top: -3px;
}
.cite a {
  display: inline-flex;
  color: var(--sub);
  align-items: center;
}
.cite a:hover {
  color: var(--brand);
}
.readout {
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  padding: 8px 10px;
  flex-wrap: wrap;
}
.readout span small:first-child {
  display: block;
  font-size: 11px;
  line-height: 1.5;
}
.readout b {
  font-size: 12px;
}
.readout .link {
  font-size: 12px;
  gap: 2px;
}
@container preview (max-width:330px) {
  .range {
    gap: 4px;
  }
  .range button,
  .plot-date,
  .cite {
    font-size: 10.5px;
  }
  .flow-now strong {
    font-size: 17px;
  }
  .browse .as-of {
    font-size: 11px;
  }
  .readout {
    padding: 6px;
  }
  .readout span small {
    font-size: 10px;
  }
}
</style>
