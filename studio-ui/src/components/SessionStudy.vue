<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowDownToLine,
  ArrowRight,
  ChartNoAxesCombined,
  RefreshCw,
  TriangleAlert,
  Info,
  ChevronDown,
} from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { labels, num, pct, tone } from '../format'
import { active, go, horizon, job, market, startTask } from '../state'
import {
  accounts,
  bounds,
  cases,
  controls,
  cuts,
  descriptions,
  diff,
  methods,
  pp,
  reading,
  times,
  windows,
  type Case,
  type Control,
  type Ledger,
  type Leg,
  type Metric,
  type Scope,
  type Peer,
} from '../sessionStudy'

const { value, loading, error, retry } = resource(api.sortingSessions)
const scope = ref<Scope>('full')
const ledger = ref<Ledger>('base')
const choice = ref<Case>('five')
const other = ref<Control>('rolling')
const metric = ref<Metric>('ic')
const showPaths = ref(false)
const running = computed(
  () => job.value?.running && job.value.action === 'sorting_sessions' && job.value.market === market.value,
)
const tape = computed(() => value.value?.scopes[scope.value])
const sample = computed(() => tape.value?.tests[horizon.value])
const book = computed<Ledger>(() => (ledger.value === 'lag5' && sample.value?.arms.lag5 ? 'lag5' : 'base'))
const result = computed(() => sample.value?.arms[book.value][choice.value])
const target = computed(() => result.value?.methods.split)
const relative = computed(() => result.value?.changes.stress[other.value])
const peers: Peer[] = [...controls, 'index', 'fund']
const fields = Object.keys(times) as Leg[]
const holding = computed(
  () => sample.value && diff(sample.value.pool.methods.split.holding, 'ic', other.value),
)
const averages = computed(() => {
  const pool = sample.value?.pool
  if (!pool) return []
  const values = fields.map((k) => {
    const x = pool.methods.split[k]
    return {
      k,
      label: times[k],
      a: x[metric.value],
      b: pool.methods[other.value][k][metric.value],
      delta: diff(x, metric.value, other.value),
    }
  })
  const scale = Math.max(1e-8, ...values.flatMap((x) => [Math.abs(x.a.mean ?? 0), Math.abs(x.b.mean ?? 0)]))
  const bar = (n: number | null) => {
    const size = (Math.abs(n ?? 0) * 50) / scale
    return { width: size + '%', left: (n != null && n < 0 ? 50 - size : 50) + '%' }
  }
  return values.map((x) => ({ ...x, first: bar(x.a.mean), second: bar(x.b.mean) }))
})
const issues = computed(() => {
  const flags = result.value?.checks
  if (!flags) return ''
  return [!flags.stress && '加压收益', !flags.zero && '滞留折零', !flags.risk && '最深回撤']
    .filter(Boolean)
    .join('、')
})
const audit = computed(() =>
  cuts.flatMap((key) => {
    const s = value.value?.scopes[key]
    if (!s) return []
    const checks = s.tests[horizon.value].checks
    return [{ key, end: s.asOf, checks, retained: s.retained }]
  }),
)
const subtitle = computed(() => labels[market.value] + ' · ' + horizon.value + ' 日')
const same = computed(
  () =>
    scope.value === '2016' && sample.value?.start === value.value?.scopes.full?.tests[horizon.value].start,
)
const duplicate = computed(() => other.value === 'duplicate')
const baseline = computed(() => descriptions[other.value])
const tip = computed(() => {
  if (other.value === 'rolling')
    return '原滚动用 29 项量价特征。拆分组增加过去 5、20、63 日的隔夜和日内涨跌，其他条件相同。'
  if (duplicate.value)
    return '同样增加 6 项特征，每个窗口将收盘至收盘的涨跌重复两次，用来排除单纯增加动量权重的影响。'
  return '量价融合使用规则与树模型。两种方法均不含新闻、财报及个人预算，不能当作已发布计划的收益。'
})
watch(value, (v) => {
  if (v && !v.scopes[scope.value]) scope.value = 'wide'
})
watch([market, horizon, scope, choice, book], () => {
  showPaths.value = false
})
watch([market, scope], () => {
  ledger.value = 'base'
})
watch(job, (j, before) => {
  if (
    before?.running &&
    !j?.running &&
    j?.action === 'sorting_sessions' &&
    j.done.some((r) => r.market === market.value)
  )
    retry()
})
function run() {
  startTask(() => api.maintain(market.value, 'sorting_sessions', 0, active.value.id))
}
function flag(v?: boolean | null) {
  return v == null ? '—' : v ? '通过' : '未通过'
}
function download() {
  const s = sample.value
  const v = value.value
  if (!s || !v) return
  const title = [
    labels[market.value],
    horizon.value + '日',
    windows[scope.value],
    cases[choice.value],
    accounts[book.value],
  ]
  csv(
    ['时段起点', ...title, s.end].join('-'),
    [
      '市场',
      '持有周期',
      '窗口',
      '组合',
      '结算',
      '截面日期',
      '首次开盘',
      '末次收盘',
      '完整轮数',
      '有信号轮数',
      '方法',
      '常规年化',
      '加压年化',
      '滞留折零年化',
      '常规最大回撤',
      '期末滞留数',
      '进入数',
      '并购计入数',
      '价格指数年化',
      v.fund + '加压年化',
      '常规往返基点',
      '额外往返基点',
    ],
    s.offsets.flatMap((r) =>
      methods.map((k) => [
        ...title,
        r.start,
        r.entry,
        r.end,
        r.cycles,
        r.signals,
        descriptions[k],
        ...r.arms[book.value][choice.value][k],
        r.index,
        r.fund,
        v.cost,
        v.extra,
      ]),
    ),
  )
}
function downloadRanks() {
  const s = sample.value
  if (!s) return
  const title = [labels[market.value], horizon.value + '日', windows[scope.value], s.start, s.end]
  const info = (kind: Metric) => (kind === 'ic' ? '秩相关' : '首尾对数差（基点）')
  csv(
    ['分段排名', ...title].join('-'),
    [
      '市场',
      '周期',
      '窗口',
      '首个信号',
      '最晚到期',
      '阶段',
      '标签',
      '比较',
      '有效日数',
      '均值',
      '区间下界',
      '区间上界',
    ],
    fields.flatMap((k) =>
      (['ic', 'spread'] as Metric[]).flatMap((kind) => {
        const stats = s.pool.methods,
          scale = kind === 'ic' ? 1 : 1e4
        const list = [
          ...methods.map((m) => ({ name: descriptions[m], d: stats[m][k][kind] })),
          ...controls.map((c) => ({ name: '拆分减' + descriptions[c], d: diff(stats.split[k], kind, c) })),
        ]
        return list.map(({ name, d }) => [
          ...title,
          times[k],
          info(kind),
          name,
          d.n,
          d.mean == null ? null : d.mean * scale,
          d.interval && d.interval[0] * scale,
          d.interval && d.interval[1] * scale,
        ])
      }),
    ),
  )
}
</script>
<template>
  <div class="sessions">
    <section class="card session-panel" aria-label="隔夜和日内检验">
      <header class="between wrap">
        <div>
          <h2 class="title-icon">
            <ChartNoAxesCombined />
            隔夜和日内分开看，选股会更准吗？
          </h2>
          <p>{{ subtitle }} · 按成分与日期重放量价信号，结果仅供研究</p>
        </div>
        <div class="rows wrap">
          <button class="btn" :disabled="loading || job?.running" @click="run">
            <RefreshCw :class="{ spin: running }" />
            {{ running ? '正在检验' : value ? '在本机重算' : '开始本机检验' }}
          </button>
        </div>
      </header>
      <div v-if="loading" class="empty">正在读取本机时段检验</div>
      <div v-else-if="error" class="hint caution">
        {{ error }}
        <button class="link" @click="retry">重试</button>
      </div>
      <div v-else-if="!value" class="empty">
        <ChartNoAxesCombined />
        <h3>{{ running ? '正在比较四种排序' : '本市场还没有时段检验' }}</h3>
        <p>
          在本机检验 5 日和 63
          日的排名及组合回报，可能需要十几分钟。可中途停止，保留原结果。历史成分缺失时只看当前池。
        </p>
        <button class="link" @click="go('sources')">
          检查资料覆盖
          <ArrowRight />
        </button>
      </div>
      <template v-else-if="sample && result && target && relative && holding">
        <div v-if="value.stale || value.note" class="hint caution session-note">
          <TriangleAlert />
          <span>
            {{ value.stale ? '行情或方法已更新，这份检验使用 ' + value.asOf + ' 的版本。' : ''
            }}{{ value.note }}
          </span>
        </div>
        <div class="between wrap session-filter">
          <div class="switch periods" role="group" aria-label="时段检验样本">
            <button
              v-for="k in cuts"
              :key="k"
              :disabled="!value.scopes[k]"
              :aria-pressed="scope === k"
              @click="scope = k"
            >
              {{ windows[k] }}
            </button>
          </div>
          <div class="opts">
            <select v-model="choice" aria-label="组合构成">
              <option v-for="(desc, key) in cases" :key="key" :value="key">{{ desc }}</option>
            </select>
            <select v-if="sample.arms.lag5" v-model="ledger" aria-label="并购情形">
              <option v-for="(desc, key) in accounts" :key="key" :value="key">{{ desc }}</option>
            </select>
            <select v-model="other" aria-label="参考排序">
              <option v-for="key in controls" :value="key" :key="key">对比{{ descriptions[key] }}</option>
            </select>
          </div>
        </div>
        <div class="between wrap stamps">
          <span>
            {{ sample.start }} 至 {{ sample.end }}
            <span v-if="scope === 'wide'">· 现有股票回看，含存续偏差</span>
            <span v-else-if="same">· 与全期重合</span>
            <span v-else>· 当时成分</span>
            {{ tape?.retained ? ' · 沿用历史记录' : '' }}
          </span>
          <b :class="{ caveat: !value.passed[horizon] || value.stale }">
            {{
              value.stale
                ? '待复核'
                : value.passed[horizon]
                  ? '通过历史条件 · 待前瞻检验'
                  : '未通过全部条件 · 保留原评分'
            }}
          </b>
        </div>
        <div class="main-kpis" aria-live="polite">
          <div>
            <small>持有期排名相关性</small>
            <strong>{{ reading(sample.pool.methods.split.holding.ic.mean, 'ic') }}</strong>
            <span>
              比{{ baseline }}
              <b :class="tone(holding.mean)">{{ reading(holding.mean, 'ic') }}</b>
            </span>
          </div>
          <div>
            <small>加压年化中位数</small>
            <strong :class="tone(target.stress)">{{ pct(target.stress) }}</strong>
            <span>{{ baseline }} {{ pct(result.methods[other].stress) }}</span>
          </div>
          <div>
            <small>同起点年化差中位数</small>
            <strong :class="tone(relative.med)">{{ pp(relative.med) }}</strong>
            <span>领先{{ baseline }} {{ relative.wins }} / {{ relative.n }} 组</span>
          </div>
          <div>
            <small>常规成本下最深回撤</small>
            <strong>{{ pct(target.drawdown) }}</strong>
            <span>{{ baseline }} {{ pct(result.methods[other].drawdown) }}</span>
          </div>
        </div>
        <p class="explain">
          <Info />
          <span>大字为拆分组。{{ tip }} 年化差先按同一起点相减，再取中位数，单位为百分点（pp）。</span>
        </p>
      </template>
    </section>

    <template v-if="!loading && !error && value && sample && result && target && holding">
      <section class="card session-panel">
        <header class="between wrap">
          <div>
            <h2>涨跌发生在哪个时段</h2>
            <p>
              完整报价 {{ num(sample.pool.seen, 0) }} / {{ num(sample.pool.eligible, 0) }} 条 ·
              {{ num(sample.pool.sessions, 0) }} 个信号日
            </p>
          </div>
          <div class="rows wrap">
            <div class="switch" role="group" aria-label="分段指标">
              <button :aria-pressed="metric === 'ic'" @click="metric = 'ic'">排名相关性</button>
              <button :aria-pressed="metric === 'spread'" @click="metric = 'spread'">首尾差</button>
            </div>
            <button class="btn" @click="downloadRanks">
              <ArrowDownToLine />
              导出分段
            </button>
          </div>
        </header>
        <div class="legend">
          <span>
            <i />
            拆分时段
          </span>
          <span>
            <i class="blue" />
            {{ baseline }}
          </span>
          <span class="tail">
            {{ metric === 'ic' ? '每日秩相关均值，越高越一致' : '前 10% 减后 10% · 对数差（基点）' }}
          </span>
        </div>
        <div class="stage-labels stages">
          <span>价格阶段</span>
          <span>
            低于零
            <span>高于零</span>
          </span>
          <span>拆分时段</span>
          <span>{{ baseline }}</span>
          <span>配对差</span>
          <span>差的 95% 区间</span>
        </div>
        <div v-for="r in averages" :key="r.k" class="stages stage-row" :class="r.k">
          <div class="stage-name">
            {{ r.label }}
            <small v-if="r.k === 'gap'">买入前</small>
            <small v-else-if="r.k === 'holding'">首开至到期</small>
          </div>
          <div aria-hidden="true" class="bar-track">
            <i :style="r.first" />
            <i class="blue" :style="r.second" />
          </div>
          <b>{{ reading(r.a.mean, metric) }}</b>
          <span class="old">{{ reading(r.b.mean, metric) }}</span>
          <span class="add" :class="tone(r.delta.mean)">{{ reading(r.delta.mean, metric) }}</span>
          <div class="confidence">
            <span>配对差区间</span>
            {{ bounds(r.delta, metric) }}
            <small>· {{ num(r.delta.n, 0) }} 日</small>
          </div>
        </div>
        <p class="explain">
          <Info />
          <span>
            开盘前的跳空无法在次日开盘买入后获得。持有期从首日开盘算到原定到期收盘。{{
              metric === 'ic'
                ? '相关性不能相加，也不代表盈利概率。'
                : '同日的首日日内和首收至到期两段可以相加。1 基点等于 0.01 个百分点。'
            }}
            这里只看全池，不扣交易成本。
          </span>
        </p>
      </section>

      <section class="card session-panel">
        <header class="between wrap">
          <div>
            <h2>{{ cases[choice] }}的模拟收益与回撤</h2>
            <p>
              模拟往返 {{ value.cost }} 基点，再加压 {{ value.extra }} 基点 · {{ accounts[book] }} ·
              {{ horizon }} 组起点
            </p>
          </div>
          <button class="btn" @click="download">
            <ArrowDownToLine />
            导出起点
          </button>
        </header>
        <div class="table-box" tabindex="0" role="region" aria-label="四种排序组合结果">
          <table>
            <thead>
              <tr>
                <th>量价排序</th>
                <th>常规年化</th>
                <th>加压年化</th>
                <th>滞留折零</th>
                <th>最深回撤</th>
                <th>进入次数</th>
                <th>最多滞留</th>
                <th v-if="book === 'lag5'">并购计入</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="k in methods" :key="k" :class="{ subject: k === 'split', compare: k === other }">
                <th>{{ descriptions[k] }}</th>
                <td>{{ pct(result.methods[k].regular) }}</td>
                <td :class="tone(result.methods[k].stress)">
                  <b>{{ pct(result.methods[k].stress) }}</b>
                </td>
                <td>{{ pct(result.methods[k].zero) }}</td>
                <td>{{ pct(result.methods[k].drawdown) }}</td>
                <td>{{ num(result.methods[k].entered, 0) }}</td>
                <td>{{ num(result.methods[k].held, 0) }}</td>
                <td v-if="book === 'lag5'">{{ num(result.methods[k].credited, 0) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="lines">
          <p>
            年化和次数取各起点中位数。滞留折零将期末未卖出的资产按零计，加压费用不变。回撤为常规费用下最差起点。
          </p>
          <p v-if="choice === 'ceiling'">
            按开盘上沿预定连续股数，高开超上沿时留现金。低开到区间外仍按规则尝试进入，不用盘后表现替换。
          </p>
          <p v-if="book === 'lag5'">
            仅按已核对的并购条款试算，延后五个交易日计入。未核实的退出仍按原账本处理。
          </p>
        </div>
        <h3>拆分组能否领先其他方法</h3>
        <div class="versus">
          <div v-for="c in peers" :key="c" :class="{ picked: c === other }">
            <span>{{ c === 'index' ? value.index : c === 'fund' ? value.fund : descriptions[c] }}</span>
            <b :class="tone(result.changes.stress[c]?.med)">{{ pp(result.changes.stress[c]?.med) }}</b>
            <small v-if="result.changes.stress[c]">
              领先 {{ result.changes.stress[c]?.wins }} / {{ result.changes.stress[c]?.n }} 组
            </small>
            <small v-else>无同日数据</small>
          </div>
        </div>
        <p class="explain">
          <Info />
          <span>
            按起点配对的加压年化差。价格指数不计费用，复权基金计一次往返加压费用，仅纳入可核对的同日起点。起点大量重叠，领先组数不能换算成未来胜率。
          </span>
        </p>
        <div class="path-footer between wrap">
          <span :class="{ caveat: issues }">
            {{ issues ? '本组未通过 · ' + issues : '本组收益与回撤条件均通过' }}
          </span>
          <button class="link" :aria-expanded="showPaths" @click="showPaths = !showPaths">
            {{ showPaths ? '收起' : '查看' }} {{ horizon }} 个起点
            <ChevronDown :class="{ turn: showPaths }" />
          </button>
        </div>
        <div
          v-if="showPaths"
          class="table-box offsets"
          role="region"
          tabindex="0"
          aria-label="每个起点的加压结果"
        >
          <table>
            <thead>
              <tr>
                <th>首个开盘</th>
                <th>末次收盘</th>
                <th>有信号 / 总轮数</th>
                <th>拆分加压</th>
                <th>{{ baseline }}</th>
                <th>同起点差</th>
                <th>{{ value.index }}</th>
                <th>{{ value.fund }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in sample.offsets" :key="r.start">
                <th>{{ r.entry }}</th>
                <td>{{ r.end }}</td>
                <td>{{ r.signals }} / {{ r.cycles }}</td>
                <td>{{ pct(r.arms[book][choice].split[1]) }}</td>
                <td>{{ pct(r.arms[book][choice][other][1]) }}</td>
                <td :class="tone(r.arms[book][choice].split[1] - r.arms[book][choice][other][1])">
                  {{ pp(r.arms[book][choice].split[1] - r.arms[book][choice][other][1]) }}
                </td>
                <td>{{ pct(r.index) }}</td>
                <td>{{ pct(r.fund) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <section class="card session-panel">
        <details>
          <summary>
            完整检验条件与各窗口结果
            <ChevronDown />
          </summary>
          <div class="table-box" tabindex="0" role="region" aria-label="时段信号的采用条件">
            <table>
              <thead>
                <tr>
                  <th>样本</th>
                  <th>行情截至</th>
                  <th>持有期相关性</th>
                  <th>区间下界</th>
                  <th>三种组合</th>
                  <th v-if="market === 'us'">并购情形</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in audit" :key="r.key">
                  <th>{{ windows[r.key] }}</th>
                  <td>{{ r.end }}{{ r.retained ? ' · 沿用' : '' }}</td>
                  <td>{{ flag(r.checks.gain) }}</td>
                  <td>{{ flag(r.checks.bounds) }}</td>
                  <td>{{ flag(r.checks.base) }}</td>
                  <td v-if="market === 'us'">{{ flag(r.checks.lag5) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <ol>
            <li>
              每个窗口的平均持有期相关性需同时高于原滚动和重复总涨跌。全期两项差值的 95% 区间下界还需高于零。
            </li>
            <li>
              三种组合均需在加压和滞留折零后，各自在多数起点超过其余三种排序与价格指数。最深回撤不能比其他排序更深。基金仅作补充。美股成分还要通过并购情形。
            </li>
            <li>
              完整的四个窗口需同步更新。当前池从 2025 年起，历史成分全期可能与 2016
              年起重合。并未对多个试验做显著性校正，全部通过仍需前瞻核对。
            </li>
            <li>
              按每日排名与后续对数涨跌计算秩相关。全池至少 90% 有效才计入，首尾差则要求两端各有
              90%。区间按连续 {{ horizon === '5' ? 20 : 126 }} 个交易日为一块，重复抽样 2,000
              次。有效天数不足四块时留空。
            </li>
          </ol>
        </details>
      </section>
    </template>
  </div>
</template>
<style scoped src="./session-study.css"></style>
