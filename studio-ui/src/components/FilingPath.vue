<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { Download, LoaderCircle } from '@lucide/vue'
import ChartFrame from './ChartFrame.vue'
import { api } from '../api'
import { colors, themeChart, axis } from '../charts'
import { home, message } from '../state'
import { pct, num, tone, dt, price } from '../format'
import { outcomes, exportPath, type NoticePath } from '../noticePath'
import type { Market, Num } from '../types'

const props = defineProps<{ market: Market; symbol: string; number: string }>()
const report = shallowRef<NoticePath>()
const cursor = ref<number>()
const error = ref('')
const retry = ref(0)
const current = computed(() => report.value?.path[cursor.value ?? -1] || report.value?.path.at(-1))
const version = computed(() => home.value?.markets[props.market]?.id)
watch(
  [() => props.market, () => props.symbol, () => props.number, version, retry],
  async ([m, s, n, id], _, clean) => {
    const ctrl = new AbortController()
    clean(() => ctrl.abort())
    report.value = undefined
    cursor.value = undefined
    error.value = ''
    try {
      const result = await api.filingPath(m, s, n, ctrl.signal)
      if (ctrl.signal.aborted) return
      if (result.id !== id || result.number !== n || result.market !== m || result.symbol !== s)
        throw Error('行情已变化，请重新检索')
      report.value = result
    } catch (e) {
      if (!ctrl.signal.aborted) error.value = message(e)
    }
  },
  { immediate: true },
)
const spread = (n?: Num) => (n == null ? '—' : num(100 * n, 2, true) + ' 个百分点')
const options = computed(() => {
  const t = themeChart(),
    c = colors()
  const v = report.value
  if (!v) return {}
  return {
    ...t,
    grid: { left: 7, right: 8, bottom: 4, top: 9, containLabel: true },
    tooltip: { ...t.tooltip, showContent: false },
    xAxis: {
      ...axis(),
      type: 'category',
      data: v.path.map((x) => x.day),
      boundaryGap: false,
      splitLine: { show: false },
      axisLabel: { ...axis().axisLabel, formatter: (s: string) => s.slice(5) },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { ...axis().axisLabel, formatter: (n: number) => num(n * 100, 1) + '%' },
    },
    series: [
      {
        type: 'line',
        showSymbol: v.path.length < 10,
        symbol: 'circle',
        symbolSize: 5,
        connectNulls: false,
        data: v.path.map((x) => x.change),
        lineStyle: { color: c.brand, width: 2.1 },
        itemStyle: { color: c.brand },
      },
      {
        type: 'line',
        showSymbol: false,
        connectNulls: false,
        data: v.path.map((x) => x.benchmark),
        lineStyle: { color: c.index, type: 'dashed', width: 1.5 },
        itemStyle: { color: c.index },
      },
    ],
  }
})
</script>
<template>
  <section class="notice-move" aria-label="公告后价格对照">
    <div v-if="error" role="alert" class="warn">
      {{ error }}
      <button class="link" @click="retry++">重试</button>
    </div>
    <div v-else-if="!report" class="rows" role="status">
      <LoaderCircle class="spin" />
      正在对齐行情
    </div>
    <template v-else>
      <div class="between wrap">
        <b>{{ symbol }} · 公告后走势</b>
        <button class="link" @click="exportPath(report)">
          <Download />
          导出逐日数据
        </button>
      </div>
      <div class="timing">
        <span>当地展示 {{ report.local.slice(0, 16).replace('T', ' ') }} · {{ report.phase }}</span>
        <span>起点 {{ report.base }} 收盘</span>
        <span>本机采集 {{ dt(report.observed, true) }} 北京时间</span>
      </div>
      <p v-if="report.archivedLate" class="warn">
        本机在首个对照收盘之后才收录这份公告。不能据此认定当时已有提示。
      </p>
      <div class="points">
        <div v-for="p in report.periods" :key="p.n">
          <span>
            第 {{ p.n }} 日
            <time v-if="p.day">{{ p.day }}</time>
          </span>
          <template v-if="p.state === 'ok'">
            <strong :class="tone(p.change)">{{ pct(p.change) }}</strong>
            <small>超额 {{ spread(p.excess) }}</small>
          </template>
          <b v-else class="placeholder">{{ outcomes[p.state] }}</b>
        </div>
      </div>
      <template v-if="current && report.path.length > 1 && report.path[0].state === 'ok'">
        <div class="cursor-line">
          <time>{{ current.day }}</time>
          <span>收盘 {{ price(current.close, market) }}</span>
          <span>
            个股
            <b :class="tone(current.change)">{{ pct(current.change) }}</b>
          </span>
          <span>
            {{ report.benchmark }}
            <b>{{ pct(current.benchmark) }}</b>
          </span>
        </div>
        <ChartFrame
          class="reaction-chart"
          :options="options"
          label="公告后个股与基准涨跌幅"
          @cursor="cursor = $event"
        />
        <p v-if="report.path.some((x) => x.state !== 'ok')">
          缺价日期留空。发现异常跳变时暂停计算后续个股涨跌。
        </p>
      </template>
      <p v-else-if="report.path[0].state === 'base'" class="warn">
        起点没有可核实的成交，未用更早的报价代替。
      </p>
      <p v-else>行情截至 {{ report.asOf }}，公告后的第一个收盘尚未收录。</p>
      <details v-if="report.overlapCount">
        <summary>
          同一收盘区间还有 {{ report.overlapCount }} 份公告{{
            report.overlapCount > 4 ? '，列出前 4 份' : ''
          }}
        </summary>
        <p v-for="x of report.other" :key="x.number">
          {{ x.displayed.slice(0, 16).replace('T', ' ') }} 北京时间 · {{ x.title }}
        </p>
      </details>
      <p>
        以来源展示时点已完成的最后一个收盘为起点，按市场交易日比较复权涨跌。实线为个股，虚线为{{
          report.benchmark
        }}。超额为两者涨跌幅之差。日线来自{{
          report.source
        }}。区间可能包含公告前的盘中变化，无法单独归因，也不代表可成交收益。
      </p>
    </template>
  </section>
