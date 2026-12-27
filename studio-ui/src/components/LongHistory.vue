<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Activity,
  ChartNoAxesCombined,
  ChevronRight,
  Download,
  Info,
  LoaderCircle,
  Scale,
  ShieldAlert,
} from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { active, market, horizon } from '../state'
import { dt, num, pct, tone } from '../format'
import { colors, themeChart, axis } from '../charts'
import { armNames, universeNames, type Arm, type Universe } from '../long'
import ChartFrame from './ChartFrame.vue'
import CloseComparison from './CloseComparison.vue'
import IndexPolicy from './IndexPolicy.vue'
import EntryComparison from './EntryComparison.vue'
import StudyPeriod from './StudyPeriod.vue'
import SampleComparison from './SampleComparison.vue'
const { value, loading, error, retry } = resource(api.longStudy)
const report = computed(() => value.value?.report)
const view = ref<Universe | 'index'>('members')
const closeView = ref(false)
function changeView(k: Universe | 'index') {
  closeView.value = false
  view.value = k
}
const choices = (Object.keys(armNames) as Arm[]).filter((k) => k !== 'index' && k !== 'hold')
const focus = ref<Exclude<Arm, 'index' | 'hold'>>('rule'),
  decade = ref(0),
  measure = ref<'growth' | 'annual'>('growth')
