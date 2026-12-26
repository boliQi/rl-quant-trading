<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import type { Bar, Market } from '../types'
import { price, shortDate } from '../format'

const props = defineProps<{ values: Bar[]; m: Market; days: number }>()
const gradient = 'stock' + useId().replace(/[^a-z0-9]/gi, '')
const cursor = ref<number | null>(null)
const area = ref<SVGSVGElement>()
const bars = computed(() => props.values.slice(-props.days))
const path = computed(() => {
  const v = bars.value
  const min = Math.min(...v.map((r) => r[4])),
    max = Math.max(...v.map((r) => r[4]))
  const points = v.map((r, i) => ({
    x: (i / Math.max(1, v.length - 1)) * 300,
    y: 93 - (80 * (r[4] - min)) / (max - min || 1),
    r,
  }))
  const series = points.map((p) => p.x.toFixed(2) + ',' + p.y.toFixed(2)).join(' ')
  return { min, max, points, series }
})
const point = computed(() => path.value.points[cursor.value ?? -1])
watch(bars, () => (cursor.value = null))
function move(e: PointerEvent) {
  const rect = area.value!.getBoundingClientRect()
  const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  cursor.value = Math.round((bars.value.length - 1) * pos)
}
</script>
<template>
  <div class="mini-chart" v-if="bars.length > 1">
    <div class="mini-labels">
      <span>{{ price(path.max, m) }}</span>
      <span>{{ price(path.min, m) }}</span>
    </div>
    <div class="line-area">
      <svg
        ref="area"
        viewBox="0 0 300 106"
        fill="none"
        preserveAspectRatio="none"
        @pointermove="move"
        @pointerleave="cursor = null"
        aria-label="前复权收盘走势图"
        role="img"
      >
        <defs>
          <linearGradient :id="gradient" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stop-color="currentColor" stop-opacity=".21" />
            <stop offset="100%" stop-color="currentColor" stop-opacity=".01" />
          </linearGradient>
        </defs>
        <line
          v-for="y in [13, 53, 93]"
          :key="y"
          :y1="y"
          :y2="y"
          x1="0"
          x2="300"
          stroke="var(--edge)"
          stroke-dasharray="3,4"
          vector-effect="non-scaling-stroke"
        />
        <polygon :points="'0,106 ' + path.series + ' 300,106'" :fill="'url(#' + gradient + ')'" />
        <polyline
          :points="path.series"
          stroke="currentColor"
          stroke-width="2"
          stroke-linejoin="round"
          stroke-linecap="round"
          vector-effect="non-scaling-stroke"
        />
        <line
          v-if="point"
          :x1="point.x"
          :x2="point.x"
          y1="0"
          y2="106"
          stroke="var(--sub)"
          stroke-dasharray="3,3"
          vector-effect="non-scaling-stroke"
        />
      </svg>
      <i v-if="point" class="locator" :style="{ left: point.x / 3 + '%', top: point.y / 1.06 + '%' }"></i>
      <div
        v-if="point"
        class="chart-tip"
        :style="{ left: Math.min(69, Math.max(1, point.x / 3 - 14)) + '%' }"
      >
        {{ shortDate(point.r[0]) }} · {{ price(point.r[4], m) }}
      </div>
      <div class="mini-dates">
        <span v-for="i in [0, 0.5, 1]" :key="i">
          {{ shortDate(bars[Math.round((bars.length - 1) * i)][0]) }}
        </span>
      </div>
    </div>
  </div>
</template>
<style scoped>
.mini-chart {
  position: relative;
  display: flex;
  gap: 10px;
  color: var(--brand);
  align-items: stretch;
  min-height: 116px;
  padding: 3px 0 20px;
}
.mini-labels,
.mini-dates {
  font-size: 10.5px;
  color: var(--muted);
  display: flex;
  justify-content: space-between;
  user-select: none;
}
.mini-labels {
  flex-direction: column;
  line-height: 16px;
  padding-block: 5px;
  text-align: right;
  min-width: 32px;
}
.line-area {
  flex: 1;
  position: relative;
}
svg {
  width: 100%;
  height: 100%;
  position: absolute;
  inset: 0;
  cursor: crosshair;
  overflow: visible;
}
.mini-dates {
  position: absolute;
  bottom: -20px;
  left: 0;
  right: 0;
}
.locator {
  position: absolute;
  width: 9px;
  height: 9px;
  border: 2px solid var(--surface);
  background: var(--brand);
  transform: translate(-50%, -50%);
  border-radius: 100%;
  pointer-events: none;
  box-shadow: 0 0 0 3px var(--brand-edge);
}
.chart-tip {
  position: absolute;
  pointer-events: none;
  padding: 4px 7px;
  border-radius: 5px;
  background: #172e3e;
  color: white;
  font-size: 11px;
  line-height: 17px;
  top: -17px;
  white-space: nowrap;
}
</style>
