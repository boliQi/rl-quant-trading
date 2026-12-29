<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { pct, shortDate } from '../format'
import { legs, segments, type Profile, type Totals } from '../sessionMoves'

const props = defineProps<{ series: Profile; index: string; showIndex: boolean }>()
const active = ref<number | null>(null)
const daily = ref(false)
const area = ref<SVGSVGElement>()
const rows = computed(() => props.series.history)
const isDaily = computed(() => daily.value || !props.series.covered)
const visible = computed<(keyof Totals)[]>(() => (props.showIndex ? [...legs, 'index'] : [...legs]))
const points = computed(() => {
  const history = rows.value.map((r) => (isDaily.value ? r.daily : r.running))
  const baseline = {
    gap: 0,
    session: 0,
    total: 0,
    index: props.series.comparable === props.series.count ? 0 : null,
  }
  return isDaily.value ? [null, ...history] : [baseline, ...history]
})
const len = computed(() => rows.value.length)
const position = computed(() => active.value ?? len.value)
const focus = computed(() => rows.value[position.value - 1])
const current = computed(() => points.value[position.value])
const label = computed(
  () =>
    focus.value?.day +
    ' · ' +
    (isDaily.value ? '单日' : '截至当日') +
    ' · ' +
    (current.value
      ? visible.value.map((k) => legend(k) + ' ' + pct(current.value?.[k])).join('，')
      : focus.value?.note),
)
const W = 600,
  H = 180
const x = (i: number) => (i * W) / len.value
const bounds = computed(() => {
  const seen = points.value.flatMap((t) => visible.value.map((k) => t?.[k] ?? 0))
  const min = Math.min(-0.0001, ...seen),
    max = Math.max(0.0001, ...seen)
  const margin = Math.max((max - min) * 0.085, 0.001)
  return { hi: max + margin, lo: min - margin }
})
function y(v: number) {
  const { hi, lo } = bounds.value
  return ((hi - v) * H) / (hi - lo)
}
const grid = computed(() =>
  [0, 1, 2, 3, 4].map((i) => ({
    y: (i * H) / 4,
    v: bounds.value.hi - ((bounds.value.hi - bounds.value.lo) * i) / 4,
  })),
)
const ticks = computed(() =>
  Array.from(new Set([1, Math.round(len.value * 0.33), Math.round(len.value * 0.66), len.value])).filter(
    (i) => i >= 1,
  ),
)
const paths = computed(() =>
  visible.value.map((key) => {
    let open = false
    let d = ''
    const solo: { x: number; y: number }[] = []
    for (const [i, p] of points.value.entries()) {
      const value = p?.[key]
      if (value == null) {
        open = false
        continue
      }
      if (!open && points.value[i + 1]?.[key] == null) solo.push({ x: x(i), y: y(value) })
      d += (open ? 'L' : 'M') + x(i).toFixed(2) + ' ' + y(value).toFixed(2)
      open = true
    }
    const value = current.value?.[key]
    return { d, key, solo, at: value == null ? null : y(value) }
  }),
)
function seek(idx: number) {
  active.value = Math.max(1, Math.min(idx, len.value))
}
function move(e: PointerEvent) {
  const rect = area.value?.getBoundingClientRect()
  if (rect?.width) seek(Math.round(((e.clientX - rect.left) * len.value) / rect.width))
}
function legend(k: keyof Totals) {
  return k === 'index' ? props.index : segments[k]
}
watch(
  () => props.series,
  () => {
    active.value = null
    daily.value = false
  },
)
</script>
<template>
  <div class="leg-graph">
    <div class="graph-tools between wrap">
      <div class="rows">
        <button aria-label="上一交易日" :disabled="position === 1" @click="seek(position - 1)">
          <ChevronLeft />
        </button>
        <strong>{{ focus?.day }}</strong>
        <button aria-label="下一交易日" :disabled="position === len" @click="seek(position + 1)">
          <ChevronRight />
        </button>
      </div>
      <div class="style-toggle" role="group" aria-label="拆解走势">
        <button :aria-pressed="!isDaily" :disabled="!series.covered" @click="daily = false">累计</button>
        <button :aria-pressed="isDaily" @click="daily = true">逐日</button>
      </div>
    </div>
    <div class="legend" :class="{ three: !showIndex }">
      <div v-for="k in visible" :key="k" :class="k">
        <span>
          <i />
          {{ legend(k) }}
        </span>
        <strong>{{ pct(current?.[k]) }}</strong>
      </div>
    </div>
    <div class="plot">
      <div class="axis" aria-hidden="true">
        <span v-for="g in grid" :key="g.y" :style="{ top: (g.y * 100) / H + '%' }">
          {{ pct(g.v, 1, false, false) }}
        </span>
      </div>
      <div class="plane">
        <svg
          ref="area"
          :viewBox="'0 0 ' + W + ' ' + H"
          preserveAspectRatio="none"
          fill="none"
          role="slider"
          tabindex="0"
          aria-label="逐日查看隔夜和日内涨跌"
          :aria-valuemin="1"
          :aria-valuemax="len"
          :aria-valuenow="position"
          :aria-valuetext="label"
          @pointerdown="move"
          @pointermove="move"
          @pointerleave="$event.pointerType !== 'touch' && (active = null)"
          @pointercancel="active = null"
          @keydown.left.prevent="seek(position - 1)"
          @keydown.right.prevent="seek(position + 1)"
          @keydown.home.prevent="seek(1)"
          @keydown.end.prevent="seek(len)"
        >
          <path v-for="g in grid" :key="g.y" :d="'M0 ' + g.y + 'H' + W" class="grid" />
          <path :d="'M0 ' + y(0) + 'H' + W" class="zero" />
          <template v-for="(r, i) in rows" :key="r.day">
            <rect v-if="!r.daily" :x="x(i + 0.5)" y="0" :width="W / len" :height="H" class="absent" />
          </template>
          <g v-for="p in paths" :key="p.key" :class="p.key">
            <path v-if="p.d" :d="p.d" class="trace" />
            <circle v-for="pt in p.solo" :key="pt.x" :cx="pt.x" :cy="pt.y" r="2.2" fill="currentColor" />
          </g>
          <path :d="'M' + x(position) + ' 0V' + H" class="marker" />
        </svg>
        <template v-for="p in paths" :key="p.key">
          <i
            v-if="p.at != null"
            class="spot"
            :class="p.key"
            :style="{ top: (p.at * 100) / H + '%', left: (x(position) * 100) / W + '%' }"
          />
        </template>
        <div class="dates">
          <span v-for="t in ticks" :key="t" :style="{ left: t === 1 ? '0%' : (t * 100) / len + '%' }">
            {{ shortDate(rows[t - 1]?.day) }}
          </span>
        </div>
      </div>
    </div>
    <div class="reading">
      <span v-if="!focus?.daily" class="warn">{{ focus?.note }}，当天不计入</span>
      <template v-else>
        <span>
          {{ isDaily ? '当日' : '当日分段' }} · 隔夜 {{ pct(focus?.daily.gap) }}　日内
          {{ pct(focus?.daily.session) }}
        </span>
        <span>{{ focus?.note || '收盘至收盘 ' + pct(focus?.daily.total) }}</span>
      </template>
    </div>
  </div>
