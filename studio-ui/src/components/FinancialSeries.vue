<script setup lang="ts">
import { computed, defineAsyncComponent, ref, shallowRef, watch } from 'vue'
import { ChartNoAxesCombined, Download, LoaderCircle } from '@lucide/vue'
import { api } from '../api'
import { axis, colors, themeChart } from '../charts'
import { csv } from '../data'
import { amount, num, pct, tone, safeLink } from '../format'
import { message } from '../state'
import FilingBook from './FilingBook.vue'
import type { Detail, Financials, ReportPoint, Num } from '../types'

const Frame = defineAsyncComponent(() => import('./ChartFrame.vue'))
const props = defineProps<{ detail: Detail }>()
const data = shallowRef<Financials>()
const issue = ref(''),
  group = ref(''),
  cursor = ref<number>(),
  span = ref(12)
const metrics = {
  sales: '营业收入',
  profit: '归母净利润',
  salesYoY: '营收同比',
  profitYoY: '净利润同比',
  roe: '净资产收益率',
  eps: '每股收益',
  cashPerShare: '每股经营现金流',
  grossMargin: '毛利率',
  netMargin: '净利率',
  debt: '资产负债率',
} as const
type Metric = keyof typeof metrics
const keys = Object.keys(metrics) as Metric[]
const field = ref<Metric>('sales')
function windowName(v: ReportPoint) {
  if (v.kind !== '累计') return v.kind
  const duration = v.start
    ? (new Date(v.period).getTime() - new Date(v.start).getTime()) / 86400000 + 1
    : undefined
  const months = duration ? Math.round(duration / 30.44) : Number(v.period.slice(5, 7))
  return v.period.slice(5, 7) + ' 月末 · ' + months + ' 个月累计'
}
function key(v: ReportPoint) {
  return windowName(v) + ' · ' + (v.ccy || '币种待核')
}
const groups = computed(() => {
  const map = new Map<string, ReportPoint[]>()
  for (const v of data.value?.periods || []) {
    const k = key(v)
    if (!map.has(k)) map.set(k, [])
    map.get(k)!.push(v)
  }
  return map
})
const rows = computed(() => groups.value.get(group.value) || [])
const available = computed(() =>
  keys.filter((k) => {
    if (!rows.value[0]?.ccy && ['sales', 'profit', 'eps', 'cashPerShare'].includes(k)) return false
    return rows.value.some((x) => x[k] != null)
  }),
)
const series = computed(() => rows.value.slice(0, span.value || undefined).reverse())
const current = computed(() => series.value[cursor.value ?? -1] || series.value.at(-1))
watch(
  () => props.detail,
  async (detail, _, onCleanup) => {
    const abort = new AbortController()
    onCleanup(() => abort.abort())
    data.value = undefined
    issue.value = ''
    group.value = ''
    span.value = 12
    try {
      const out = await api.financials(detail.market, detail.facts.symbol, abort.signal)
      if (abort.signal.aborted) return
      if (out.id !== detail.id) throw new Error('财报已更新，请重新打开个股')
      data.value = out
      const all = [...groups.value.keys()]
      group.value = all.find((k) => (groups.value.get(k)?.length || 0) > 1) || all[0] || ''
    } catch (e) {
      if (!abort.signal.aborted) issue.value = message(e)
    }
  },
  { immediate: true },
)
watch([group, span, field], () => {
  cursor.value = undefined
  if (available.value.length && !available.value.includes(field.value)) field.value = available.value[0]!
})
function show(v: Num | undefined, k = field.value) {
  if (k === 'sales' || k === 'profit') return amount(v, 2)
  if (k === 'cashPerShare' || k === 'eps') return num(v, 3)
  return pct(v, 2, true, k.endsWith('YoY'))
}
const options = computed(() => {
  const c = colors(),
    theme = themeChart(),
    k = field.value,
    list = series.value
  return {
    ...theme,
    grid: { top: 14, bottom: 30, left: 78, right: 16 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: list.map((r) => r.period),
      axisLabel: {
        ...axis().axisLabel,
        formatter: (x: string) => (list[0]?.kind === '单季' ? x.slice(2, 7) : x.slice(0, 4)),
      },
      splitLine: { show: false },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      splitNumber: 3,
      axisLabel: { ...axis().axisLabel, formatter: (v: number) => show(v, k) },
    },
    tooltip: { ...theme.tooltip, valueFormatter: (v: number) => show(v, k) },
    series: [
      {
        name: metrics[k],
        type: 'bar',
        barMaxWidth: 26,
        data: list.map((r, i) => {
          const v = r[k] ?? null
          return {
            value: v,
            itemStyle: {
              color: v != null && v < 0 ? c.down : k.endsWith('YoY') ? c.up : c.brand,
              opacity: i + 1 === list.length ? 1 : 0.72,
              borderRadius: v != null && v < 0 ? [0, 0, 3, 3] : [3, 3, 0, 0],
            },
          }
        }),
      },
    ],
  }
})
function download() {
  if (!data.value) return
  csv(
    '知衡-' + data.value.symbol + '-历期财报',
    [
      '报告期末',
      '起始日',
      '口径',
      '期间',
      '币种',
      '来源日期',
      '更新日期',
      '采集时间',
      '关联业绩公告日期',
      '关联公告链接',
      ...keys.map(
        (k) => metrics[k] + (['sales', 'profit', 'eps', 'cashPerShare'].includes(k) ? '' : '（%）'),
      ),
    ],
    data.value.periods.map((r) => [
      r.period,
      r.start,
      r.kind,
      r.periodType,
      r.ccy,
      r.published,
      r.updated,
      r.observed,
      r.resultsNotice?.day,
      r.resultsNotice?.url,
      ...keys.map((k) => r[k]),
    ]),
  )
}
</script>
<template>
  <section class="fin-series" aria-label="历期财报">
    <div class="between">
      <h3 class="title-icon">
        <ChartNoAxesCombined />
        历期财报
        <small v-if="data?.periods.length">{{ data.periods.length }} 份</small>
      </h3>
      <button v-if="data?.periods.length" class="btn sm" @click="download">
        <Download />
        导出全部
      </button>
    </div>
    <div v-if="issue" class="hint caution">{{ issue }}</div>
    <div v-else-if="!data" class="hint">
      <LoaderCircle class="spin" />
      正在读取财报
    </div>
    <div v-else-if="!rows.length" class="hint">未找到可核对的历史报告。可通过下方来源查看公司原始公告。</div>
    <template v-else>
      <div class="fin-controls rows wrap">
        <select v-model="group" aria-label="财报口径">
          <option v-for="[k, bucket] in groups" :key="k" :value="k">{{ k }}（{{ bucket.length }} 期）</option>
        </select>
        <select v-model="field" aria-label="财务指标" v-if="available.length">
          <option v-for="k in available" :key="k" :value="k">{{ metrics[k] }}</option>
        </select>
        <div class="segment compact" v-if="rows.length > 12">
          <button :class="{ on: span === 12 }" @click="span = 12">近 12 期</button>
          <button :class="{ on: !span }" @click="span = 0">全部</button>
        </div>
      </div>
      <div class="fin-plot" v-if="series.length > 1 && available.length && current">
        <div class="between">
          <div class="rows">
            <span>{{ current.period }}</span>
            <b>{{ metrics[field] }}</b>
            <strong :class="field.endsWith('YoY') ? tone(current[field]) : ''">
              {{ show(current[field]) }}
            </strong>
          </div>
          <small>{{ series.length }} 期 · 按可用报告排列</small>
        </div>
        <Frame :options="options" :label="metrics[field] + '历期对比'" @cursor="cursor = $event" />
      </div>
      <div v-else class="hint">当前口径缺少足够的可比期，保留已知数值。</div>
      <div class="fin-table">
        <table>
          <thead>
            <tr>
              <th>报告期</th>
              <th>营收</th>
              <th>营收同比</th>
              <th>归母净利</th>
              <th>净利同比</th>
              <th>ROE</th>
              <th>{{ detail.market === 'hk' ? '业绩公告' : '来源日期' }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in rows"
              :key="r.period"
              :class="{ active: r === current }"
              :title="r.updated ? '更新于 ' + r.updated : ''"
            >
              <td>{{ r.period }}</td>
              <td>{{ show(r.sales, 'sales') }}</td>
              <td :class="tone(r.salesYoY)">{{ show(r.salesYoY, 'salesYoY') }}</td>
              <td>{{ show(r.profit, 'profit') }}</td>
              <td :class="tone(r.profitYoY)">{{ show(r.profitYoY, 'profitYoY') }}</td>
              <td>{{ show(r.roe, 'roe') }}</td>
              <td>
                <a
                  v-if="r.resultsNotice"
                  class="link"
                  :href="safeLink(r.resultsNotice.url)"
                  :title="r.resultsNotice.title"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {{ r.resultsNotice.day }} ↗
                </a>
                <template v-else>
                  {{ r.published || '待核' }}{{ r.updated && r.updated !== r.published ? ' *' : '' }}
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="fin-caption">
        <template v-if="detail.market === 'hk'">
          业绩公告按代码和报告期核对。金额经交叉核对后标注人民币，未确认币种时仅比较比例。
        </template>
        <template v-else>来源日期可能晚于首次披露日。* 表示另有更新日期，详见导出。</template>
        东方财富财务指标可能经后续修订。缺值用 — 表示。
        <template v-if="!data.issuerMatched">部分记录按代码匹配，请核对更名和代码复用。</template>
        <template v-if="data.excluded">已排除 {{ data.excluded }} 份上市前或主体不符的报告。</template>
      </p>
    </template>
    <FilingBook
      v-if="data?.archive && (data.archive.matched.length || data.archive.ownership.length)"
      :book="data.archive"
      :symbol="data.symbol"
      :market="detail.market"
    />
  </section>
</template>
<style scoped>
.fin-series {
  margin-top: 19px;
  min-width: 0;
}
.fin-series h3 small {
  font-weight: 500;
  color: var(--sub);
}
.fin-controls {
  gap: 8px;
  margin: 12px 0;
}
.fin-controls select {
  font-size: 12px;
  height: 32px;
  max-width: 100%;
  min-width: 0;
  flex: 1 1 135px;
}
.fin-controls select:first-child {
  flex: 1.4 1 185px;
}
.fin-plot {
  border: 1px solid var(--edge);
  border-radius: 10px;
  padding: 12px 0 0;
  overflow: hidden;
  margin-bottom: 10px;
}
.fin-plot > .between {
  padding: 0 14px;
  font-size: 12px;
  flex-wrap: wrap;
  gap: 6px;
}
.fin-plot span {
  color: var(--sub);
}
.fin-plot strong {
  color: var(--brand);
  font-size: 16px;
}
.fin-plot .chart-frame {
  height: 175px;
}
.fin-table {
  max-height: 215px;
  border: 1px solid var(--edge);
  overflow: auto;
  border-radius: 9px;
}
.fin-table table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  white-space: nowrap;
  font-size: 11.5px;
}
.fin-table :is(th, td) {
  text-align: right;
  padding: 7px 6px;
  border-bottom: 1px solid var(--line);
}
.fin-table th {
  font-weight: 500;
  background: var(--soft);
  color: var(--sub);
  position: sticky;
  top: 0;
}
.fin-table :is(th, td):first-child {
  text-align: left;
  padding-left: 11px;
}
.fin-table :is(th, td):last-child {
  padding-right: 11px;
  color: var(--sub);
}
.fin-table .active {
  background: var(--brand-faint);
}
.fin-table tr:hover {
  background: var(--hover);
}
.fin-caption {
  font-size: 12px;
  color: var(--sub);
  margin-top: 9px;
  line-height: 1.65;
}
</style>
