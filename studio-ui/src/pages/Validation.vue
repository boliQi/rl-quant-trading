<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import {
  CalendarRange,
  ChartNoAxesCombined,
  ChevronDown,
  CircleHelp,
  Download,
  History,
  LoaderCircle,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { active, horizon, market, job, validationScope as scope } from '../state'
import { resource, csv } from '../data'
import { pct, num, names } from '../format'
import { colors, themeChart, axis } from '../charts'
import type { Metric } from '../types'
import TimingPanel from '../components/TimingPanel.vue'
import ConditionalPanel from '../components/ConditionalPanel.vue'
import ArchivePanel from '../components/ArchivePanel.vue'
import PeriodToggle from '../components/PeriodToggle.vue'
const LongHistory = defineAsyncComponent(() => import('../components/LongHistory.vue'))
const JointHistory = defineAsyncComponent(() => import('../components/JointHistory.vue'))
const OrderStudy = defineAsyncComponent(() => import('../components/OrderStudy.vue'))
const SortingStudy = defineAsyncComponent(() => import('../components/SortingStudy.vue'))
const ReportShelf = defineAsyncComponent(() => import('../components/ReportShelf.vue'))
const Chart = defineAsyncComponent(() => import('../components/ChartFrame.vue'))
const { value: studies, loading, error, retry } = resource(api.studies)
watch(job, (next, prev) => {
  if (
    next?.mode === 'replicate' &&
    !next.running &&
    prev?.running &&
    next.done.some((item) => item.market === market.value)
  )
    retry()
})
const s = computed(() => studies.value?.[horizon.value])
const test = computed(() => s.value?.test)
const key = computed(() => s.value!.selected)
const outcomes = computed(() => test.value?.metrics?.[key.value])
const diag = computed(() => active.value.plans[horizon.value].diagnostic)
const mode = ref('return')
const periods = ref(false)
const controls = computed(() => s.value?.control)
const comparisons = computed(() => {
  const c = controls.value
  return c
    ? [
        { ...c.historical, title: '当期成分' },
        { ...c.fixed, title: '期末名单回看' },
      ]
    : []
})
const seriesNames: Record<string, string> = names
function tableRows(metrics: Record<string, Metric>, index: Metric) {
  const rows = { ...metrics, index }
  return [key.value, 'index', 'rule', 'blend', 'rolling', 'momentum']
    .filter((v, i, arr) => rows[v as keyof typeof rows] && arr.indexOf(v) === i)
    .map((k) => ({ name: k, ...rows[k as keyof typeof rows] }))
}
const options = computed(() => {
  const t = test.value!
  const palette = colors()
  const rows = t.curve
  const columns = tableRows(t.metrics, t.index)
  const theme = themeChart()
  return {
    ...theme,
    tooltip: { ...theme.tooltip, valueFormatter: (v: number) => pct(v, 2, true) },
    legend: {
      left: 0,
      top: 1,
      textStyle: { color: palette.sub, fontSize: 12 },
      itemWidth: 21,
      itemHeight: 8,
      itemGap: 18,
      icon: 'roundRect',
    },
    grid: { left: 54, right: 18, top: 53, bottom: 33 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: rows.map((r) => r.day),
      boundaryGap: false,
      splitLine: { show: false },
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: string) => v.slice(0, 7),
        interval: Math.max(1, Math.ceil(rows.length / 7) - 1),
      },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      axisLabel: { ...axis().axisLabel, formatter: (v: number) => v + '%' },
    },
    series: columns.map((item, i) => {
      let peak = 1
      const line = rows.map((r) => {
        const v = r[item.name as 'rule' | 'blend' | 'rolling' | 'momentum' | 'index'] ?? 0
        peak = Math.max(peak, 1 + v)
        return +((mode.value === 'return' ? v : (1 + v) / peak - 1) * 100).toFixed(3)
      })
      return {
        type: 'line',
        symbol: 'none',
        name: item.name === 'index' ? s.value!.benchmark : seriesNames[item.name],
        data: line,
        color: [palette.brand, palette.index, palette.blue, palette.gold, '#8c79da'][i],
        z: 5 - i,
        lineStyle: { width: i === 0 ? 2.15 : 1.45, type: i === 1 ? 'dashed' : 'solid' },
        emphasis: { focus: 'series' },
      }
    }),
  }
})
function exportResults() {
  const t = test.value!
  csv(
    '量价检验段首组-' + market.value + '-' + horizon.value + '日',
    [
      '信号日',
      '开盘日',
      '期末日',
      '可选股票',
      '指数收益率',
      '规则收益率',
      '融合收益率',
      '滚动收益率',
      '动量收益率',
    ],
    t.cycles.map((v) => [
      v.signal,
      v.entry,
      v.exit,
      v.count,
      v.index,
      v.rule,
      v.blend,
      v.rolling,
      v.momentum,
    ]),
  )
}
</script>
<template>
  <div class="between wrap">
    <div class="tabs research-tabs" role="group" aria-label="验证范围">
      <button
        :class="{ on: scope === 'recent' }"
        :aria-pressed="scope === 'recent'"
        @click="scope = 'recent'"
      >
        近期验证
      </button>
      <button
        :class="{ on: scope === 'sorting' }"
        :aria-pressed="scope === 'sorting'"
        @click="scope = 'sorting'"
      >
        排序对照
      </button>
      <button :class="{ on: scope === 'long' }" :aria-pressed="scope === 'long'" @click="scope = 'long'">
        跨年代检验
      </button>
      <button :class="{ on: scope === 'joint' }" :aria-pressed="scope === 'joint'" @click="scope = 'joint'">
        双周期组合
      </button>
      <button
        :class="{ on: scope === 'orders' }"
        :aria-pressed="scope === 'orders'"
        @click="scope = 'orders'"
      >
        换手检验
      </button>
      <button :class="{ on: scope === 'shelf' }" :aria-pressed="scope === 'shelf'" @click="scope = 'shelf'">
        研究报告
      </button>
    </div>
    <PeriodToggle v-if="scope === 'long' || scope === 'sorting'" />
  </div>
  <JointHistory v-if="scope === 'joint'" />
  <SortingStudy v-else-if="scope === 'sorting'" />
  <OrderStudy v-else-if="scope === 'orders'" />
  <ReportShelf v-else-if="scope === 'shelf'" />
  <LongHistory v-else-if="scope === 'long'" />
  <template v-else>
    <section class="card card-pad study-heading">
      <div class="between wrap">
        <h2 class="title-icon">
          <History />
          量价信号验证
        </h2>
        <PeriodToggle />
      </div>
      <p>
        这项研究以历史量价排序为主。当前计划还会使用最新财报、公告、风险额度和开盘区间，实际触发情况请在「计划复盘」中查看。
      </p>
      <div class="hint caution">
        <TriangleAlert />
        <span>
          历史面板由当前股票名录和流动性筛出，存在幸存者与样本选择偏差。
          <template v-if="diag.notes.length">{{ diag.notes.join('，') }}。</template>
          开发中已查看过测试段，属于回顾性比较。
        </span>
      </div>
    </section>
    <div v-if="loading" class="empty card">
      <LoaderCircle class="spin" />
      正在读取验证结果
    </div>
    <div v-else-if="error" class="empty card">
      {{ error }}
      <button class="btn" @click="retry">重试</button>
    </div>
    <template v-else-if="s && test && outcomes">
      <section class="card card-pad">
        <header class="between wrap">
          <div>
            <h3 class="rows">
              {{ names[key] }}
              <span class="pill blue">检验段 · 首组</span>
            </h3>
            <small class="rows date-label">
              <CalendarRange />
              {{ test.start }} 至 {{ test.end }} · {{ test.periods }} 期 · 每期 {{ s.picks }} 只
            </small>
          </div>
          <div class="segment compact">
            <button :class="{ on: mode === 'return' }" @click="mode = 'return'">累计表现</button>
            <button :class="{ on: mode === 'dd' }" @click="mode = 'dd'">回撤</button>
          </div>
        </header>
        <div class="metrics">
          <div>
            <small>扣费后累计</small>
            <b>{{ pct(outcomes.return) }}</b>
          </div>
          <div>
            <small>同期{{ s.benchmark }}</small>
            <b>{{ pct(test.index.return) }}</b>
          </div>
          <div>
            <small>相差百分点</small>
            <b :class="outcomes.return >= test.index.return ? 'brand' : 'warn'">
              {{ num((outcomes.return - test.index.return) * 100, 2, true) }}
            </b>
          </div>
          <div>
            <small>最大回撤</small>
            <b>{{ pct(outcomes.drawdown) }}</b>
          </div>
          <div>
            <small>战胜基准期数占比</small>
            <b>{{ pct(outcomes.beat, 1, false, false) }}</b>
          </div>
          <div>
            <small>成本再加 20 bp</small>
            <b>{{ pct(outcomes.stressed) }}</b>
          </div>
        </div>
        <Chart :options="options" label="量价模型与基准的检验段首组曲线" />
        <p>
          区间均为信号后下一交易日开盘到第
          {{ horizon }} 日收盘，逐期连接。基准同期进出，不计相邻周期隔夜收益。可点击图例隐藏曲线。
        </p>
      </section>
      <section class="card">
        <header class="card-heading wrap">
          <h2>检验段首组对照</h2>
          <button class="btn sm" @click="exportResults">
            <Download />
            导出逐期结果
          </button>
        </header>
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>排序方法</th>
                <th>累计表现</th>
                <th>最大回撤</th>
                <th>平均单期</th>
                <th>正收益期占比</th>
                <th>最差单期</th>
                <th>平均排名 IC</th>
                <th>加压表现</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="v in tableRows(test.metrics, test.index)"
                :key="v.name"
                :class="{ selected: v.name === key }"
              >
                <td>
                  {{ v.name === 'index' ? s.benchmark : seriesNames[v.name] }}
                  <span v-if="v.name === key" class="pill positive">采用</span>
                </td>
                <td>{{ pct(v.return) }}</td>
                <td>{{ pct(v.drawdown) }}</td>
                <td>{{ pct(v.mean) }}</td>
                <td>{{ pct(v.win, 1, false, false) }}</td>
                <td>{{ pct(v.worst) }}</td>
                <td>{{ num(v.ic, 4) }}</td>
                <td>{{ pct(v.stressed) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="card-foot">
          <CircleHelp />
          可选股票等权参考 {{ pct(test.equalUniverse) }}。排名 IC 衡量信号排序和随后收益排名的相关性。
        </div>
      </section>
      <ConditionalPanel v-if="s.conditional" :study="s" />
      <TimingPanel v-if="s.timing" :study="s" />
      <ArchivePanel :study="s" />
      <section v-if="controls" class="card">
        <header class="card-heading wrap">
          <h2>历史名单复核 · 沪深 300</h2>
          <span class="pill blue">
            {{ controls.historical.start }} 至 {{ controls.historical.end }} ·
            {{ controls.historical.periods }} 期
          </span>
        </header>
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>纳入方式</th>
                <th>每期可选数量</th>
                <th>量价规则</th>
                <th>规则最大回撤</th>
                <th>20 日动量</th>
                <th>同期指数</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="v in comparisons" :key="v.title">
                <td>{{ v.title }}</td>
                <td>{{ v.minEligible }} – {{ v.maxEligible }}</td>
                <td>{{ pct(v.rule.return) }}</td>
                <td>{{ pct(v.rule.drawdown) }}</td>
                <td>{{ pct(v.momentum.return) }}</td>
                <td>{{ pct(v.index.return) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="card-foot">
          <CircleHelp />
          <span>
            单独用项目历史成分档案做对照。第一行只在当日成分内排名，第二行将
            {{ controls.through }}
            的名单固定用于过去各期。两组共用原始报价、分红送转、资金和交易成本假设。档案每天有
            {{ controls.quotedMin }} 至
            {{ controls.quotedMax }}
            只有报价的成分股，上市前与缺失时段无法补齐。此项和上方全市场测试的范围不同。
          </span>
        </div>
      </section>
      <div class="validation-notes">
        <article class="card card-pad">
          <h3 class="title-icon">
            <ChartNoAxesCombined />
            时间顺序与模型选择
          </h3>
          <p>
            在 2024 年对比量价规则、20
            日动量、滚动回归与模型融合。只在各组周期足够时，按加压后单期超额的下四分位选择方法。缺少支持时保留规则作观察。
          </p>
          <p v-if="s.rollingFit?.ready">
            滚动回归只学习已结束的交易，使用最近 {{ s.rollingFit.matured }} 个截面，半衰期
            {{ s.rollingFit.halfLife }} 日。最近标签到期日为 {{ s.rollingFit.lastLabel }}。
          </p>
          <p>
            模型融合由 65% 规则分位与 35% LightGBM 分位组成。检验段起点 {{ s.testFit.split }}。{{
              s.testFit.backend === 'lightgbm'
                ? '训练样本 ' +
                  num(s.testFit.rows, 0) +
                  ' 条，最后一个标签到期于 ' +
                  s.testFit.lastLabel +
                  '。'
                : '训练条件不足，跳过融合方法。'
            }}共 {{ s.features }} 项量价因子。
          </p>
        </article>
        <article class="card card-pad">
          <h3>成交假设与限制</h3>
          <p>
            每期使用 {{ s.picks }} 个等额名额，允许小数股，单次往返成本
            {{ s.costBps }}
            bp。遇到开盘无法买入时保持现金，不事后替换股票。模拟不含外汇兑换、交易权限及个人税负。
          </p>
          <p>
            采用方案共建仓 {{ num(outcomes.positions, 0) }} 次，未能买入
            {{ num(outcomes.missedEntries, 0) }} 次，期末无法确认卖出
            {{ num(outcomes.unresolvedExits, 0) }} 次。持有期缺少收盘价共
            {{ num(outcomes.stalePositionDays, 0) }} 个持仓日，沿用已知价格估值。
          </p>
          <p>不可确认卖出的仓位按市值结算统计，下一期重新分配，可能高估可交易性。</p>
        </article>
      </div>
      <section class="card">
        <button class="between collapsible" @click="periods = !periods">
          <h3>逐期跟踪 · {{ test.periods }} 期</h3>
          <ChevronDown :class="{ flipped: periods }" />
        </button>
        <div class="table-scroll cycle-list" v-if="periods">
          <table>
            <thead>
              <tr>
                <th>信号日</th>
                <th>开盘日</th>
                <th>期末日</th>
                <th>候选数</th>
                <th>规则</th>
                <th>融合</th>
                <th>滚动</th>
                <th>动量</th>
                <th>基准</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in test.cycles.slice().reverse()" :key="r.signal">
                <td>{{ r.signal }}</td>
                <td>{{ r.entry }}</td>
                <td>{{ r.exit }}</td>
                <td>{{ num(r.count, 0) }}</td>
                <td>{{ pct(r.rule) }}</td>
                <td>{{ pct(r.blend) }}</td>
                <td>{{ pct(r.rolling) }}</td>
                <td>{{ pct(r.momentum) }}</td>
                <td>{{ pct(r.index) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
    <div v-else class="card empty">当前没有足够的完整历史周期可供验证。</div>
  </template>
</template>
<style scoped>
@media (max-width: 650px) {
  .research-tabs.tabs {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    width: 100%;
    gap: 0;
  }
  .research-tabs.tabs button {
    font-size: 12px;
    padding-block: 10px;
    padding-inline: 0;
    min-width: 0;
    margin-inline: 0;
    letter-spacing: -0.12px;
  }
}
.study-heading .hint {
  margin-top: 13px;
}
p {
  line-height: 1.8;
  color: var(--sub);
  font-size: 13px;
  margin-top: 10px;
}
.date-label {
  margin-top: 6px;
  font-size: 12px;
}
.date-label .lucide {
  width: 15px;
  height: 15px;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  margin: 21px 0;
  gap: 12px;
}
.metrics > div {
  border-left: 1px solid var(--edge);
  padding-inline: 15px 0;
}
.metrics > div:first-child {
  padding-left: 0;
  border: 0;
}
.metrics small,
.metrics b {
  display: block;
}
.metrics b {
  font-size: clamp(18px, 1.45vw, 25px);
  letter-spacing: -0.55px;
  margin-top: 4px;
}
.validation-notes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
}
.selected td {
  color: var(--brand);
  background: var(--brand-faint);
  font-weight: 570;
}
.selected .pill {
  margin-left: 5px;
}
.collapsible {
  width: 100%;
  padding: 18px 22px;
}
.flipped {
  transform: rotate(180deg);
}
.cycle-list {
  max-height: 450px;
}
@media (max-width: 1150px) {
  .metrics {
    grid-template-columns: repeat(3, 1fr);
    gap: 16px;
  }
  .metrics > div:nth-child(4) {
    border: 0;
    padding: 0;
  }
}
@media (max-width: 740px) {
  .validation-notes {
    grid-template-columns: 1fr;
  }
  .metrics {
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
  }
  .metrics > div {
    border-left: 0;
    padding: 0;
  }
}
</style>