</template>
<style scoped>
.notice-move {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  padding: 14px 16px;
  background: var(--brand-faint);
  color: var(--sub);
  border: 1px solid var(--brand-edge);
  font-size: 12px;
  border-radius: 9px;
  line-height: 1.65;
  container-type: inline-size;
}
.notice-move .link {
  font-size: 12px;
}
.notice-move svg {
  width: 14px;
  height: 14px;
}
.notice-move b {
  font-weight: 580;
}
.between > b {
  color: var(--ink);
  font-size: 14px;
}
.points {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  padding: 12px;
  background: var(--surface);
  border-radius: 7px;
}
.points > div {
  display: grid;
  align-content: start;
  gap: 1px;
}
.points span {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0 6px;
}
.points time,
.points small {
  font-size: 11px;
  color: var(--sub);
}
.points strong {
  font-size: 17px;
  font-weight: 600;
}
.placeholder {
  padding-top: 6px;
  font-size: 13px;
}
.notice-move p {
  font-size: 12px;
  margin: 0;
  overflow-wrap: anywhere;
}
.timing,
.cursor-line {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 15px;
}
.timing {
  font-variant-numeric: tabular-nums;
}
.cursor-line {
  color: var(--text);
}
.cursor-line time {
  font-weight: 560;
}
.reaction-chart {
  height: 152px;
  min-width: 0;
}
summary {
  cursor: pointer;
  color: var(--brand);
}
details p {
  margin-top: 5px !important;
}
@container (max-width:590px) {
  .points {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 9px;
    gap: 10px;
  }
}
@container (max-width:310px) {
  .points strong {
    font-size: 14px;
  }
  .points small {
    font-size: 10px;
  }
}
</style>
