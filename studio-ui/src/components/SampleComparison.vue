<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { ArrowLeftRight, ChevronDown, Download, LoaderCircle } from '@lucide/vue'
import { api } from '../api'
import {
  armNames,
  pairedSamples,
  universeNames,
  type Arm,
  type LongReport,
  type PairedSamples,
  type Universe,
} from '../long'
import type { Market, Horizon } from '../types'
import { message } from '../state'
import { axis, colors, themeChart } from '../charts'
import { num, pct, tone } from '../format'
import { csv } from '../data'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{ market: Market; h: Horizon; report: LongReport; view: Universe; method: Arm }>()
const names = computed(() => pairedSamples[props.market])
const studies = computed(() => names.value.map((k) => props.report.cohorts[k]?.study[props.h]))
const valid = computed(
  () =>
    names.value.includes(props.view) &&
    names.value.every(
      (k, i) => props.report.dailyPaths?.includes(k + '_' + props.h) && studies.value[i]?.stats[props.method],
    ),
)
const rows = computed(() =>
  studies.value.map((s, i) => ({
    name: universeNames[names.value[i]],
    start: s?.start,
    end: s?.end,
    annual: s?.stats[props.method]?.offsets.annual?.median,
    pressure: s?.stats[props.method]?.offsets.hardAnnual?.median,
    hold: s?.stats.hold?.offsets.annual?.median,
    cover: s?.coverage?.median,
  })),
)
const note = computed(
  () =>
    ({
      cn: '两份样本都从当期成交股出发，第二份补充可核对的退市股。仍有退市样本缺失。',
      hk: '两份样本都使用上年末还原名单，第二份补入四只旧股。年内调入调出和部分回收金额无法还原。',
      us: '增强档案按历史证券标识核对旧代码并补充行情。复权口径、成分区间和证券范围可能不同。',
    })[props.market],
)
const open = ref(false),
  loading = ref(false),
  error = ref(''),
  draw = ref(false)
const sample = shallowRef<PairedSamples>()
const from = ref(''),
  to = ref('')
