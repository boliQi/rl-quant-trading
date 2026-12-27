<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChartNoAxesCombined, ChartPie, Download, Info, LoaderCircle, Scale } from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { active } from '../state'
import { dt, num, pct, tone } from '../format'
import { colors, themeChart, axis } from '../charts'
import { annualReturns, nav, methods, type Method, type Trace } from '../joint'
import ChartFrame from './ChartFrame.vue'
import FillAnalysis from './FillAnalysis.vue'

const { value, loading, error, retry } = resource(api.jointStudy)
const source = computed(() => value.value?.report)
const expanded = ref(false)
const report = computed(() =>
  source.value?.expanded && expanded.value ? source.value.expanded : source.value,
)
const dataset = computed(() => (source.value?.expanded && expanded.value ? '增强档案' : '历史成分'))
const styles = computed(() => (Object.keys(methods) as Method[]).filter((k) => report.value?.styles[k]))
const selected = ref<Method>('budget')
const method = computed<Method>({
  get: () => (styles.value.includes(selected.value) ? selected.value : styles.value[0]),
  set: (k) => (selected.value = k),
})
const short = ref(35)
const arm = computed(() => report.value?.styles[method.value])
const stats = computed(() => arm.value?.splits[short.value])
const weights = computed(() => [100, short.value, 0].filter((v, i, list) => list.indexOf(v) === i))
const annual = computed(() => (arm.value ? annualReturns(arm.value, short.value) : []))
const scale = ref(true)
const ratio = (v: number) => pct(v, 1, false, false)
const plan = (w: number) =>
  w === 100 ? '纯短期' : w === 0 ? '纯长期' : '短 ' + w + '% · 长 ' + (100 - w) + '%'