</template>
<style scoped>
.leg-graph {
  font-size: 12.5px;
  color: var(--sub);
  min-width: 0;
}
.graph-tools {
  gap: 6px;
  margin-block: 7px 14px;
}
.graph-tools .rows {
  gap: 4px;
}
.graph-tools strong {
  font-weight: 580;
  color: var(--ink);
}
.graph-tools .rows button {
  display: grid;
  place-items: center;
  border-radius: 7px;
  padding: 4px;
  background: var(--flat);
  height: 29px;
  width: 29px;
}
.graph-tools svg {
  width: 15px;
  height: 15px;
}
.style-toggle {
  display: flex;
  gap: 2px;
  background: var(--soft);
  padding: 3px;
  border-radius: 8px;
}
.style-toggle button {
  border-radius: 6px;
  font-size: 12px;
  padding: 4px 11px;
}
.style-toggle button[aria-pressed='true'] {
  background: var(--surface);
  color: var(--brand);
  font-weight: 620;
  box-shadow: var(--shadow);
}
.gap {
  color: var(--blue);
}
.session {
  color: #bb7412;
}
:root[data-theme='dark'] .session {
  color: #f5c268;
}
.total {
  color: var(--brand);
}
.index {
  color: var(--muted);
}
.legend {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}
.legend.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.legend span {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--sub);
}
.legend i {
  height: 3px;
  width: 14px;
  border-radius: 3px;
}
.gap i {
  background: var(--blue);
}
.session i {
  background: #d68a24;
}
.total i {
  background: var(--brand);
}
.index i {
  background: transparent;
  height: 0;
  border-bottom: 2px dashed var(--muted);
}
.legend strong {
  font-size: 18px;
  font-weight: 640;
  letter-spacing: -0.04em;
}
.plot {
  display: flex;
  margin-block: 20px 34px;
  height: 191px;
  gap: 7px;
  padding-right: 5px;
}
.axis {
  position: relative;
  width: 48px;
  flex-shrink: 0;
}
.axis span {
  font-size: 10.5px;
  position: absolute;
  right: 0;
  transform: translateY(-50%);
}
.plane {
  position: relative;
  flex: 1;
  min-width: 0;
}
.plane svg {
  display: block;
  width: 100%;
  height: 100%;
  touch-action: pan-y;
  cursor: crosshair;
}
.plane svg:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 4px;
}
.plane path {
  vector-effect: non-scaling-stroke;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.grid {
  stroke: var(--line);
}
.zero {
  stroke: var(--edge);
}
.absent {
  fill: var(--gold);
  opacity: 0.13;
}
.trace {
  stroke: currentColor;
  stroke-width: 1.75;
}
.total .trace {
  stroke-width: 2.35;
}
.index .trace {
  stroke-dasharray: 4 4;
  stroke-width: 1.45;
}
.marker {
  stroke: var(--sub);
  stroke-dasharray: 2 3;
  opacity: 0.68;
}
.spot {
  position: absolute;
  transform: translate(-50%, -50%);
  width: 9px;
  height: 9px;
  box-shadow: 0 0 0 1.5px var(--surface);
  background: currentColor;
  border-radius: 50%;
  pointer-events: none;
}
.dates {
  font-size: 11px;
  position: absolute;
  width: 100%;
  bottom: -7px;
}
.dates span {
  position: absolute;
  transform: translateX(-50%);
}
.dates span:first-child {
  transform: none;
}
.dates span:last-child {
  transform: translateX(-100%);
}
.reading {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 3px 10px;
  min-height: 24px;
  font-size: 12px;
}
.warn {
  color: var(--gold);
}
@media (max-width: 540px) {
  .plot {
    height: 160px;
  }
  .legend span {
    font-size: 11px;
    gap: 3px;
  }
  .legend strong {
    font-size: 15px;
  }
  .legend i {
    width: 8px;
  }
  .style-toggle button {
    padding: 4px 8px;
  }
  .axis {
    width: 38px;
  }
  .graph-tools .rows {
    gap: 2px;
  }
  .axis span {
    font-size: 10px;
  }
}
@media (max-width: 370px) {
  .legend strong {
    font-size: 13px;
  }
  .legend span {
    font-size: 10px;
  }
}
</style>
