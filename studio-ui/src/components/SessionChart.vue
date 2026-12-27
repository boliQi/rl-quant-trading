<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { Download, Info, LoaderCircle, RefreshCw } from '@lucide/vue'
import { api } from '../api'
import { market, message, version } from '../state'
import { axis, colors, themeChart } from '../charts'
import { amount, dt, pct, price, tone } from '../format'
import { csv } from '../data'
import { samples } from '../session'
import type { Intraday, SessionCount } from '../types'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{ count: SessionCount; symbol: string; name: string }>()
defineEmits<{ back: [] }>()
const data = shallowRef<Intraday>()
const retry = ref(0),
  problem = ref(''),
  cursor = ref<number>()
watch(
  [market, version, () => props.symbol, () => props.count, retry],
  ([m, v, s, h], _, cleanup) => {
    data.value = undefined
    problem.value = ''
    cursor.value = undefined
    const ac = new AbortController()
    cleanup(() => ac.abort())
    if (!s || !v) return
    api
      .intraday(m, s, h, v, ac.signal)
      .then((result) => {
        if (ac.signal.aborted) return
        if (result.market !== m || result.symbol !== s || result.id !== v || result.days.length !== h)
          throw Error('行情版本已变化，请重新选择')
        data.value = result
      })
      .catch((err) => {
        if (!ac.signal.aborted) problem.value = message(err)
      })
  },
  { immediate: true },
)
const points = computed(() => (data.value ? samples(data.value) : []))
const last = computed(() => points.value.filter((v) => v.price !== null).at(-1))
const shown = computed(() =>
  cursor.value != null && !points.value[cursor.value]?.divider ? points.value[cursor.value] : last.value,
)
const change = computed(() => {
  const v = shown.value?.price,
    b = data.value?.base
  return v && b ? v / b - 1 : null
})
const options = computed(() => {
  const c = colors(),
    theme = themeChart(),
    d = data.value
  if (!d) return {}
  const all = points.value
  const distance =
    Math.max(0.002 * d.base, ...all.map((v) => (v.price === null ? 0 : Math.abs(v.price - d.base)))) * 1.075
  const line = { color: c.index, type: 'dashed' }
  const axisLabel = { color: c.sub, fontSize: 10, hideOverlap: true }
  const labels = all.map((v) => v.label)
  const cross = {
    type: 'cross',
    lineStyle: line,
    crossStyle: line,
    label: { backgroundColor: c.ink, color: c.surface, precision: 3 },
  }
  const regular = {
    ...axis(),
    type: 'value',
    min: d.base - distance,
    max: d.base + distance,
    interval: distance / 3,
    splitLine: { lineStyle: { color: c.soft, type: 'dashed' } },
    axisLabel: { ...axisLabel, formatter: (v: number) => price(v, market.value) },
    axisPointer: { label: { formatter: (x: { value: number }) => price(x.value, market.value) } },
  }
  const rows = { left: 68, right: 60, containLabel: false }
  const common = {
    ...axis(),
    type: 'category',
    data: labels,
    boundaryGap: false,
    axisTick: { show: false },
    axisLine: { show: false },
    axisPointer: {
      type: 'line',
      snap: true,
      label: { formatter: (v: { value: string }) => (v.value.startsWith('gap') ? '' : v.value) },
    },
    splitLine: { show: false },
  }
  const marks = all.flatMap((v, i) =>
    v.divider ? [{ xAxis: i, lineStyle: { type: 'solid', color: c.soft } }] : [],
  )
  return {
    ...theme,
    tooltip: { ...theme.tooltip, showContent: false, axisPointer: cross },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { ...rows, top: 9, height: '62%' },
      { ...rows, top: '72%', bottom: 25 },
    ],
    xAxis: [
      { ...common, gridIndex: 0, axisLabel: { show: false } },
      {
        ...common,
        gridIndex: 1,
        axisLabel: {
          ...axisLabel,
          hideOverlap: true,
          interval: 0,
          formatter: (_: string, i: number) => all[i]?.caption || '',
        },
      },
    ],
    yAxis: [
      regular,
      {
        ...regular,
        position: 'right',
        splitLine: { show: false },
        axisPointer: { show: false },
        axisLabel: {
          ...axisLabel,
          color: (v: number) => (Math.abs(v - d.base) < 1e-6 ? c.sub : v > d.base ? c.up : c.down),
          formatter: (v: number) => pct(Math.abs(v - d.base) < 1e-6 ? 0 : v / d.base - 1, 2),
        },
      },
      {
        ...axis(),
        gridIndex: 1,
        type: 'value',
        splitNumber: 2,
        min: 0,
        axisLabel: { ...axisLabel, formatter: (v: number) => amount(v) },
        splitLine: { lineStyle: { type: 'dashed', color: c.soft } },
      },
    ],
    series: [
      {
        name: '采样价',
        type: 'line',
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color: c.blue },
        itemStyle: { color: c.blue },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: c.blue + '38' },
              { offset: 1, color: c.blue + '03' },
            ],
          },
        },
        data: all.map((v) => v.price),
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: line,
          data: [{ yAxis: d.base }, ...marks],
        },
      },
      {
        name: '估算均价',
        type: 'line',
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.25, color: c.gold },
        itemStyle: { color: c.gold },
        data: all.map((v) => v.average),
      },
      {
        name: '成交量',
        type: 'bar',
        barMaxWidth: 7,
        xAxisIndex: 1,
        yAxisIndex: 2,
        data: all.map((v) => ({ value: v.volume, itemStyle: { color: v.up ? c.up : c.down } })),
      },
    ],
  }
})
function save() {
  const d = data.value
  if (!d) return
  csv(
    d.symbol + '-' + d.day + '-' + d.step + '分钟',
    [
      '交易日期',
      '当地时间',
      '交易时区',
      '采样价',
      '成交量（股）',
      '当日估算均价',
      '对比基准',
      '基准价格',
      '当日参考收盘',
      '采样来源',
      '采集时间',
    ],
    points.value
      .filter((x) => !x.divider)
      .map((r) => [
        r.day,
        r.time,
        d.zone,
        r.price,
        r.volume,
        r.average,
        d.baseLabel,
        d.base,
        d.days.find((day) => day.day === r.day)?.close,
        d.source,
        d.fetched,
      ]),
  )
}
</script>
<template>
  <div v-if="!data" class="minute-wait" role="status">
    <template v-if="problem">
      <Info />
      <p>{{ problem }}</p>
      <div class="rows">
        <button class="link" @click="retry++">
          <RefreshCw />
          重试
        </button>
        <button class="btn sm" @click="$emit('back')">返回 K 线</button>
      </div>
    </template>
    <template v-else>
      <LoaderCircle class="spin" />
      正在核对分时价格和交易时间…
    </template>
  </div>
  <template v-else>
    <div class="minute-data">
      <b>{{ shown?.label }}</b>
      <strong :style="{ color: colors().blue }">采样 {{ price(shown?.price, market) }}</strong>
      <b :class="tone(change)">{{ pct(change) }}</b>
      <span :style="{ color: colors().gold }" title="用各时段采样价和成交量加权，每个交易日重新计算">
        估算均价 {{ price(shown?.average, market) }}
      </span>
      <span>量 {{ amount(shown?.volume) }}</span>
      <span>
        {{ count === 5 && data.baseLabel === '前收' ? '首日前收' : data.baseLabel }}
        {{ price(data.base, market) }}
      </span>
      <span>最近收盘 {{ price(data.official, market) }}</span>
    </div>
    <div class="intraday-frame">
      <ChartFrame
        class="intraday-plot"
        :options="options"
        :label="name + (count === 1 ? '分时' : '五日') + '采样走势'"
        @cursor="cursor = $event"
      />
      <span class="minute-vol">成交量 · 股</span>
    </div>
    <footer class="minute-tools">
      <div>
        <span>
          {{ data.source }} · {{ data.zone }} · {{ data.cached ? '本机缓存' : '按需读取' }}
          {{ dt(data.fetched) }}
        </span>
        <small>
          截至 {{ data.day }}，{{ data.step }} 分钟采样。{{
            data.complete ? '缺失留空' : '有交易日未通过核对'
          }}，末笔采样与收盘价可能不同。
        </small>
      </div>
      <button class="btn sm" @click="save">
        <Download />
        导出分时
      </button>
    </footer>
  </template>
