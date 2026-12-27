<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { Download, LoaderCircle } from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { pct, num, tone } from '../format'
import { colors, axis, themeChart } from '../charts'
import type { Market } from '../types'
import { armNames, type Arm, type PeriodStats } from '../long'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{
  market: Market
  path: string
  created: string
  first: string
  last: string
  method: Arm
  benchmark: string
  filename: string
}>()
const start = ref(props.first),
  end = ref(props.last)
const result = shallowRef<PeriodStats>()
const loading = ref(false),
  error = ref(''),
  draw = ref(false)
const metric = computed(() => result.value?.stats[props.method])
const control = computed(() => (props.method === 'hold' ? undefined : result.value?.stats.hold))
const dates = computed(() => result.value?.dates || [])
const sessions = computed(() => dates.value.length - 1)
const title = computed(() => (props.method === 'hold' ? props.benchmark : armNames[props.method]))
const changed = computed(
  () => result.value && (start.value !== result.value.start || end.value !== result.value.end),
)
let current: AbortController | undefined
async function load() {
  current?.abort()
  const target = (current = new AbortController())
  error.value = ''
  result.value = undefined
  loading.value = true
  try {
    const data = await api.period(
      props.market,
      props.path,
      props.created,
      start.value,
      end.value,
      target.signal,
    )
    if (!target.signal.aborted) result.value = data
  } catch (e) {
    if (!target.signal.aborted) error.value = e instanceof Error ? e.message : '读取失败，请重试'
  } finally {
    if (!target.signal.aborted) loading.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => current?.abort())
function setSpan(a: string, b: string) {
  start.value = a
  end.value = b
  load()
}
const quick = computed(() => {
  const presets = [{ name: '全部', a: props.first, b: props.last }]
  const yr = Number(props.last.slice(0, 4))
  for (const [name, n] of [
    ['近一年', 1],
    ['近三年', 3],
    ['近五年', 5],
  ] as const) {
    const t = new Date(props.last + 'T00:00:00Z')
    // The first return is measured from the prior close.
    t.setUTCFullYear(yr - n)
    t.setUTCDate(t.getUTCDate() + 1)
    const a = t.toISOString().slice(0, 10)
    if (a > props.first) presets.push({ name, a, b: props.last })
  }
  for (const y of [1929, 1987, 1997, 2000, 2008, 2015, 2020, 2022]) {
    const a = y + '-01-01',
      b = y + '-12-31'
    if (a > props.first && b <= props.last) presets.push({ name: String(y), a, b })
  }
  return presets
})
function exportDaily() {
  const r = result.value
  if (!r) return
  const arms = Object.keys(r.stats) as Arm[]
  csv(
    props.filename + '-逐日净值-' + r.start + '_' + r.end,
    ['估值日期', '起点', ...arms.map((k) => (props.method === 'hold' ? props.benchmark : armNames[k]))],
    r.dates.map((day, i) => [day, i === 0 ? '区间基准' : '', ...arms.map((k) => r.stats[k]?.nav[i])]),
  )
}
function shown(nav: number[]) {
  let top = 1
  return nav.map((v) => {
    top = Math.max(top, v)
    return draw.value ? v / top - 1 : v
  })
}
const chart = computed(() => {
  const c = colors(),
    theme = themeChart()
  const risk = draw.value
  const series = [
    {
      type: 'line',
      name: title.value,
      showSymbol: false,
      data: shown(metric.value?.nav || []),
      itemStyle: { color: c.brand },
      lineStyle: { width: 2, color: c.brand },
      areaStyle: { color: c.brand + '12' },
    },
  ]
  if (control.value)
    series.push({
      type: 'line',
      name: props.benchmark + ' · 持有',
      showSymbol: false,
      data: shown(control.value.nav),
      itemStyle: { color: c.gold },
      lineStyle: { width: 1.5, color: c.gold },
      areaStyle: { color: 'transparent' },
    })
  const log = !risk && Math.max(...(metric.value?.nav || []), ...(control.value?.nav || [])) > 5
  return {
    ...theme,
    tooltip: { ...theme.tooltip, valueFormatter: (n: number) => pct(risk ? n : n - 1) },
    legend: { top: 0, left: 0, itemWidth: 17, itemHeight: 8, textStyle: { fontSize: 11, color: c.sub } },
    grid: { top: 44, bottom: 32, left: 66, right: 16 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: dates.value,
      boundaryGap: false,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: string) => (sessions.value > 800 ? v.slice(0, 7) : v),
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
</script>

<template>
  <div class="interval">
    <form class="filters" @submit.prevent="load">
      <label>
        开始
        <input type="date" v-model="start" :min="first" :max="last" aria-label="区间开始" required />
      </label>
      <label>
        结束
        <input type="date" v-model="end" :min="first" :max="last" aria-label="区间结束" required />
      </label>
      <button type="submit" class="btn sm primary" :disabled="loading">计算区间</button>
      <button type="button" class="btn sm export" :disabled="!result || !!changed" @click="exportDaily">
        <Download />
        导出逐日净值
      </button>
    </form>
    <div class="shortcuts">
      <button
        v-for="p in quick"
        :key="p.name"
        :class="{ active: p.a === start && p.b === end }"
        @click="setSpan(p.a, p.b)"
      >
        {{ p.name }}
      </button>
    </div>
    <div v-if="loading" class="stage" role="status">
      <LoaderCircle class="spin" />
      正在读取逐日估值…
    </div>
    <div v-else-if="error" class="warn-box" role="alert">{{ error }}</div>
    <div v-else-if="changed" class="stage">日期已修改，点击“计算区间”查看结果。</div>
    <template v-else-if="result && metric">
      <div class="stats">
        <div>
          <span>区间涨跌</span>
          <b :class="tone(metric.net)">{{ pct(metric.net) }}</b>
          <small>{{ metric.annual == null ? '不足一年不年化' : '年化 ' + pct(metric.annual) }}</small>
        </div>
        <div v-if="control">
          <span>同期持有指数</span>
          <b :class="tone(control.net)">{{ pct(control.net) }}</b>
          <small>相差 {{ num((metric.net - control.net) * 100, 2, true) }} 个百分点</small>
        </div>
        <div>
          <span>最大回撤</span>
          <b :class="tone(metric.drawdown)">{{ pct(metric.drawdown) }}</b>
          <small>{{ metric.trough ? metric.trough + ' 见底' : '区间内无回撤' }}</small>
        </div>
        <div>
          <span>单日最低涨跌</span>
          <b :class="tone(metric.worst)">{{ pct(metric.worst) }}</b>
          <small>{{ metric.worstDay }}</small>
        </div>
        <div>
          <span>上涨天数</span>
          <b>
            {{ num(metric.positive, 0) }}
            <em>/ {{ num(sessions, 0) }}</em>
          </b>
          <small>占 {{ pct(metric.positive / sessions, 1, false, false) }}</small>
        </div>
      </div>
      <div class="between wrap summary">
        <span>{{ dates[0] }} 为起点 · 计入 {{ dates[1] }} 至 {{ dates[sessions] }} 的涨跌</span>
        <div class="segment compact">
          <button :class="{ on: !draw }" @click="draw = false">区间净值</button>
          <button :class="{ on: draw }" @click="draw = true">水下曲线</button>
        </div>
      </div>
      <ChartFrame :options="chart" :label="draw ? '逐日回撤曲线' : '区间归一净值'" />
      <div class="recovery" v-if="metric.peak">
        <strong>最大回撤</strong>
        <span>前高 {{ metric.peak }}</span>
        →
        <span>低点 {{ metric.trough }}</span>
        →
        <span v-if="metric.recovery">
          {{ metric.recovery }} 收复前高，历时 {{ num(metric.underwater, 0) }} 个交易日
        </span>
        <span v-else>区间末仍未收复前高，已过 {{ num(metric.underwater, 0) }} 个交易日</span>
      </div>
      <p>
        按交易日收盘估值，从所选首日前一个可用估值起算，最早从档案首点起算。回撤只看区间内高点。
        <template v-if="control">
          沿用首组当时的持仓与交易成本，区间起点不重新建仓。持有指数从首组首次开盘起连算。
        </template>
        <template v-else>
          仅为指数收盘价变化，不含交易成本。
          <template v-if="market === 'us' && dates[0] < '1957-03-04'">1957 年 3 月前为回溯序列。</template>
        </template>
      </p>
    </template>
  </div>
</template>

<style scoped>
.interval {
  margin-top: 16px;
  container-type: inline-size;
  min-width: 0;
}
.filters,
.shortcuts,
.filters label,
.recovery,
.stage {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  color: var(--sub);
  font-size: 12px;
}
.filters input {
  padding: 6px 9px;
  border: 1px solid var(--edge);
  background: var(--surface);
  border-radius: 7px;
  color: var(--ink);
  font: inherit;
  min-width: 0;
}
.export {
  margin-left: auto;
}
.shortcuts {
  margin: 10px 0 16px;
  gap: 4px;
}
.shortcuts button {
  font-size: 12px;
  color: var(--sub);
  padding: 5px 9px;
  border-radius: 5px;
}
.shortcuts button.active,
.shortcuts button:hover {
  color: var(--brand);
  background: var(--brand-bg);
}
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(141px, 1fr));
  gap: 1px;
  border-radius: 10px;
  border: 1px solid var(--line);
  background: var(--line);
  overflow: hidden;
}
.stats div {
  background: var(--flat);
  padding: 12px 14px;
  display: grid;
  gap: 6px;
  color: var(--sub);
  font-size: 12px;
}
.stats b {
  font-size: 18px;
  font-weight: 620;
  color: var(--ink);
}
.stats b.up {
  color: var(--up);
}
.stats b.down {
  color: var(--down);
}
.stats em,
small {
  font-style: normal;
  font-weight: 440;
  color: var(--sub);
  font-size: 11px;
}
.summary,
.recovery,
p,
.stage {
  font-size: 12px;
  line-height: 1.7;
  color: var(--sub);
  margin: 12px 0;
  gap: 8px;
}
.recovery {
  padding: 10px 12px;
  background: var(--brand-faint);
  border-radius: 8px;
}
.recovery strong {
  color: var(--brand);
}
p {
  margin-bottom: 0;
}
@container (max-width:580px) {
  .filters label {
    flex: 1 0 90%;
    justify-content: space-between;
  }
  .filters input {
    flex: 1;
  }
  .summary {
    align-items: start;
    flex-direction: column;
  }
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .stats div {
    padding: 10px;
  }
  .stats b {
    font-size: 15px;
  }
  .stats div:last-child:nth-child(odd) {
    grid-column: span 2;
  }
  .export {
    margin-left: 0;
  }
  .recovery {
    align-items: start;
  }
}
</style>
