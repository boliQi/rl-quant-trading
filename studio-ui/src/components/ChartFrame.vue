<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { init, use, type ECharts, type EChartsCoreOption } from 'echarts/core'
import { BarChart, CandlestickChart, LineChart } from 'echarts/charts'
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkPointComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([
  CanvasRenderer,
  LineChart,
  BarChart,
  CandlestickChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkPointComponent,
])
const props = defineProps<{ options: EChartsCoreOption; label: string }>()
const emit = defineEmits<{ cursor: [index: number | undefined]; viewport: [] }>()
const host = ref<HTMLElement>()
let chart: ECharts | undefined, observer: ResizeObserver | undefined
onMounted(() => {
  if (!host.value) return
  chart = init(host.value, undefined, { renderer: 'canvas' })
  chart.on('updateAxisPointer', (evt: unknown) => {
    const info = evt as { axesInfo?: { axisDim: string; value?: number }[] }
    emit('cursor', info.axesInfo?.find((a) => a.axisDim === 'x')?.value)
  })
  chart.on('globalout', () => emit('cursor', undefined))
  chart.on('datazoom', () => emit('viewport'))
  observer = new ResizeObserver(() => {
    chart?.resize()
    emit('viewport')
  })
  observer.observe(host.value)
  chart.setOption(props.options)
  emit('viewport')
})
watch(
  () => props.options,
  (v) => {
    chart?.setOption(v, { notMerge: true })
    emit('viewport')
  },
)
function priceBounds(left: number, right: number, top: number, fraction: number) {
  if (!chart) return
  const width = chart.getWidth() - left - right
  const height = chart.getHeight() * fraction
  if (width <= 0 || height <= 0) return
  const read = (x: number, y: number) =>
    chart!.convertFromPixel({ gridIndex: 0 }, [x, y]) as number[] | undefined
  const a = read(left + 0.001, top),
    b = read(left + width - 0.001, top + height)
  if (!a || !b || ![...a, ...b].every(Number.isFinite) || !(a[1] > b[1])) return
  return { from: Math.round(a[0]), to: Math.round(b[0]), high: a[1], low: b[1], width, height }
}
function focusBar(index: number, size: number) {
  const left = Math.max(0, Math.min(index - 40, size - 80))
  chart?.dispatchAction({ type: 'dataZoom', startValue: left, endValue: Math.min(left + 79, size - 1) })
}
defineExpose({ priceBounds, focusBar })
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>
<template><div ref="host" role="img" :aria-label="label" class="chart-frame" /></template>
<style scoped>
.chart-frame {
  height: 300px;
  width: 100%;
  min-width: 0;
  overflow: hidden;
}
</style>