const maxDay = computed(() => studies.value.map((s) => s?.end || '').sort()[0])
const minDay = computed(() =>
  studies.value
    .map((s) => s?.start || '')
    .sort()
    .at(-1),
)
const saved = ref('')
const key = computed(() => from.value + '/' + to.value)
let current: AbortController | undefined
async function load() {
  current?.abort()
  const task = (current = new AbortController())
  loading.value = true
  sample.value = undefined
  error.value = ''
  const requested = key.value
  try {
    const result = await api.samples(
      props.market,
      props.h,
      props.method,
      props.report.created,
      from.value,
      to.value,
      task.signal,
    )
    if (task.signal.aborted) return
    if (result.names.some((v, i) => v !== names.value[i])) throw new Error('样本已改变，请重新加载历史报告')
    sample.value = result
    saved.value = requested
  } catch (e) {
    if (!task.signal.aborted) error.value = message(e)
  } finally {
    if (!task.signal.aborted) loading.value = false
  }
}
watch([open, () => props.method], () => {
  if (open.value && valid.value) load()
  else current?.abort()
})
onBeforeUnmount(() => current?.abort())
function full() {
  from.value = ''
  to.value = ''
  load()
}
const caption = computed(() => [...rows.value.map((r) => r.name), '持有指数'])
const palette = computed(() => [colors().blue, colors().brand, colors().gold])
const options = computed(() => {
  const metric = sample.value
  const c = colors(),
    theme = themeChart()
  const risk = draw.value
  const series = metric?.stats.map((r, i) => {
    let peak = 1
    return {
      type: 'line',
      name: caption.value[i],
      showSymbol: false,
      itemStyle: { color: palette.value[i] },
      lineStyle: { width: i === 1 ? 2 : 1.45, color: palette.value[i], type: i === 2 ? 'dashed' : 'solid' },
      data: r.nav.map((v) => {
        peak = Math.max(peak, v)
        return risk ? v / peak - 1 : v
      }),
    }
  })
  const log = !risk && metric?.stats.some((r) => r.nav.some((v) => v >= 5))
  return {
    ...theme,
    tooltip: { ...theme.tooltip, valueFormatter: (n: number) => pct(risk ? n : n - 1) },
    legend: {
      type: 'scroll',
      top: 1,
      left: 2,
      right: 8,
      itemWidth: 15,
      itemHeight: 8,
      textStyle: { color: c.sub, fontSize: 11 },
    },
    grid: { left: 60, right: 10, top: 43, bottom: 30 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: metric?.dates,
      boundaryGap: false,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: string) => ((metric?.dates.length || 0) > 700 ? v.slice(0, 7) : v),
      },
    },
    yAxis: {
      ...axis(),
      type: log ? 'log' : 'value',
      scale: true,
      max: risk ? 0 : undefined,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: number) => (risk ? pct(v, 1) : num(v, v < 0.1 ? 3 : v < 10 ? 2 : 1) + '×'),
      },
    },
    series,
  }
})
function download() {
  const result = sample.value
  if (!result || key.value !== saved.value) return
  csv(
    [
      '知衡',
      props.market,
      props.h + '日',
      armNames[props.method],
      '首组同日对照',
      result.dates[0],
      result.dates.at(-1),
    ].join('-'),
    ['收盘日', ...caption.value.map((v) => v + ' · 净值')],
    result.dates.map((day, i) => [day, ...result.stats.map((v) => v.nav[i])]),
  )
}
</script>
<template>
  <section v-if="valid" class="card pair-view" aria-label="样本差异">
    <button class="expand" @click="open = !open" :aria-expanded="open">
      <span class="rows">
        <ArrowLeftRight class="brand" />
        <b>样本对照</b>
        <small>{{ armNames[method] }} · 年化中位数</small>
      </span>
      <span class="values">
        <span v-for="(r, i) in rows" :key="r.name">
          <i :style="{ background: palette[i] }" />
          {{ r.name }}
          <b :class="tone(r.annual)">{{ pct(r.annual) }}</b>
        </span>
      </span>
      <span class="rows brand">
        {{ open ? '收起' : '同区间比较' }}
        <ChevronDown :class="{ flipped: open }" />
      </span>
    </button>
    <div class="body" v-if="open">
      <p>{{ note }} 标题数字取各自全部起点的年化中位数，日期可能不同。</p>
      <div class="table-scroll">
        <table aria-label="样本全部起点对照">
          <thead>
            <tr>
              <th>样本</th>
              <th>首组期间</th>
              <th>覆盖中位数</th>
              <th>年化中位数</th>
              <th>压力年化</th>
              <th>持有指数</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.name">
              <td>{{ r.name }}</td>
              <td>{{ r.start }} – {{ r.end }}</td>
              <td>{{ r.cover == null ? '无完整分母' : pct(r.cover, 1, false, false) }}</td>
              <td>{{ pct(r.annual) }}</td>
              <td :class="tone(r.pressure)">{{ pct(r.pressure) }}</td>
              <td>{{ pct(r.hold) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="between wrap group">
        <h3>首组同日对照</h3>
        <form class="rows wrap" @submit.prevent="load">
          <label>
            从
            <input type="date" aria-label="样本开始" v-model="from" :min="minDay" :max="maxDay" />
          </label>
          <label>
            至
            <input type="date" aria-label="样本结束" v-model="to" :min="minDay" :max="maxDay" />
          </label>
          <button class="btn sm" :disabled="loading">应用日期</button>
          <button class="btn sm" type="button" @click="full">完整交集</button>
        </form>
      </div>
      <div role="status" v-if="loading" class="rows">
        <LoaderCircle class="spin" />
        核对两个样本的交易日和指数…
      </div>
      <div role="alert" v-else-if="error" class="warn">{{ error }}</div>
      <template v-else-if="sample && saved === key">
        <div class="between wrap controls">
          <small>
            {{ sample.dates[0] }} – {{ sample.dates.at(-1) }} · {{ num(sample.dates.length, 0) }} 个共同收盘日
          </small>
          <div class="rows wrap">
            <div class="segment compact">
              <button :class="{ on: !draw }" @click="draw = false">同日起算净值</button>
              <button :class="{ on: draw }" @click="draw = true">同区间回撤</button>
            </div>
            <button class="btn sm" @click="download">
              <Download />
              导出同日净值
            </button>
          </div>
        </div>
        <ChartFrame :options="options" :label="draw ? '样本同日回撤' : '样本同日净值'" />
        <div class="table-scroll">
          <table aria-label="样本相同日期表现">
            <thead>
              <tr>
                <th>首组</th>
                <th>区间涨跌</th>
                <th>年化</th>
                <th>最大回撤</th>
                <th>最低单日收益</th>
                <th>收复前高</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in sample.stats" :key="caption[i]">
                <td>
                  <i :style="{ background: palette[i] }" />
                  {{ caption[i] }}
                </td>
                <td :class="tone(r.net)">{{ pct(r.net) }}</td>
                <td>{{ r.annual == null ? '不足一年' : pct(r.annual) }}</td>
                <td class="down">{{ pct(r.drawdown) }}</td>
                <td>{{ pct(r.worst) }}</td>
                <td>{{ r.recovery || (r.peak ? '尚未收复' : '无回撤') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p>
          取起始日当天或其后首个共同收盘，把两份首组净值都调为
          1。沿用已有持仓与换仓日期，区间内不重新训练。两组原始调仓日可能不同，差异不能全部归因于增补的股票。
        </p>
      </template>
      <p v-else>日期已修改，应用后重新计算。</p>
    </div>
  </section>
</template>
<style scoped>
.pair-view {
  margin-top: 16px;
  container-type: inline-size;
  min-width: 0;
}
.expand,
.values,
.values > span {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.expand {
  gap: 12px 20px;
  width: 100%;
  padding: 15px 20px;
  text-align: left;
  justify-content: space-between;
  color: var(--ink);
}
.expand[aria-expanded='true'] {
  border-bottom: 1px solid var(--line);
}
.expand .rows:first-child {
  flex-wrap: wrap;
}
.expand .rows:last-child {
  font-size: 12px;
}
.expand svg {
  width: 16px;
  height: 16px;
}
.flipped {
  transform: rotate(180deg);
}
.values {
  gap: 10px 28px;
  color: var(--sub);
  font-size: 12px;
}
.values > span {
  gap: 6px;
}
.values b {
  font-size: 15px;
}
i {
  display: inline-block;
  width: 10px;
  height: 3px;
  vertical-align: middle;
  border-radius: 3px;
}
td i {
  margin-right: 8px;
}
.body {
  padding: 4px 20px 12px;
  font-size: 12px;
}
p {
  margin: 10px 0;
  color: var(--sub);
  line-height: 1.7;
}
.group {
  margin: 22px 0 12px;
  gap: 10px;
}
.controls {
  gap: 8px;
  margin-bottom: 8px;
}
input {
  height: 30px;
  font-size: 12px;
}
label {
  display: flex;
  gap: 6px;
  align-items: center;
}
.table-scroll table {
  white-space: nowrap;
  font-size: 12px;
}
td,
th {
  text-align: right;
}
td:first-child,
th:first-child {
  text-align: left;
}
@container (max-width:760px) {
  .expand {
    padding: 12px;
    gap: 10px;
  }
  .values {
    width: 100%;
    order: 3;
    gap: 6px 15px;
  }
  .body {
    padding: 2px 12px 12px;
  }
}
</style>