const scopes = computed(() =>
  (Object.keys(universeNames) as Universe[]).filter((k) => report.value?.cohorts[k]),
)
const liveMethod = computed(() => active.value.plans[horizon.value]?.history?.method)
watch(scopes, (v) => {
  changeView(v[0] || 'index')
  focus.value = liveMethod.value || 'rule'
})
watch([view, horizon], () => {
  decade.value = 0
  if (view.value === 'members' && liveMethod.value) focus.value = liveMethod.value
})
const cohort = computed(() => (view.value === 'index' ? null : report.value?.cohorts[view.value]))
const test = computed(() => cohort.value?.study[horizon.value])
const path = computed(() => (view.value === 'index' ? 'index' : view.value + '_' + horizon.value))
const hasPath = computed(() => report.value?.dailyPaths?.includes(path.value))
const custom = ref(false)
function chartView(v: 'growth' | 'annual') {
  measure.value = v
  custom.value = false
}
watch([market, view, closeView], () => {
  custom.value = false
})
const methods = computed(() => choices.filter((k) => test.value?.stats[k]))
watch(methods, (available) => {
  if (!available.includes(focus.value)) focus.value = 'rule'
})
const finance = computed(() => test.value?.finance)
const pp = (v?: number) => (v == null ? '—' : num(v * 100, 2, true) + ' 个百分点')
function exportFinance() {
  const data = finance.value
  if (!data?.phases.length) return
  csv(
    filename.value + '-财报对照',
    [
      '起点偏移',
      '信号起始',
      '到期',
      '总周期',
      '有信号周期',
      '量价年化',
      '加财报年化',
      '年化变化',
      '量价压力年化',
      '加财报压力年化',
      '量价最大回撤',
      '加财报最大回撤',
    ],
    data.phases.map((o) => [
      o.offset,
      o.start,
      o.end,
      o.cycles,
      o.active,
      o.rule,
      o.reports,
      o.change,
      o.ruleStress,
      o.reportsStress,
      o.ruleDrawdown,
      o.reportsDrawdown,
    ]),
  )
}
const refs = computed((): ('hold' | 'index')[] => (test.value?.stats.hold ? ['index', 'hold'] : ['index']))
const arms = computed(() => [...methods.value, ...refs.value])
const metric = computed(() => test.value?.stats[focus.value])
const index = computed(() => report.value?.index)
const policy = computed(() => index.value?.policy?.[horizon.value])
const distribution = computed(() => index.value?.windows[horizon.value])
const years = computed(() => test.value?.years || index.value?.years || [])
const decades = computed(() =>
  Array.from(new Set(years.value.map((v) => Math.floor(v.year / 10) * 10))).reverse(),
)
const shown = (year: number) => !decade.value || Math.floor(year / 10) * 10 === decade.value
const byYear = computed(() => test.value?.years.filter((r) => shown(r.year)) || [])
const indexYears = computed(() => index.value?.years.filter((r) => shown(r.year)) || [])
const filename = computed(
  () =>
    active.value.name +
    '-' +
    (view.value === 'index' ? index.value?.name : universeNames[view.value]) +
    '-' +
    horizon.value +
    '日',
)
function yearlyCsv() {
  if (view.value === 'index')
    csv(
      filename.value + '-年度背景',
      [
        '年份',
        '起',
        '止',
        '观察日',
        '指数年度涨跌',
        '年内最大回撤',
        '窗口数',
        '正收益比例',
        '区间中位数',
        '最差区间',
        '最好区间',
      ],
      indexYears.value.map((r) => {
        const d = r.windows[horizon.value]
        return [r.year, r.start, r.end, r.n, r.net, r.drawdown, d?.n, d?.win, d?.median, d?.low, d?.high]
      }),
    )
  else
    csv(
      filename.value + '-年度',
      [
        '年份',
        '从',
        '至',
        '交易日',
        ...arms.value.map((k) => armNames[k]),
        ...arms.value.map((k) => armNames[k] + '年内最大回撤'),
      ],
      byYear.value.map((r) => [
        r.year,
        r.from,
        r.through,
        r.days,
        ...arms.value.map((k) => r[k].net),
        ...arms.value.map((k) => r[k].drawdown),
      ]),
    )
}
function exportCycles() {
  if (!test.value) return
  csv(
    filename.value + '-首组分期',
    [
      '信号日',
      '开仓日',
      '计划到期日',
      '可选数',
      '规则仓位上限',
      '融合波动控制上限',
      ...arms.value.map((k) => armNames[k]),
    ],
    test.value.trades.map((r) => [
      r.signal,
      r.entry,
      r.end,
      r.eligible,
      r.guardWeight,
      r.budgetWeight,
      ...arms.value.map((k) => r[k]),
    ]),
  )
}
const line = computed(() => {
  const c = colors(),
    d = test.value
  const annual = measure.value === 'annual' || !d
  const opts = themeChart()
  const compare = !!d
  const days = d
    ? annual
      ? d.years.map((r) => String(r.year))
      : d.curve.map((r) => r.day)
    : index.value?.years.map((r) => String(r.year))
  function series(k: Arm, name: string, color: string, ref: boolean) {
    const values = d
      ? annual
        ? d.years.map((r) => r[k].net)
        : d.curve.map((r) => r[k])
      : index.value?.years.map((r) => r.net) || []
    if (annual)
      return {
        type: 'bar',
        name,
        data: values.map((v) => ({
          value: v,
          itemStyle: { color: compare ? color : (v || 0) > 0 ? c.up : c.down, borderRadius: [2, 2, 0, 0] },
        })),
        barMaxWidth: 22,
      }
    return {
      type: 'line',
      name,
      data: values.map((v) => (v == null ? null : v + 1)),
      showSymbol: false,
      smooth: false,
      lineStyle: { width: ref ? 1.6 : 2.25, type: ref ? 'dashed' : 'solid' },
      itemStyle: { color },
      areaStyle: ref ? undefined : { color: color + '0f' },
    }
  }
  const benchmark = cohort.value?.meta.name || index.value?.name || '指数'
  return {
    ...opts,
    legend: {
      show: compare,
      top: 0,
      left: 16,
      itemHeight: 9,
      itemWidth: 17,
      textStyle: { fontSize: 11, color: c.sub },
    },
    tooltip: { ...opts.tooltip, valueFormatter: (v: number) => pct(annual ? v : v - 1) },
    grid: { top: compare ? 34 : 12, right: 24, bottom: 30, left: 75 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: days,
      boundaryGap: annual,
      splitLine: { show: false },
      axisLabel: { ...axis().axisLabel, formatter: (v: string) => v.slice(0, 4) },
    },
    yAxis: {
      ...axis(),
      type: annual ? 'value' : 'log',
      logBase: 2,
      splitNumber: 5,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: number) =>
          annual ? pct(v, 0, false, false) : num(v, v < 1 ? 2 : v >= 100 ? 0 : 1) + ' 倍',
      },
    },
    series: [
      ...(compare ? [series(focus.value, armNames[focus.value], c.brand, false)] : []),
      series('index', compare ? benchmark + ' · 同期进出' : benchmark, c.index, true),
      ...(d?.stats.hold ? [series('hold', benchmark + ' · 持有', c.gold, true)] : []),
    ],
  }
})
const warnings = computed(() => {
  const meta = cohort.value?.meta
  if (!meta) return ''
  if (meta.independent)
    return '按单独的标普历史成分标识区分退市和再使用的代码。收盘数据无法证明开盘成交，缺开高低收或成交量的日期不交易。退市换股和现金结算仍不完整。'
  if (meta.legacy)
    return (
      '用公开变更记录复原 2000 至 2013 年末名单，各自固定用于下一年，不追踪年中调整。' +
      (meta.legacy.extra
        ? '另加恒生银行、和记黄埔、利丰和百丽国际的旧行情。'
        : '此组只用现有名录中可核对的旧行情。') +
      '截至 2014 年末，仍缺 ' +
      meta.legacy.missing +
      ' 个历史代码，存在幸存者偏差。'
    )
  if (meta.mode === 'exits' && meta.exits)
    return (
      '在最近成交的 A 股基础上补入 ' +
      meta.exits.added +
      ' 只沪深退市股票，检验幸存者偏差的影响。仍缺部分退市、停牌与重组记录，不能视为当年全市场。'
    )
  if (meta.mode === 'csi500' || meta.mode === 'csi1000')
    return '采用单独的 A 股历史档案，截止 2026 年 9 月 30 日。按月末成分名单在下一交易日更新，部分已退市股票缺少历史行情。'
  const base =
    meta.mode === 'broad'
      ? '用最近有成交的证券回看，存在幸存者偏差。'
      : meta.mode === 'vintage'
        ? '仅用截至 2018 年 3 月的 WIKI 旧档案与标普历史成分。'
        : '按历史资料还原指数成分，仍缺部分退市与更名证券。'
  if (meta.mode === 'broad') return base + '评分时只看当日可得的量价，未引入今天的财报。'
  return (
    base +
    (market.value === 'hk'
      ? '2023 年 8 月前仅有在籍报价记录，另有 4 个历史代码无可靠数据，无法判断完整覆盖率。此后按上月名单核对。'
      : market.value === 'cn'
        ? '2026 年 7 月前按历史生效日，之后的月度名单滞后一个月。'
        : '已排除 ' + meta.ambiguous + ' 个对应多个公司名的代码，覆盖率仍以完整名单为分母。')
  )
})
</script>
<template>
  <section class="card empty" v-if="loading">
    <LoaderCircle class="spin" />
    正在读取本机历史检验…
  </section>
  <section class="card empty" v-else-if="error">
    {{ error }}
    <button class="link" @click="retry">重试</button>
  </section>
  <section class="card empty" v-else-if="!report || !index">
    <ChartNoAxesCombined />
    <h3>这个市场还没有长历史报告</h3>
    <p>需要先在本机扩充历史并完成分期检验。近期验证仍可使用。</p>
    <button type="button" @click="retry" class="btn">重新读取</button>
  </section>
  <template v-else>
    <section class="card history-panel">
      <header class="between wrap">
        <div>
          <h2 class="title-icon">
            <ChartNoAxesCombined />
            {{ active.name }} ·
            {{ closeView ? '标普历史成分收盘检验' : test ? '跨年代选股检验' : '指数历史分布' }}
          </h2>
          <small>
            {{ (closeView ? report.closes?.through : test?.end) || report.asOf }} 截止 ·
            {{ dt((closeView && report.closes?.created) || report.created) }} 生成
            <span v-if="active.asOf !== report.asOf" class="warn">· 与当前行情日期不同</span>
          </small>
        </div>
        <div class="segment compact wrap" role="group" aria-label="历史样本">
          <button
            v-for="k in scopes"
            :key="k"
            :class="{ on: !closeView && view === k }"
            :aria-pressed="!closeView && view === k"
            @click="changeView(k)"
          >
            {{ universeNames[k] }}
          </button>
          <button
            v-if="report.closes"
            :class="{ on: closeView }"
            :aria-pressed="closeView"
            @click="closeView = true"
          >
            历史收盘 · {{ report.closes.from.slice(0, 4) }} 起
          </button>
          <button
            :class="{ on: !closeView && view === 'index' }"
            :aria-pressed="!closeView && view === 'index'"
            @click="changeView('index')"
          >
            指数背景
          </button>
        </div>
      </header>
      <CloseComparison v-if="closeView && report.closes" :data="report.closes" :horizon="horizon" />
      <template v-else-if="test && cohort">
        <div class="brief-stats">
          <div>
            <label>首组区间</label>
            <b>{{ test.start.slice(0, 4) }} – {{ test.end.slice(0, 4) }}</b>
            <small>{{ test.start }} 到 {{ test.end }}</small>
          </div>
          <div>
            <label>信号日 / 可测日</label>
            <b>
              {{ num(test.samples, 0) }}
              <em>/ {{ num(test.total, 0) }}</em>
            </b>
            <small>{{ test.phases }} 个错开起点 · 各自独立计算</small>
          </div>
          <div>
            <label>可选中位数</label>
            <b>
              {{ num(test.median, 0) }}
              <em>只</em>
            </b>
            <small>{{ num(test.min, 0) }} 至 {{ num(test.max, 0) }} 只</small>
          </div>
          <div v-if="test.coverage">
            <label>成分报价覆盖中位数</label>
            <b>{{ pct(test.coverage.median, 1, false, false) }}</b>
            <small>
              <template v-if="test.coverage.unverifiedDays">自 {{ test.coverage.from }} 起 ·</template>
              低于 80% 共 {{ num(test.coverage.low, 0) }} 日
            </small>
          </div>
          <div v-else>
            <label>有历史的证券</label>
            <b>
              {{ num(cohort.meta.symbols, 0) }}
              <em>只</em>
            </b>
            <small>最近成交 {{ num(cohort.meta.active, 0) }} 只</small>
          </div>
        </div>
        <div class="warn-box">
          <ShieldAlert />
          {{ warnings }}
        </div>
        <div class="table-scroll">
          <table aria-label="错开起点敏感度">
            <thead>
              <tr>
                <th>比较方法</th>
                <th>年化中位数</th>
                <th>年化范围</th>
                <th>胜过同期进出</th>
                <th v-if="test.stats.hold">胜过持续持有</th>
                <th>最深回撤</th>
                <th>压力后年化中位数</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="k in methods" :key="k" :class="{ chosen: focus === k }" @click="focus = k">
                <td>
                  <button :aria-pressed="focus === k" @click="focus = k">
                    {{ armNames[k] }}
                    <ChevronRight />
                  </button>
                </td>
                <td :class="tone(test.stats[k].offsets.annual?.median)">
                  <strong>{{ pct(test.stats[k].offsets.annual?.median) }}</strong>
                </td>
                <td>
                  {{ pct(test.stats[k].offsets.annual?.low, 1) }} ～
                  {{ pct(test.stats[k].offsets.annual?.high, 1) }}
                </td>
                <td>{{ Math.round(test.stats[k].offsets.beat * test.phases) }} / {{ test.phases }}</td>
                <td v-if="test.stats.hold">
                  {{ Math.round((test.stats[k].offsets.beatHold || 0) * test.phases) }} / {{ test.phases }}
                </td>
                <td class="down">{{ pct(test.stats[k].offsets.drawdown, 1) }}</td>
                <td :class="tone(test.stats[k].offsets.hardAnnual?.median)">
                  {{ pct(test.stats[k].offsets.hardAnnual?.median) }}
                </td>
              </tr>
              <tr class="index-row" v-for="k in refs" :key="k">
                <td>{{ armNames[k] }}</td>
                <td>{{ pct(test.stats[k].offsets.annual?.median) }}</td>
                <td>
                  {{ pct(test.stats[k].offsets.annual?.low, 1) }} ～
                  {{ pct(test.stats[k].offsets.annual?.high, 1) }}
                </td>
                <td v-for="j in refs" :key="j">—</td>
                <td>{{ pct(test.stats[k].offsets.drawdown, 1) }}</td>
                <td>—</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot">
          各组从首个可测日依次后移一天，组内每
          {{ horizon }} 个交易日换仓。组间重叠，不能相加。压力测试每轮多扣
          {{ test.extraCost }} 个基点，期末仍无法卖出的部分按零计。点击方法查看首组详情。
        </p>
      </template>
      <template v-else-if="distribution">
        <div class="brief-stats">
          <div>
            <label>{{ index.name }}</label>
            <b>{{ index.start.slice(0, 4) }} – {{ index.end.slice(0, 4) }}</b>
            <small>{{ index.start }} 至 {{ index.end }}</small>
          </div>
          <div>
            <label>{{ horizon }} 日窗口</label>
            <b>{{ num(distribution.n, 0) }}</b>
            <small>{{ num(index.n, 0) }} 个收盘价</small>
          </div>
          <div>
            <label>窗口涨跌中位数</label>
            <b :class="tone(distribution.median)">{{ pct(distribution.median) }}</b>
            <small>上涨比例 {{ pct(distribution.win, 1, false, false) }}</small>
          </div>
          <div>
            <label>最差窗口</label>
            <b class="down">{{ pct(distribution.low) }}</b>
            <small>最好 {{ pct(distribution.high) }}</small>
          </div>
        </div>
        <div class="warn-box">
          <Info />
          <span>
            按连续 {{ horizon }} 个交易日收盘到收盘计算，仅描述市场历史，不代表选股或交易收益。
            <template v-if="market === 'us'">标普 500 于 1957 年 3 月推出，更早为回溯序列。</template>
            来源为 {{ index.source }}。
          </span>
        </div>
      </template>
    </section>
    <template v-if="!closeView">
      <SampleComparison
        v-if="test && view !== 'index'"
        :key="market + horizon + view + report.created"
        :market="market"
        :report="report"
        :h="horizon"
        :method="focus"
        :view="view"
      />
      <IndexPolicy v-if="view === 'index' && policy" :name="index.name" :horizon="horizon" :data="policy" />
      <section class="card card-pad paths">
        <header class="between wrap">
          <div class="rows">
            <Activity class="brand" />
            <h3>
              {{
                test
                  ? '首组 · ' + armNames[focus] + ' 与 ' + cohort?.meta.name
                  : index.name + (custom ? ' · 区间表现' : ' · 年度涨跌')
              }}
            </h3>
          </div>
          <div v-if="test || hasPath" class="segment compact">
            <button v-if="test" :class="{ on: !custom && measure === 'growth' }" @click="chartView('growth')">
              累计净值
            </button>
            <button :class="{ on: !custom && (!test || measure === 'annual') }" @click="chartView('annual')">
              分年表现
            </button>
            <button v-if="hasPath" :class="{ on: custom }" @click="custom = true">自选区间</button>
          </div>
        </header>
        <StudyPeriod
          v-if="custom && hasPath"
          :key="report.created + path"
          :path="path"
          :market="market"
          :created="report.created"
          :first="test?.start || index.start"
          :last="test?.end || index.end"
          :method="test ? focus : 'hold'"
          :benchmark="cohort?.meta.name || index.name"
          :filename="filename"
        />
        <template v-else>
          <div v-if="metric && test" class="results">
            <span>
              年化
              <b :class="tone(metric.annual)">{{ pct(metric.annual) }}</b>
            </span>
            <span>
              累计
              <b>{{ pct(metric.net) }}</b>
            </span>
            <span>
              最大回撤
              <b class="down">{{ pct(metric.drawdown) }}</b>
            </span>
            <span>
              盈利期占比
              <b>{{ pct(metric.win, 1, false, false) }}</b>
            </span>
            <span>
              加成本后年化
              <b>{{ pct(metric.stressAnnual) }}</b>
            </span>
            <span>
              再扣未退出部分
              <b>{{ pct(metric.hardAnnual) }}</b>
            </span>
          </div>
          <ChartFrame :options="line" :label="test ? '首组历史表现' : '年度指数表现'" />
          <div class="foot" v-if="test && metric">
            {{
              measure === 'growth'
                ? '以 1 倍为起点，纵轴采用对数刻度。图形按日期抽样，回撤使用逐日估值。'
                : '首尾年度可能不完整。'
            }}
            首组共 {{ num(test.cycles, 0) }} 期，{{ test.cashOnly }} 期没有新信号。未能买入
            {{ num(metric.missed, 0) }} 次，延迟卖出 {{ num(metric.delayed, 0) }} 次。 期末未退出
            {{ num(metric.unresolved, 0) }} 只，按最后报价约占
            {{ pct(metric.lockedWeight, 1, false, false) }}。
            <span v-if="focus === 'budget' && test.risk">
              有信号时的目标仓位中位数为 {{ pct(test.risk.typical, 1, false, false) }}，有
              {{ test.risk.missing }} 期因估算不足而暂停新开仓。
            </span>
          </div>
        </template>
      </section>
      <EntryComparison
        v-if="test?.entry"
        :data="test.entry"
        :method="focus"
        :filename="filename"
        :live="liveMethod"
      />
      <section v-if="test && metric?.rolling?.length" class="card history-panel">
        <header class="between wrap">
          <div>
            <h3 class="rows">
              <Activity />
              持有过程中可能经历的亏损
            </h3>
            <small>{{ armNames[focus] }} · 首组每日净值 · 累计收益</small>
          </div>
        </header>
        <div class="table-scroll">
          <table aria-label="滚动持有结果">
            <thead>
              <tr>
                <th>观察窗口</th>
                <th>窗口数</th>
                <th>盈利占比</th>
                <th>胜过持有指数</th>
                <th>中位数</th>
                <th>最差</th>
                <th>同期指数</th>
                <th>最好</th>
                <th>最差区间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in metric.rolling" :key="r.sessions">
                <td>{{ num(r.sessions, 0) }} 个交易日</td>
                <td>{{ num(r.count, 0) }}</td>
                <td>{{ pct(r.win, 1, false, false) }}</td>
                <td>{{ pct(r.beat, 1, false, false) }}</td>
                <td :class="tone(r.median)">{{ pct(r.median) }}</td>
                <td :class="tone(r.low)">
                  <strong>{{ pct(r.low) }}</strong>
                </td>
                <td :class="tone(r.baseline)">{{ pct(r.baseline) }}</td>
                <td :class="tone(r.high)">{{ pct(r.high) }}</td>
                <td>{{ r.start }} 至 {{ r.end }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot">
          沿用首组换仓计划，每次向后移动一个交易日。同期指数取策略表现最差窗口的指数收益。相邻窗口高度重叠，比例仅描述这段历史。
        </p>
      </section>
      <section class="card history-panel" v-if="finance">
        <header class="between wrap">
          <div>
            <h3 class="rows">
              <Scale class="brand" />
              加入财报后有改善吗
            </h3>
            <small>{{ finance.source }} · {{ num(finance.records, 0) }} 条日期合格的记录</small>
          </div>
          <button v-if="finance.phases.length" class="btn sm" @click="exportFinance">
            <Download />
            导出财报对照
          </button>
        </header>
        <div class="brief-stats paired-stats">
          <div>
            <label>财报覆盖达标日</label>
            <b>
              {{ num(finance.samples, 0) }}
              <em>/ {{ num(finance.seen, 0) }}</em>
            </b>
            <small>{{ finance.first ? finance.first + ' 至 ' + finance.last : '暂未达标' }}</small>
          </div>
          <div>
            <label>固定规则 · 年化中位数</label>
            <b>{{ pct(finance.baseline?.median) }}</b>
            <small>仅比较同步计算的起点</small>
          </div>
          <div>
            <label>加财报 · 年化中位数</label>
            <b>{{ pct(finance.adjusted?.median) }}</b>
            <small>质量 {{ finance.quality }}% · 成长 {{ finance.growth }}%</small>
          </div>
          <div>
            <label>各组年化差值的中位数</label>
            <b :class="tone(finance.change?.median)">{{ pp(finance.change?.median) }}</b>
            <small v-if="finance.change">
              {{ Math.round(finance.change.win * finance.change.n) }} / {{ finance.change.n }} 个起点有改善
            </small>
            <small v-else>样本不足</small>
          </div>
        </div>
        <div v-if="finance.change" class="foot">
          差值从 {{ pp(finance.change.low) }} 到 {{ pp(finance.change.high) }}，加压后中位数为
          {{ pp(finance.stressChange?.median) }}。各组样本有重叠，不能视作独立试验。
        </div>
        <div v-else class="warn-box">
          <Info />
          <span>没有起点同时满足跨度至少一年和至少 {{ finance.minimum }} 个有效周期，暂不报告年化结果。</span>
        </div>
        <p class="foot">
          两组共用股票池、信号日和成本假设。只在披露或已知更新日之后使用报告，报告期距信号日不超过
          {{ finance.age }} 天。至少
          {{ pct(finance.required, 0, false, false) }}
          的候选有两个以上有效字段才产生新信号，缺失因子按中性处理。历史数据仍可能有后续修订，仅用于单独对照。
        </p>
      </section>
      <section class="card history-panel">
        <header class="between wrap">
          <h3 class="rows">
            <Scale class="brand" />
            逐年核对
          </h3>
          <div class="rows wrap actions">
            <select v-model.number="decade" aria-label="筛选年代">
              <option :value="0">全部年份</option>
              <option v-for="d in decades" :key="d" :value="d">{{ d }} – {{ d + 9 }}</option>
            </select>
            <button class="btn sm" @click="yearlyCsv">
              <Download />
              导出所选年度
            </button>
            <button class="btn sm" v-if="test" @click="exportCycles">
              <Download />
              首组全部周期
            </button>
          </div>
        </header>
        <div class="table-scroll eras" v-if="test">
          <table aria-label="首组年度表现">
            <thead>
              <tr>
                <th>年份</th>
                <th>交易日</th>
                <th v-for="k in methods" :key="k">{{ armNames[k] }}</th>
                <th v-for="k in refs" :key="k">{{ armNames[k] }}</th>
                <th>所选方法年内回撤</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in byYear.slice().reverse()" :key="r.year">
                <td :title="r.from + ' 至 ' + r.through">{{ r.year }}</td>
                <td>{{ r.days }}</td>
                <td v-for="k in methods" :key="k" :class="[tone(r[k].net), { highlight: k === focus }]">
                  {{ pct(r[k].net) }}
                </td>
                <td v-for="k in refs" :key="k">{{ pct(r[k].net) }}</td>
                <td class="down">{{ pct(r[focus].drawdown) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="table-scroll eras" v-else>
          <table aria-label="指数年度背景">
            <thead>
              <tr>
                <th>年份</th>
                <th>观察日</th>
                <th>年涨跌</th>
                <th>年内回撤</th>
                <th>完整窗口</th>
                <th>上涨占比</th>
                <th>中位数</th>
                <th>最差</th>
                <th>最好</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in indexYears.slice().reverse()" :key="r.year">
                <td :title="r.start + ' 至 ' + r.end">{{ r.year }}</td>
                <td>{{ r.n }}</td>
                <td :class="tone(r.net)">{{ pct(r.net) }}</td>
                <td class="down">{{ pct(r.drawdown) }}</td>
                <td>{{ num(r.windows[horizon]?.n, 0) }}</td>
                <td>{{ pct(r.windows[horizon]?.win, 1, false, false) }}</td>
                <td>{{ pct(r.windows[horizon]?.median) }}</td>
                <td>{{ pct(r.windows[horizon]?.low) }}</td>
                <td>{{ pct(r.windows[horizon]?.high) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot">
          年度涨跌按区间内实际出现的交易日计算，首尾年可能不满一年。年内回撤从当年初重新计算。
          <template v-if="!test">
            窗口按起点所属年份归类，可以跨年。首年缺少上年末点位，不显示年度涨跌。
          </template>
        </p>
      </section>
      <details class="card card-pad methods" v-if="test && cohort">
        <summary>样本、训练与成交假设</summary>
        <p>
          本组收录 {{ num(cohort.meta.symbols, 0) }} 只证券，目标池共 {{ num(cohort.meta.desired, 0) }} 只。
          <template
            v-if="!cohort.meta.exits && !cohort.meta.legacy && (cohort.meta.wiki || cohort.meta.former)"
          >
            其中 WIKI 旧档案补充 {{ cohort.meta.wiki }} 只，历史成分报价补充 {{ cohort.meta.former }} 只。
          </template>
          主表只使用当时可计算的量价因子，不包含当下的财报、新闻、模型问答及个人持仓。历史复权数据可能经过修订。
        </p>
        <p v-if="cohort.meta.independent">
          本组采用 sp500-data 的历史成分名录和可用日线。再用当期复权日收益核对其他档案，整段采用 FINSABER
          {{ num(cohort.meta.independent.FINSABER || 0, 0) }} 只、WIKI
          {{ num(cohort.meta.independent.WIKI || 0, 0) }} 只，增加
          {{ num(cohort.meta.independent.added, 0) }}
          个有行情的成分股日。每只证券只取一份完整序列，候选需有至少 60
          对相邻交易日可比。独立档案的证券标识、历史范围和复权口径与普通历史成分组可能不同。
        </p>
        <p v-if="cohort.meta.legacy">
          以独立旧行情包中的 48 个代码和 2014 年 10
          月的档案交叉核对早期变更。覆盖率分母包含缺少行情的历史成分。
          <template v-if="cohort.meta.legacy.extra">
            补入的 {{ num(cohort.meta.legacy.rows, 0) }} 根日线来自 Option Trading Tips
            旧档案，仅供历史对照。利丰按当时的一拆二调整，百丽上市前的同码记录已剔除。不同来源的股息和成交量口径可能不同。
          </template>
          两个样本以各自满足训练条件的日期起算，请在相同区间对照。
        </p>
        <p v-if="cohort.meta.exits">
          BaoStock 退市名录截至 {{ cohort.meta.exits.through }}，共 {{ cohort.meta.exits.directory }} 只。
          另加入 {{ cohort.meta.exits.added }} 只，跳过重叠代码 {{ cohort.meta.exits.overlap }} 只，
          未取得或未通过检查 {{ cohort.meta.exits.rejected }} 只。补充
          {{ num(cohort.meta.exits.bars, 0) }} 条有成交的后复权日线， 流动性按原始成交额计算。其中
          {{ num(cohort.meta.exits.st, 0) }} 个证券交易日有风险警示或缺少标记，不允许新选入。
          没有假设退市前能按最后报价成交。未实现的损失另在压力测试中计入。
        </p>
        <p v-if="cohort.meta.constraints">
          本组有
          {{ num(cohort.meta.constraints.dates, 0) }}
          条日线匹配到当日涨跌停价，按当日开盘和收盘核对能否成交。另有
          {{ num(cohort.meta.constraints.st, 0) }} 个证券交易日带有风险警示标记，暂停新选入。
        </p>
        <p>
          每期至少需要 20 只符合流动性和交易连续性要求的股票，且四种排序均能计算。按收盘信号选前
          {{ test.positions }} 名，次日开盘等额买入，到第
          {{ horizon }}
          个交易日收盘卖出。未买入部分留作现金。停牌或模拟跌停导致的未退出持仓按最后可见价计，尝试在恢复后收盘卖出，卖出前不能复用本金。
        </p>
        <p>
          规则＋仓位控制沿用固定排名。指数低于 120 日均线、20 日均线低于 60 日均线，每满足一项降低 50
          个百分点的新建仓位上限。此为研究对照，不会修改当前计划。
        </p>
        <p v-if="test.risk">
          融合＋波动控制沿用树模型融合排名，按信号日及此前
          {{ test.risk.lookback }} 个日收益估算等权组合年化波动，以
          {{ pct(test.risk.target, 0, false, false) }} 除以估算值设置仓位，上限 100%。要求至少
          {{ test.risk.minimum }}
          个完整观测日。该探索在查看初步回撤后增加，未独立验证，也不能保证未来波动不超标。
        </p>
        <p>
          树模型每年初重训，比较之前三个自然年内已完成的样本，融合中固定规则占 65%，LightGBM 占
          35%。滚动岭回归最多使用此前 756
          个交易日内已到期的结果。各方法共用可评估日期。首组之外的组按相同规则平移起点。
        </p>
        <p>
          每轮成本假设
          {{ test.cost }}
          个基点，允许零股。同期进出按每轮首日开盘到期末收盘计算，持续持有会计入换仓之间的隔夜涨跌。指数不计费用和股息，个股可能含分红复权。A
          股缺少历史限价时按当时板块近似。未完整还原风险警示、停牌结算和退市赔付。历史结果不可用作未来收益承诺。
        </p>
        <div class="table-scroll eras">
          <table>
            <thead>
              <tr>
                <th>训练截止边界</th>
                <th>最后已到期日</th>
                <th>树模型样本量</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in test.fit.slice().reverse()" :key="r.split">
                <td>{{ r.split }}</td>
                <td>{{ r.lastLabel }}</td>
                <td>{{ num(r.rows, 0) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </template>
  </template>
</template>
<style scoped>
.history-panel,
.paths,
.methods {
  overflow: hidden;
  min-width: 0;
}
.history-panel > header {
  padding: 19px 22px;
  gap: 10px;
}
.history-panel header small {
  display: block;
  margin-top: 5px;
  color: var(--sub);
  font-size: 12px;
}
.brief-stats {
  display: grid;
  grid-template-columns: 1.25fr 1.2fr 1fr 1fr;
  gap: 14px;
  margin: 0 22px 15px;
}
.brief-stats > div {
  background: var(--flat);
  padding: 13px 16px;
  border: 1px solid var(--line);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.brief-stats label,
.brief-stats small {
  color: var(--sub);
  font-size: 12px;
}
.brief-stats b {
  font-size: 23px;
  letter-spacing: -0.7px;
  line-height: 1.35;
}
.brief-stats b:not(.up, .down) {
  color: var(--ink);
}
.paired-stats b {
  font-size: 20px;
}
.brief-stats em {
  font-size: 14px;
  color: var(--sub);
  font-style: normal;
  font-weight: 500;
}
.warn-box {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  background: var(--gold-bg);
  border-radius: 7px;
  margin: 0 22px 16px;
  padding: 10px 13px;
  color: var(--gold);
  line-height: 1.7;
  font-size: 12px;
}
.warn-box svg {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
}
.foot,
.methods p {
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--sub);
  margin-block: 10px;
}
.history-panel .foot {
  margin: 11px 22px 15px;
}
table {
  font-size: 12.5px;
}
th,
td {
  padding-block: 10px;
}
td button {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  color: var(--ink);
}
td button svg {
  width: 13px;
  height: 13px;
  color: var(--sub);
}
tr:has(button) {
  cursor: pointer;
}
tr.chosen,
.highlight {
  background: var(--brand-faint);
}
tr.chosen {
  box-shadow: inset 3px 0 var(--brand);
}
tr.chosen button,
.highlight {
  font-weight: 650;
}
tr.chosen button {
  color: var(--brand);
}
.index-row {
  color: var(--sub);
  background: var(--flat);
}
.results {
  margin: 14px 0;
  display: flex;
  flex-wrap: wrap;
  gap: 10px 20px;
  font-size: 12.5px;
  color: var(--sub);
}
.results b {
  color: var(--text);
  margin-left: 3px;
}
.eras {
  max-height: 430px;
}
.actions select {
  font-size: 12px;
  min-height: 30px;
}
.methods summary {
  font-weight: 600;
  color: var(--ink);
  cursor: pointer;
}
@media (max-width: 1150px) {
  .brief-stats {
    grid-template-columns: repeat(2, 1fr);
    gap: 9px;
  }
  .brief-stats b {
    font-size: 20px;
  }
  .brief-stats > div {
    padding: 10px 12px;
  }
}
@media (max-width: 620px) {
  .history-panel > header {
    padding: 14px;
  }
  .brief-stats,
  .history-panel .foot,
  .warn-box {
    margin-inline: 14px;
  }
  .brief-stats {
    grid-template-columns: 1fr 1fr;
  }
  .brief-stats b {
    font-size: 17px;
  }
  .brief-stats label,
  .brief-stats small {
    font-size: 11px;
  }
  .segment {
    max-width: 100%;
  }
  .segment.compact > button {
    font-size: 11px;
    padding: 6px;
  }
}
</style>
