<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, Download, History } from '@lucide/vue'
import { closingArms, type CloseArm, type ClosingStudy } from '../long'
import type { Horizon } from '../types'
import { pct, num, safeLink, tone } from '../format'
import { csv } from '../data'
import { colors, themeChart, axis } from '../charts'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{ data: ClosingStudy; horizon: Horizon }>()
const study = computed(() => props.data.study[props.horizon])
const methods = Object.keys(closingArms) as CloseArm[]
const chosen = ref<CloseArm>('equal')
const decade = ref(0)
const decades = computed(() => [...new Set(study.value.years.map((r) => Math.floor(r.year / 10) * 10))])
const years = computed(() =>
  study.value.years.filter((r) => !decade.value || Math.floor(r.year / 10) * 10 === decade.value),
)
const stats = computed(() => study.value.methods[chosen.value])
const options = computed(() => {
  const c = colors(),
    opts = themeChart()
  const arms: CloseArm[] = chosen.value === 'equal' ? ['equal'] : [chosen.value, 'equal']
  return {
    ...opts,
    grid: { left: 72, top: 40, right: 24, bottom: 30 },
    tooltip: { ...opts.tooltip, valueFormatter: (v: number) => pct(v, 2) },
    legend: { top: 0, left: 6, textStyle: { fontSize: 11, color: c.sub } },
    xAxis: {
      ...axis(),
      type: 'category',
      data: years.value.map((r) => String(r.year)),
      splitLine: { show: false },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      axisLabel: { color: c.sub, formatter: (v: number) => pct(v, 1, false, false) },
    },
    series: arms.map((k, i) => ({
      name: closingArms[k],
      type: i ? 'line' : 'bar',
      showSymbol: false,
      barMaxWidth: 26,
      lineStyle: { color: c.gold, width: 1.8 },
      itemStyle: { color: i ? c.gold : c.up },
      data: years.value.map(({ methods }) =>
        i
          ? methods[k].mean
          : {
              value: methods[k].mean,
              itemStyle: { color: methods[k].mean >= 0 ? c.up : c.down, borderRadius: [2, 2, 0, 0] },
            },
      ),
    })),
  }
})
function exportRows() {
  csv(
    '历史收盘-' + props.horizon + '日-' + (decade.value || '全部年份'),
    [
      '信号年份',
      '方法',
      '观察期数',
      '持有交易日',
      '平均收益',
      '中位数',
      '盈利比例',
      '胜过等权占比',
      '压力均值',
      '最低收益',
      '最高收益',
      '最差信号日',
      '最差入场收盘日',
      '最差退出收盘日',
      '拟买入次数',
      '未买入',
      '期末无成交价',
    ],
    years.value.flatMap((r) =>
      methods.map((k) => {
        const o = r.methods[k]
        return [
          r.year,
          closingArms[k],
          o.n,
          props.horizon,
          o.mean,
          o.median,
          o.win,
          o.beat,
          o.stress,
          o.low,
          o.high,
          o.worst,
          o.entry,
          o.end,
          o.attempts,
          o.missing,
          o.locked,
        ]
      }),
    ),
  )
}
</script>
<template>
  <div class="closing">
    <div class="stats">
      <div>
        <label>可测信号日</label>
        <b>{{ study.first.slice(0, 4) }} – {{ study.lastSignal.slice(0, 4) }}</b>
        <small>{{ study.first }} 至 {{ study.lastSignal }}</small>
      </div>
      <div>
        <label>已到期的 {{ horizon }} 日观察</label>
        <b>
          {{ num(study.n, 0) }}
          <em>组</em>
        </b>
        <small>最后到期 {{ study.last }}</small>
      </div>
      <div>
        <label>历史成分标识</label>
        <b>
          {{ num(data.symbols, 0) }}
          <em>个</em>
        </b>
        <small>每日合格数量中位数 {{ data.typical }} 只</small>
      </div>
      <div>
        <label>成分收盘价覆盖</label>
        <b>{{ pct(data.available / data.expected, 2, false, false) }}</b>
        <small>{{ num(data.expected - data.available, 0) }} 个证券日停牌或缺失</small>
      </div>
    </div>
    <div class="warn-box">
      <History />
      早期缺少完整开盘价和成交量。每个信号在下个交易日收盘尝试买入，再持有
      {{ horizon }} 个交易日。下表按单次持有期统计，窗口互相重叠，不能连续复利或换算为年化收益。
    </div>
    <div class="table-scroll">
      <table aria-label="历史成分收盘检验">
        <thead>
          <tr>
            <th>方法</th>
            <th>均值</th>
            <th>中位数</th>
            <th>盈利占比</th>
            <th>胜过等权</th>
            <th>最差一期</th>
            <th>最好一期</th>
            <th>压力均值</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(v, key) in study.methods"
            :key="key"
            @click="chosen = key"
            :class="{ on: chosen === key }"
          >
            <td>
              <button :aria-pressed="chosen === key" @click="chosen = key">{{ closingArms[key] }}</button>
            </td>
            <td :class="tone(v.mean)">{{ pct(v.mean, 3) }}</td>
            <td :class="tone(v.median)">{{ pct(v.median, 3) }}</td>
            <td>{{ pct(v.win, 1, false, false) }}</td>
            <td>{{ pct(v.beat, 1, false, false) }}</td>
            <td :class="tone(v.low)">{{ pct(v.low) }}</td>
            <td :class="tone(v.high)">{{ pct(v.high) }}</td>
            <td :class="tone(v.stress)">
              <strong>{{ pct(v.stress, 3) }}</strong>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>
      每轮按
      {{ data.cost }} 个基点估算往返成本。买不到的部分保留现金，到期缺报价按最后可见价估值。压力情形额外扣
      {{ data.extraCost }} 个基点，并将到期未退出部分按零计算。
    </p>
    <header class="between wrap">
      <h3>{{ closingArms[chosen] }} · 各信号年份的持有期均值</h3>
      <div class="rows tools">
        <select aria-label="收盘样本年代" v-model.number="decade">
          <option :value="0">全部年份</option>
          <option v-for="year in decades" :key="year" :value="year">{{ year }} – {{ year + 9 }}</option>
        </select>
        <button class="btn sm" @click="exportRows">
          <Download />
          导出收盘检验
        </button>
      </div>
    </header>
    <ChartFrame :options="options" label="历年持有期均值" />
    <p class="note">
      整个样本中最差一期为
      <strong :class="tone(stats.low)">{{ pct(stats.low) }}</strong>
      ，信号日 {{ stats.worst }}，{{ stats.entry }} 收盘进入，{{ stats.end }} 到期。共
      {{ num(stats.attempts, 0) }} 次拟买入，{{ num(stats.missing, 0) }} 次未买入，{{ num(stats.locked, 0) }}
      次到期缺价。
    </p>
    <details>
      <summary>分年明细与样本说明</summary>
      <p>
        仅选信号日的历史成分。要求此前 {{ data.window }} 个连续日收益可得、波动大于零，当日最少合格
        {{ data.minCount }} 只且占比达到
        {{ pct(data.minimum, 0, false, false) }}。等权组持有所有合格股票，动量组按过去 63
        日涨幅最高、低波动组按同期日收益标准差最低、反转组按过去 5 日跌幅最大各取
        {{ data.positions }} 只。跨期复权数据可能修订，未完整模拟交易冲击、退市和并购对价。
      </p>
      <a :href="safeLink(data.source)" target="_blank" rel="noopener noreferrer" class="link">
        查看历史成分与收盘价档案
        <ArrowUpRight />
      </a>
      <div class="table-scroll annual">
        <table aria-label="分年收盘观察">
          <thead>
            <tr>
              <th>年份</th>
              <th>观察期</th>
              <th v-for="k in methods" :key="k">{{ closingArms[k] }}</th>
              <th>所选最差</th>
              <th>期末缺价次数</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in [...years].reverse()" :key="r.year">
              <td>{{ r.year }}</td>
              <td>{{ r.methods[chosen].n }}</td>
              <td v-for="k in methods" :key="k" :class="tone(r.methods[k].mean)">
                {{ pct(r.methods[k].mean) }}
              </td>
              <td :class="tone(r.methods[chosen].low)">{{ pct(r.methods[chosen].low) }}</td>
              <td>{{ num(r.methods[chosen].locked, 0) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
<style scoped>
.closing {
  min-width: 0;
  padding: 0 22px 12px;
}
.warn-box {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 14px;
  margin-bottom: 16px;
  color: var(--gold);
  background: var(--gold-bg);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.75;
}
.warn-box svg {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 0 0 15px;
}
.stats > div {
  padding: 12px 15px;
  border: 1px solid var(--line);
  background: var(--flat);
  border-radius: 8px;
  min-width: 0;
}
.stats b,
.stats small,
.stats label {
  display: block;
}
.stats b {
  font-size: clamp(19px, 1.55vw, 27px);
  margin-block: 4px;
}
.stats em,
.stats label,
small,
p,
.note {
  font-size: 12px;
  font-style: normal;
  color: var(--sub);
}
p {
  line-height: 1.8;
  margin: 10px 0;
}
header {
  padding-block: 16px 10px;
  border-top: 1px solid var(--line);
  margin-top: 16px;
  gap: 10px;
}
header h3 {
  font-size: 15px;
}
.tools {
  gap: 8px;
}
.tools select {
  font-size: 12px;
  min-height: 31px;
  padding-block: 4px;
}
.closing .table-scroll {
  margin: 12px 0;
  border: 1px solid var(--line);
  border-radius: 9px;
}
table {
  white-space: nowrap;
  font-size: 13px;
}
th,
td {
  padding: 10px 14px;
}
tbody tr:has(button) {
  cursor: pointer;
}
tr.on td {
  background: var(--soft);
}
td button {
  border: 0;
  padding: 3px 0;
  background: none;
  color: inherit;
  font-weight: 600;
}
td button[aria-pressed='true'],
.closing summary {
  color: var(--brand);
  font-weight: 650;
}
.closing summary {
  cursor: pointer;
  font-size: 13px;
  margin-block: 16px;
}
.annual {
  max-height: 340px;
}
.annual th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--flat);
}
.link svg {
  width: 13px;
  height: 13px;
  vertical-align: middle;
}
@media (max-width: 1090px) {
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 465px) {
  .closing {
    padding-inline: 14px;
  }
  .stats {
    grid-template-columns: 1fr;
  }
}
</style>