const chart = computed(() => {
  const data = arm.value?.chart || []
  const c = colors()
  const names = ['所选组合', '纯短期', '纯长期', '持有指数']
  const series: [string, string, (v: Trace) => number][] = [
    [names[0], c.brand, (p) => nav(p, short.value)],
    [names[1], c.gold, (p) => p[3]],
    [names[2], c.blue, (p) => p[4]],
    [names[3], c.index, (p) => p[5]],
  ]
  const paired = short.value > 0 && short.value < 100
  const selectedIndex = paired ? 0 : short.value === 100 ? 1 : 2
  return {
    ...themeChart(),
    grid: { left: 12, right: 15, top: 50, bottom: 45, containLabel: true },
    legend: {
      type: 'scroll',
      top: 4,
      left: 5,
      right: 5,
      itemWidth: 15,
      itemHeight: 8,
      itemGap: 15,
      textStyle: { fontSize: 11, color: c.sub },
    },
    xAxis: {
      ...axis(),
      type: 'category',
      boundaryGap: false,
      data: data.map((v) => v[0]),
      splitLine: { show: false },
      axisLabel: { ...axis().axisLabel, formatter: (v: string) => v.slice(0, 7) },
    },
    yAxis: {
      ...axis(),
      type: scale.value ? 'log' : 'value',
      logBase: 2,
      splitNumber: 5,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: number) => num(v, v >= 1 ? 1 : v >= 0.01 ? 2 : 4) + '×',
      },
    },
    dataZoom: [
      {
        type: 'slider',
        bottom: 4,
        height: 17,
        borderColor: c.soft,
        textStyle: { color: c.sub },
        fillerColor: c.brand + '17',
        brushSelect: false,
      },
    ],
    series: series
      .map(([name, color, read], i) => ({
        name,
        type: 'line',
        showSymbol: false,
        symbol: 'circle',
        data: data.map((a) => Number(read(a).toFixed(8))),
        z: i === selectedIndex ? 5 : 2,
        tooltip: { valueFormatter: (v: number) => num(v, 4) + ' 倍' },
        itemStyle: { color },
        lineStyle: { type: i === 3 ? 'dashed' : 'solid', width: i === selectedIndex ? 2.3 : 1.4, color },
      }))
      .slice(paired ? 0 : 1),
  }
})
function exportRows() {
  const r = report.value
  if (!r) return
  csv(
    r.market + '-双周期检验-' + dataset.value + '-' + r.asOf,
    [
      '样本',
      '方法',
      '起点',
      '终点',
      '往返成本bp',
      '额外压力bp',
      '初始短期占比',
      '起始日组合数',
      '年化中位',
      '年化最低',
      '年化最高',
      '压力年化中位',
      '压力盈利组数',
      '持有指数年化',
      '超出指数组数',
      '压力超出指数组数',
      '最大回撤中位',
      '各组最深回撤',
      '短期期末占比中位',
      '首组累计',
      '首组压力累计',
      '首组最大回撤',
    ],
    styles.value.flatMap((k) => {
      const v = r.styles[k]!
      return Object.entries(v.splits).map(([w, x]) => [
        r.name + ' · ' + dataset.value,
        methods[k],
        v.start,
        v.end,
        r.cost,
        r.stress,
        Number(w) / 100,
        x.phases,
        x.annual,
        x.low,
        x.high,
        x.pressure,
        x.positive,
        v.hold,
        x.beat,
        x.stressBeat,
        x.draw,
        x.worst,
        x.endWeight,
        x.firstNet,
        x.firstHard,
        x.firstDraw,
      ])
    }),
  )
}
function exportYears() {
  if (!report.value) return
  csv(
    report.value.market + '-' + dataset.value + '-首组年度-' + methods[method.value] + '-短' + short.value,
    [
      '区间基点',
      '截至',
      '初始短期占比',
      '所选组合收益',
      '纯短期收益',
      '纯长期收益',
      '指数收益',
      '超额',
      '组合净值',
      '期末短期占比',
    ],
    annual.value.map((a) => [
      a.first,
      a.date,
      short.value / 100,
      a.gain,
      a.brief,
      a.core,
      a.index,
      a.excess,
      a.nav,
      a.drift,
    ]),
  )
}
</script>
<template>
  <section v-if="loading" class="card empty">
    <LoaderCircle class="spin" />
    正在读取组合检验…
  </section>
  <section v-else-if="error" class="card empty">
    {{ error }}
    <button class="link" @click="retry">重试</button>
  </section>
  <section v-else-if="!report || !arm || !stats" class="card empty">
    <ChartPie />
    <h3>这个市场还没有双周期报告</h3>
    <p>需要先准备历史成分和价格档案，并在本机运行组合检验。</p>
    <button class="btn" @click="retry">重新读取</button>
  </section>
  <template v-else>
    <section class="card card-pad joint-controls">
      <header class="between wrap">
        <div>
          <h2 class="title-icon">
            <ChartPie />
            {{ report.name }} · 双周期组合
          </h2>
          <small>
            {{ arm.start }} 至 {{ arm.end }} · {{ num(arm.sessions, 0) }} 个交易日 · {{ dataset }}
            <span v-if="active.asOf !== report.asOf" class="warn">· 与当前行情日期不同</span>
          </small>
        </div>
        <div class="rows wrap">
          <select v-if="source?.expanded" v-model="expanded" aria-label="组合样本档案">
            <option :value="false">历史成分</option>
            <option :value="true">标普增强档案</option>
          </select>
          <select v-model="method" aria-label="组合检验方法">
            <option v-for="k in styles" :key="k" :value="k">{{ methods[k] }}</option>
          </select>
          <button class="btn" @click="exportRows">
            <Download />
            导出全部配比
          </button>
        </div>
      </header>
      <div class="mix-area">
        <div class="mix-picker">
          <div class="between">
            <span>
              短期 · 5 日
              <b>{{ short }}%</b>
            </span>
            <span>
              <b>{{ 100 - short }}%</b>
              长期 · 63 日
            </span>
          </div>
          <input
            aria-label="初始短期占比"
            :aria-valuetext="plan(short)"
            type="range"
            min="0"
            max="100"
            step="5"
            v-model.number="short"
            :style="{ '--share': short + '%' }"
          />
          <div class="segment compact wrap" role="group" aria-label="初始分配">
            <button
              v-for="v in [0, 35, 50, 100]"
              :key="v"
              :aria-pressed="short === v"
              :class="{ on: short === v }"
              @click="short = v"
            >
              {{ v === 0 ? '纯长期' : v === 100 ? '纯短期' : v === 50 ? '各一半' : '短 35%' }}
            </button>
          </div>
        </div>
        <div class="mix-summary" aria-live="polite">
          <div>
            <small>组合年化 · 中位</small>
            <strong :class="tone(stats.annual)">{{ pct(stats.annual) }}</strong>
            <small>持有指数 {{ pct(arm.hold) }}</small>
          </div>
          <div>
            <small>压力年化 · 中位</small>
            <strong :class="tone(stats.pressure)">{{ pct(stats.pressure) }}</strong>
            <small>盈利 {{ stats.positive }} / {{ stats.phases }} 组</small>
          </div>
          <div>
            <small>最大回撤 · 中位</small>
            <strong :class="tone(stats.draw)">{{ pct(stats.draw) }}</strong>
            <small>最深 {{ pct(stats.worst) }}</small>
          </div>
          <div>
            <small>跑赢指数</small>
            <strong>
              {{ stats.beat }}
              <small>/ {{ stats.phases }} 组</small>
            </strong>
            <small>压力下 {{ stats.stressBeat }} 组</small>
          </div>
        </div>
      </div>
      <div class="joint-note">
        <Info />
        <span>
          只在开始时分配本金，盈亏各自滚动。期末短期占比中位为
          <b>{{ ratio(stats.endWeight) }}</b>
          。调整配比仅用于历史研究，不改变三地计划的预算或风控。
        </span>
      </div>
    </section>

    <FillAnalysis
      v-if="arm.execution"
      :key="report.market + dataset + method"
      :arm="arm"
      :short="short"
      :method="methods[method]"
      :sample="report.name + ' · ' + dataset"
      :market="report.market"
    />
    <section class="card joint-card">
      <header class="between wrap">
        <h2 class="title-icon">
          <ChartNoAxesCombined />
          首组净值
        </h2>
        <div class="segment compact" role="group" aria-label="净值坐标">
          <button :aria-pressed="scale" :class="{ on: scale }" @click="scale = true">对数</button>
          <button :aria-pressed="!scale" :class="{ on: !scale }" @click="scale = false">线性</button>
        </div>
      </header>
      <div class="path-meta rows wrap">
        <span>{{ plan(short) }}</span>
        <span>
          累计
          <b :class="tone(stats.firstNet)">{{ pct(stats.firstNet) }}</b>
        </span>
        <span>
          压力累计
          <b :class="tone(stats.firstHard)">{{ pct(stats.firstHard) }}</b>
        </span>
        <span>
          最大回撤
          <b :class="tone(stats.firstDraw)">{{ pct(stats.firstDraw) }}</b>
        </span>
      </div>
      <div class="joint-chart"><ChartFrame label="双周期首组净值" :options="chart" /></div>
      <p>净值从 1 开始，展示最早可执行的起点。曲线为抽样显示，回撤按每日净值计算。下表使用全部起点。</p>
      <div class="table-scroll">
        <table aria-label="配比收益与回撤">
          <thead>
            <tr>
              <th>起始配比</th>
              <th>组数</th>
              <th>年化中位</th>
              <th>年化范围</th>
              <th>压力年化中位</th>
              <th>最大回撤中位</th>
              <th>期末短期中位</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="w in weights" :key="w" :class="{ chosen: w === short }">
              <td>
                <button class="link" @click="short = w">{{ plan(w) }}</button>
              </td>
              <td>{{ arm.splits[w].phases }}</td>
              <td :class="tone(arm.splits[w].annual)">{{ pct(arm.splits[w].annual) }}</td>
              <td>{{ pct(arm.splits[w].low) }} ～ {{ pct(arm.splits[w].high) }}</td>
              <td :class="tone(arm.splits[w].pressure)">{{ pct(arm.splits[w].pressure) }}</td>
              <td>{{ pct(arm.splits[w].draw) }}</td>
              <td>{{ ratio(arm.splits[w].endWeight) }}</td>
            </tr>
            <tr>
              <td>持续持有指数</td>
              <td>1</td>
              <td>{{ pct(arm.hold) }}</td>
              <td>—</td>
              <td>—</td>
              <td>{{ pct(arm.indexDraw) }}</td>
              <td>—</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        分别错开 0～4 和 0～62 个交易日，混合时共 315
        组。起点间大量重叠，跑赢组数不能当作未来胜率。纯短、纯长独立建仓，均不受另一侧影响。
      </p>
    </section>
    <section class="card joint-card">
      <header class="between wrap">
        <h2 class="title-icon">
          <Scale />
          相同配比下的方法对照
        </h2>
        <small>{{ plan(short) }} · 点击方法切换</small>
      </header>
      <div class="table-scroll">
        <table aria-label="组合方法对照">
          <thead>
            <tr>
              <th>方法</th>
              <th>起点</th>
              <th>持有指数</th>
              <th>年化中位</th>
              <th>压力年化中位</th>
              <th>最大回撤中位</th>
              <th>最深回撤</th>
              <th>跑赢组数</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="k in styles" :key="k" :class="{ chosen: k === method, divider: k === 'control' }">
              <td>
                <button class="link" :aria-pressed="k === method" @click="method = k">
                  {{ methods[k] }}
                </button>
              </td>
              <td>{{ report.styles[k]!.start }}</td>
              <td>{{ pct(report.styles[k]!.hold) }}</td>
              <td :class="tone(report.styles[k]!.splits[short].annual)">
                {{ pct(report.styles[k]!.splits[short].annual) }}
              </td>
              <td :class="tone(report.styles[k]!.splits[short].pressure)">
                {{ pct(report.styles[k]!.splits[short].pressure) }}
              </td>
              <td>{{ pct(report.styles[k]!.splits[short].draw) }}</td>
              <td>{{ pct(report.styles[k]!.splits[short].worst) }}</td>
              <td>{{ report.styles[k]!.splits[short].beat }} / {{ stats.phases }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        融合采用 65% 量价规则与 35% 树模型排序。波动控制依据近 60 日数据调整仓位，目标年化波动
        {{ pct(report.budget, 0, false, false) }}。开盘区间再校验次日开盘相对信号收盘的偏离。
      </p>
      <p v-if="report.styles.reports">
        末两行仅在已披露财报覆盖至少
        {{ pct(report.required, 0, false, false) }}
        候选时开仓。对照行使用固定规则，请只在这两行间比较财报的影响。{{ report.financial }}
      </p>
      <p v-else-if="source?.expanded && expanded">
        增强档案按退市证券标识区分旧代码，未匹配公司财报。早期资料不足，缺少部分退市结算。
      </p>
      <p v-else>财报覆盖达标的历史过短，暂不展示财报对照。</p>
    </section>
    <section class="card joint-card">
      <header class="between wrap">
        <h2>首组年度收益 · {{ methods[method] }}</h2>
        <button class="link" @click="exportYears">
          <Download />
          导出年度
        </button>
      </header>
      <div class="table-scroll yearly">
        <table aria-label="组合年度明细">
          <thead>
            <tr>
              <th>截至</th>
              <th>所选组合</th>
              <th>纯短期</th>
              <th>纯长期</th>
              <th>指数</th>
              <th>相对指数</th>
              <th>期末净值</th>
              <th>期末短期占比</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in annual" :key="r.date">
              <td>{{ r.date }}</td>
              <td :class="tone(r.gain)">{{ pct(r.gain) }}</td>
              <td>{{ pct(r.brief) }}</td>
              <td>{{ pct(r.core) }}</td>
              <td>{{ pct(r.index) }}</td>
              <td :class="tone(r.excess)">{{ num(r.excess * 100, 2, true) }} 点</td>
              <td>{{ num(r.nav, 4) }}</td>
              <td>{{ ratio(r.drift) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>每年使用上年末净值作基数，首行与末行可能不足整年。相对指数按收益率相差的百分点计算。</p>
    </section>
    <section class="card joint-card">
      <header class="between wrap">
        <h2>成交约束与数据缺口</h2>
        <small>{{ dt(report.created) }} 生成</small>
      </header>
      <div class="table-scroll">
        <table aria-label="混合组合执行诊断">
          <thead>
            <tr>
              <th>混合账户</th>
              <th>买入笔数</th>
              <th>同股跳过</th>
              <th>无空位</th>
              <th>开盘拦截</th>
              <th>延期卖出</th>
              <th>沿用前价 · 股日</th>
              <th>期末未退出上限</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(orders, i) in [arm.short, arm.long]" :key="i">
              <td>{{ i === 0 ? '短期' : '长期' }}</td>
              <td>{{ num(orders.fills, 0) }}</td>
              <td>{{ num(orders.conflicts, 0) }}</td>
              <td>{{ orders.full }}</td>
              <td>{{ orders.blocked }}</td>
              <td>{{ orders.delayed }}</td>
              <td>{{ num(orders.stale, 0) }}</td>
              <td>{{ orders.locked }} 只</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>以上为混合账户各组中位数，最后一列取各组最大值。初始分配为单周期时不会使用混合账户。</p>
      <p v-if="arm.coverage">
        自 {{ arm.coverage.from }} 有名单分母的日期中，成分收盘覆盖中位为
        {{ ratio(arm.coverage.median) }}，低于 80% 的有 {{ num(arm.coverage.low, 0) }} 日。
        <span v-if="arm.coverage.unknown" class="warn">
          另有 {{ num(arm.coverage.unknown, 0) }} 日无法核实分母。
        </span>
        缺失、退市与代码变动可能使结果偏高或偏低。
      </p>
      <p>
        信号次日开盘等额买入，每侧至多
        {{ report.slots }}
        只，同代码同日冲突时长期优先。到期收盘卖出，无法成交时延后且资金锁定。无报价沿用上次价格，空闲资金不计息。往返成本
        {{ report.cost }} 个基点，压力情景另加 {{ report.stress }} 个基点且期末未退出部分按零计。
      </p>
      <p>
        按当地币种和可分割股数模拟。未计整手、汇兑、实际冲击和个人持仓，也未合并同一发行人的不同代码。基准为价格指数。历史检验不含当天新闻、模型问答或计划中的全部风险过滤。
      </p>
    </section>
  </template>
</template>
<style scoped>
.joint-controls,
.joint-card {
  min-width: 0;
  overflow: hidden;
}
.joint-controls {
  display: grid;
  gap: 16px;
}
.joint-controls header,
.joint-card header {
  gap: 10px;
}
.joint-controls header small {
  display: block;
  margin-top: 5px;
}
.mix-area {
  display: grid;
  grid-template-columns: minmax(248px, 1fr) 2.3fr;
  gap: 24px;
  align-items: center;
}
.mix-picker {
  display: grid;
  gap: 9px;
  font-size: 12px;
}
.mix-picker .between b {
  font-size: 18px;
  color: var(--brand);
  margin: 0 4px;
}
.mix-picker .between span:last-child b {
  color: var(--blue);
}
.mix-picker input[type='range'] {
  margin: 0;
  display: block;
  padding: 0;
  width: 100%;
  appearance: none;
  border: 0;
  height: 18px;
  background: linear-gradient(to right, var(--brand) 0 var(--share), var(--blue) var(--share) 100%) no-repeat
    center / 100% 6px;
  accent-color: var(--brand);
  cursor: pointer;
}
.mix-picker input::-webkit-slider-thumb {
  appearance: none;
  height: 16px;
  width: 16px;
  border-radius: 50%;
  background: var(--surface);
  border: 3px solid var(--brand);
  box-shadow: 0 1px 5px #1f3f5b42;
}
.mix-picker .segment {
  justify-self: start;
}
.mix-picker .segment button {
  padding: 4px 10px;
}
.mix-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
.mix-summary > div {
  display: grid;
  gap: 6px;
  padding: 10px 0 10px clamp(9px, 1vw, 22px);
  border-left: 1px solid var(--edge);
}
.mix-summary strong {
  font-size: clamp(18px, 1.6vw, 26px);
  line-height: 1.4;
  white-space: nowrap;
}
.mix-summary small {
  font-size: 12px;
  color: var(--sub);
  font-weight: 450;
}
.joint-note {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  font-size: 13px;
  padding: 10px 14px;
  border-radius: 7px;
  background: var(--brand-faint);
  color: var(--text);
}
.joint-note svg {
  color: var(--brand);
  margin-top: 2px;
  flex-shrink: 0;
}
.joint-card {
  padding-bottom: 16px;
}
.joint-card header,
.path-meta,
.joint-card p {
  padding: 0 22px;
}
.joint-card header {
  padding-top: 18px;
  margin-bottom: 14px;
}
.path-meta,
.joint-card p {
  font-size: 12.5px;
  color: var(--sub);
  line-height: 1.75;
}
.path-meta {
  gap: 8px 20px;
}
.joint-chart {
  margin: 5px 12px 2px;
}
.joint-chart .chart-frame {
  height: clamp(252px, 33vh, 414px);
}
.joint-card p {
  margin-top: 10px;
}
.joint-card p + .table-scroll {
  margin-top: 12px;
}
.chosen td {
  background: var(--brand-faint);
  font-weight: 600;
}
.chosen td:first-child {
  box-shadow: inset 3px 0 var(--brand);
}
.divider td {
  border-top: 2px solid var(--edge);
}
.yearly {
  max-height: 394px;
}
.joint-card td,
.joint-card th {
  padding-block: 10px;
}
@media (max-width: 1210px) {
  .mix-area {
    grid-template-columns: 1fr;
    gap: 14px;
  }
  .mix-picker {
    grid-template-columns: 1fr auto;
    column-gap: 24px;
  }
  .mix-picker .segment {
    grid-column: 2;
    grid-row: 1/3;
    align-self: center;
  }
}
@media (max-width: 740px) {
  .mix-picker {
    display: flex;
    flex-direction: column;
  }
  .mix-summary {
    grid-template-columns: 1fr 1fr;
  }
  .joint-card header,
  .path-meta,
  .joint-card p {
    padding-inline: 15px;
  }
  .joint-chart {
    margin-inline: 2px;
  }
}
</style>