</template>
<style scoped>
.minute-wait,
.minute-data,
.minute-tools {
  display: flex;
  align-items: center;
  font-size: 12px;
  color: var(--sub);
}
.minute-wait {
  justify-content: center;
  flex-direction: column;
  gap: 11px;
  flex: 1;
  min-height: 300px;
  text-align: center;
  padding: 24px;
}
.minute-wait .rows {
  gap: 14px;
}
.minute-data {
  padding: 10px 16px 1px;
  gap: 6px 14px;
  flex-wrap: wrap;
  font-variant-numeric: tabular-nums;
}
.minute-data > b:first-child {
  color: var(--ink);
}
.intraday-frame {
  flex: 1;
  min-height: 318px;
  min-width: 0;
  position: relative;
}
.intraday-frame .intraday-plot {
  width: 100%;
  height: 100%;
  position: absolute;
  inset: 0;
}
.minute-vol {
  position: absolute;
  left: 15px;
  top: 66.5%;
  font-size: 11.5px;
  color: var(--sub);
  pointer-events: none;
}
.minute-tools {
  padding: 6px 13px;
  border-block: 1px solid var(--line);
  justify-content: space-between;
  gap: 10px;
  background: var(--flat);
  font-size: 11px;
}
.minute-tools small {
  display: block;
  margin-top: 4px;
  font-size: 11px;
}
.minute-tools .btn {
  flex-shrink: 0;
}
@media (max-width: 640px) {
  .minute-tools {
    flex-wrap: wrap;
  }
  .minute-data {
    padding-inline: 10px;
    gap: 5px 9px;
  }
}
</style>
