<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  AlertTriangle,
  ArrowRight,
  ChartColumn,
  ChevronDown,
  Download,
  Layers,
  RefreshCw,
  ShieldCheck,
} from '@lucide/vue'
import { api } from '../api'
import { resource } from '../data'
import { labels, num, pct, tone } from '../format'
import { active, horizon, job, market, startTask } from '../state'
import { windows, accounts, cases, cuts, type Case, type Ledger, type Scope } from '../sessionStudy'
import {
  bound,
  checks,
  controls,
  delta,
  details,
  downloadEstimates,
  downloadOutcomes,
  hypotheses,
  names,
  ordered,
  type Method,
  type Metric,
  type Rule,
  type Target,
} from '../outcomeStudy'
import OutcomeCalibration from './OutcomeCalibration.vue'

const { value, error, loading, retry } = resource(api.sortingOutcomes)
const scope = ref<Scope>('full')
const strategy = ref<Target>('joint')
const book = ref<Ledger>('base')
const choice = ref<Case>('five')
const metric = ref<Metric>('stress')
const topic = ref<'selection' | 'paths' | 'calibration'>('selection')
const pathOpen = ref(false)
const focus = ref<Method>('joint')
const running = computed(
  () => job.value?.running && job.value.market === market.value && job.value.action === 'sorting_outcomes',
)
const segment = computed(() => value.value?.scopes[scope.value])
const current = computed(() => segment.value?.tests[horizon.value])
const restricted = computed(() => !!(value.value?.stale || segment.value?.retained))
const mayPass = computed(() => !restricted.value && value.value?.passed[horizon.value]?.[strategy.value])
const observation = computed(() => current.value?.leaders[strategy.value])
const base = computed(() => current.value?.leaders.blend)
const pair = computed(() => observation.value?.common)
const namesOfPeers = { ...names, index: '价格指数', fund: '分红调整基金' }
const columns = { stress: '加压年化', regular: '常规年化', zero: '滞留折零年化' } as const
const metricIndex = { regular: 0, stress: 1, zero: 2 } as const
const modes = { selection: '前五达标与盈亏', paths: '组合收益与回撤', calibration: '概率校验' } as const
const share = (n?: number | null) => pct(n, 2, false, false)
const result = computed(() => current.value?.arms[book.value]?.[choice.value])
const balances = computed(() => result.value?.targets[strategy.value])
const matches = computed(() =>
  controls(strategy.value)
    .map((k) => ({
      k,
      label: namesOfPeers[k],
      data: balances.value?.changes[metric.value][k],
    }))
    .filter((x) => x.k !== 'fund' || metric.value === 'stress'),
)
const checksByScope = computed(() =>
  cuts.flatMap((key) => {
    const s = value.value?.scopes[key]
    if (!s) return []
    const parts = s.tests[horizon.value].checks[strategy.value]
    const failed = (Object.keys(parts) as Rule[]).filter((k) => parts[k] === false).map((k) => checks[k])
    return [{ key, label: windows[key], retained: s.retained, end: s.asOf, failed }]
  }),
)
const chosen = computed(() => current.value?.leaders[focus.value])
const impact = computed(() => {
  const z = pair.value
  if (!z) return []
  const a = z.control,
    b = z.tested
  return [
    { label: '净赚且跑赢', left: a.rate, right: b.rate, hint: '按单股统计', fmt: share },
    { label: '每笔平均盈亏', left: a.mean, right: b.mean, hint: '同日完整前五', fmt: pct },
    { label: '最差 5% 均值', left: a.tail, right: b.tail, hint: '按单笔亏损看风险', fmt: pct },
  ]
})
const showSummary = computed(() => {
  if (!pair.value) return '双方均为完整五只的共同日期不足。'
  const { hit, net, control, tested } = pair.value
  if ((hit.mean ?? 0) > 0 && tested.tail < control.tail) return '达标比例更高，最差 5% 的平均表现却更弱。'
  if ((hit.mean ?? 0) > 0 && (net.mean ?? 0) <= 0) return '达标比例更高，每笔平均盈亏没有同步改善。'
  if ((hit.mean ?? 0) <= 0 && (net.mean ?? 0) < 0) return '达标比例没有提高，每笔平均结果也偏低。'
  return '单笔观察可能重叠，组合表现需要核对交易成本与退出限制。'
})
const mName = computed(() => names[strategy.value])
const overlap = computed(
  () =>
    scope.value === '2016' && value.value?.scopes.full?.tests[horizon.value].first === current.value?.first,
)
watch(value, (v) => {
  if (v && !v.scopes[scope.value]) scope.value = 'wide'
})
watch([market, scope], () => {
  book.value = 'base'
})
watch(strategy, () => {
  focus.value = strategy.value
})
watch([market, horizon, scope, choice, book, topic], () => {
  pathOpen.value = false
})
watch(current, (v) => {
  if (!v?.arms.lag5) book.value = 'base'
})
watch(job, (j, before) => {
  if (
    before?.running &&
    !j?.running &&
    j?.action === 'sorting_outcomes' &&
    j.done.some((r) => r.market === market.value)
  )
    retry()
})
function run() {
  startTask(() => api.maintain(market.value, 'sorting_outcomes', 0, active.value.id))
}
function flag(v: boolean) {
  return v ? '通过' : '未通过'
}
function inspect(k: Method) {
  focus.value = k
  if (k === 'matched' || k === 'joint') strategy.value = k
}
function showMain() {
  choice.value = 'five'
  book.value = 'base'
  metric.value = 'stress'
  focus.value = strategy.value
  topic.value = 'paths'
}
const primary = computed(() => current.value?.arms.base.five.methods)
</script>

<template>
  <div class="outcomes">
    <header class="card analysis-card overview">
      <div class="between wrap outcome-title">
        <div>
          <h2>
            <ChartColumn />
            命中与收益
            <small>{{ labels[market] }} · {{ horizon }} 日</small>
          </h2>
          <p>比较扣费后赚钱且跑赢指数的次数、单笔盈亏和组合回撤。只检验量价，不计财报与新闻。</p>
        </div>
        <button class="btn" :disabled="!!job?.running || !!active.coverage?.provisional" @click="run">
          <RefreshCw :class="{ spin: running }" />
          {{ running ? '本机检验中' : '在本机重算' }}
        </button>
      </div>
      <p v-if="error" class="warn" role="alert">
        {{ error }}
        <button class="link" @click="retry">重试</button>
      </p>
      <div v-else-if="loading" class="empty">正在读取本地结果</div>
      <div v-else-if="!value" class="empty">
        {{ running ? '正在按日期滚动检验' : '本市场尚未检验。可在本机用已保存的历史数据重算。' }}
      </div>
      <template v-else-if="segment && current">
        <div class="between wrap filters">
          <div class="pair-toggle" role="group" aria-label="检验的选股方法">
            <button
              v-for="(s, key) in hypotheses"
              :key="key"
              :aria-pressed="strategy === key"
              @click="strategy = key"
            >
              {{ s }}
            </button>
          </div>
          <div class="range-toggle" role="group" aria-label="选股检验范围">
            <button
              v-for="key in cuts"
              :key="key"
              :aria-pressed="scope === key"
              :disabled="!value.scopes[key]"
              @click="scope = key"
            >
              {{ windows[key] }}
            </button>
          </div>
        </div>
        <div class="study-caption between wrap">
          <span>{{ details[strategy] }}</span>
          <small>观察日 {{ current.first }} — {{ current.last }}</small>
        </div>
        <div class="info-row" v-if="restricted" role="status">
          <AlertTriangle />
          {{ value.stale ? '行情已更新，当前显示旧测试。' : '历史成分暂未重算，显示保留记录。' }} 结果截至
          {{ segment.asOf }}，重算后可导出。
        </div>
        <p v-if="overlap">本市场这段样本与历史全期起点相同，两次结果不能作为两份独立证据。</p>
        <p v-else-if="scope === 'wide'">当前池只包含今天仍在研究范围内且有足够历史的股票，存在存续偏差。</p>
        <p v-if="value.note">{{ value.note }}</p>
      </template>
    </header>
    <template v-if="value && segment && current && pair !== undefined">
      <div class="outcome-tabs" role="group" aria-label="命中与收益明细">
        <button v-for="(text, key) in modes" :key="key" :aria-pressed="topic === key" @click="topic = key">
          {{ text }}
        </button>
      </div>
      <section class="card analysis-card selections" v-if="topic === 'selection'">
        <header class="between wrap">
          <h3>
            量价融合
            <ArrowRight />
            {{ mName }}
            <small>同日完整前五</small>
          </h3>
          <span class="sample">
            <Layers />
            {{ num(pair?.days || 0, 0) }} / {{ num(current.pool.eligible, 0) }} 个信号日
          </span>
        </header>
        <template v-if="pair && observation && base">
          <div class="outcome-metrics">
            <div v-for="row in impact" :key="row.label">
              <div class="between">
                <h4>{{ row.label }}</h4>
                <small>{{ row.hint }}</small>
              </div>
              <span class="reading">
                <b>{{ row.fmt(row.left) }}</b>
                <ArrowRight />
                <strong>{{ row.fmt(row.right) }}</strong>
              </span>
              <span :class="tone(row.right - row.left)" title="差值按未四舍五入的数据计算">
                {{ delta(row.right - row.left) }}
              </span>
            </div>
          </div>
          <div class="conclusion">
            <span aria-live="polite">{{ showSummary }}</span>
            <span v-if="primary" class="combo-rate">
              <small>前五等额 · 加压年化中位</small>
              <b :class="tone(primary.blend.stress)">{{ pct(primary.blend.stress) }}</b>
              <ArrowRight />
              <b :class="tone(primary[strategy].stress)">{{ pct(primary[strategy].stress) }}</b>
            </span>
            <button class="link" @click="showMain">
              核对组合表现
              <ArrowRight />
            </button>
          </div>
          <div class="outcome-split">
            <article>
              <h4>每笔盈亏构成</h4>
              <div class="parts" v-for="k in ['control', 'tested'] as const" :key="k">
                <div class="part-head between">
                  <b>{{ k === 'control' ? '量价融合' : mName }}</b>
                  <span>正收益占 {{ share(pair[k].positive) }}</span>
                </div>
                <div class="part-bar">
                  <i class="gain" :style="{ width: 100 * pair[k].positive + '%' }"></i>
                </div>
                <div class="part-items">
                  <span>
                    赚钱时平均
                    <b class="up">{{ pct(pair[k].positiveMean) }}</b>
                  </span>
                  <span>
                    未赚钱平均
                    <b class="down">{{ pct(pair[k].otherMean) }}</b>
                  </span>
                </div>
              </div>
              <p>
                达标率与每笔盈亏差值的 95% 区间分别为 {{ bound(pair.hit) }}、{{
                  bound(pair.net)
                }}
                个百分点。按 {{ horizon === '5' ? 20 : 126 }} 个交易日一组抽取 2,000 次，描述历史差异。
              </p>
            </article>
            <article>
              <h4>选中的股票有什么变化</h4>
              <div class="comparison">
                <div>
                  <span>前五均值</span>
                  <span>量价融合</span>
                  <span>{{ mName }}</span>
                </div>
                <div>
                  <span>20 日年化波动</span>
                  <b>{{ share(base.exposure.volatility.mean) }}</b>
                  <b>{{ share(observation.exposure.volatility.mean) }}</b>
                </div>
                <div>
                  <span>波动分位</span>
                  <b>{{ share(base.exposure.risk.mean) }}</b>
                  <b>{{ share(observation.exposure.risk.mean) }}</b>
                </div>
                <div>
                  <span>成交额分位</span>
                  <b>{{ share(base.exposure.liquidity.mean) }}</b>
                  <b>{{ share(observation.exposure.liquidity.mean) }}</b>
                </div>
                <div>
                  <span>能核对到期价</span>
                  <b>{{ share(base.seen / base.total) }}</b>
                  <b>{{ share(observation.seen / observation.total) }}</b>
                </div>
              </div>
              <p>
                每天平均重合
                {{ num(observation.overlap) }}
                只。波动和成交额使用当日全体可选股票的分位，越大越靠前。这里统计全部入选日。
              </p>
            </article>
          </div>
          <details class="outcome-def">
            <summary>
              <ChevronDown />
              日期、费用与缺失样本
            </summary>
            <p>
              {{ pair.days }} 个共同信号日，各 {{ num(pair.days * 5, 0) }} 笔。次日开盘至第
              {{ horizon }} 个交易日收盘，个股收益含往返
              {{ value.cost + value.extra }} 基点，买卖各半。每笔对照同期{{
                value.index
              }}价格变化。两边各五只都有结果才进入顶部比较。不同日期的持有期可能重叠。最差 5%
              取所有单笔净变动的左尾均值，边界不足一笔时按比例纳入。
            </p>
            <p>
              若把所有缺失都视为失败或成功，按全部信号的股票记录计算，量价融合达标率介于
              {{ share(base.bounds[0]) }} 与 {{ share(base.bounds[1]) }}，{{ mName }}介于
              {{ share(observation.bounds[0]) }} 与 {{ share(observation.bounds[1]) }}。
            </p>
            <p>
              分组时按 20 日年化波动的低、中、高三档和 20
              日成交额中位数的两档匹配名额。缺失另分一组。组内仍有波动和成交额差异。个股复权与价格指数口径不同。
            </p>
          </details>
        </template>
        <p v-else>没有共同的完整前五，单笔差异留空。仍可查看带有交易限制的组合和全池概率。</p>
      </section>
      <section v-else-if="topic === 'paths' && result && balances && chosen" class="card analysis-card paths">
        <header class="between wrap">
          <div>
            <h3>组合收益与回撤</h3>
            <p>{{ current.start }} — {{ current.end }} · {{ horizon }} 个错开起点 · 收益取中位，回撤取最深</p>
          </div>
          <div class="options">
            <select class="field" v-model="book" v-if="current.arms.lag5" aria-label="事件结算情形">
              <option v-for="(label, k) in accounts" :key="k" :value="k">{{ label }}</option>
            </select>
            <select class="field" v-model="choice" aria-label="模拟持股方案">
              <option v-for="(label, k) in cases" :key="k" :value="k">{{ label }}</option>
            </select>
            <button
              class="btn"
              :disabled="restricted"
              @click="downloadOutcomes(value, horizon, scope, book, choice)"
            >
              <Download />
              导出起点
            </button>
          </div>
        </header>
        <div class="outcome-split">
          <article>
            <div class="account-list" role="group" aria-label="七组排序账本">
              <div class="account-cells">
                <span>量价排序</span>
                <span>常规年化</span>
                <span>加压年化</span>
                <span>滞留折零</span>
                <span>最深回撤</span>
              </div>
              <button
                v-for="k in ordered"
                :key="k"
                class="account-cells"
                :aria-pressed="focus === k"
                @click="inspect(k)"
              >
                <b>{{ names[k] }}</b>
                <span
                  v-for="field in ['regular', 'stress', 'zero', 'drawdown'] as const"
                  :key="field"
                  :class="tone(result.methods[k][field])"
                >
                  {{ pct(result.methods[k][field]) }}
                </span>
              </button>
            </div>
            <div class="focus-caption">
              <b>{{ names[focus] }}</b>
              <span>{{ details[focus] }}</span>
              <p>
                入场中位 {{ num(result.methods[focus].entered, 0) }} 次，期末最多滞留
                {{ num(result.methods[focus].held, 0) }} 只。
                <template v-if="book === 'lag5'">
                  并购到账中位 {{ num(result.methods[focus].credited, 0) }} 次。
                </template>
              </p>
            </div>
          </article>
          <article>
            <h4>{{ mName }}跑赢几个起点</h4>
            <div class="metric-toggle" role="group" aria-label="起点比较费用">
              <button v-for="(label, k) in columns" :key="k" :aria-pressed="metric === k" @click="metric = k">
                {{ label }}
              </button>
            </div>
            <div class="match-list">
              <div>
                <span>参照</span>
                <span>跑赢 / 可比</span>
                <span>差值中位</span>
              </div>
              <div v-for="{ k, data, label } in matches" :key="k">
                <span>{{ label }}</span>
                <span v-if="data" class="match-track">
                  {{ data.wins }} / {{ data.n }}
                  <i><i :style="{ width: (100 * data.wins) / data.n + '%' }"></i></i>
                </span>
                <span v-else>缺同日价格</span>
                <b :class="tone(data?.med)">{{ data ? num(100 * data.med, 2, true) + ' pp' : '—' }}</b>
              </div>
            </div>
            <p>
              每个起点使用同一天进出，再取差值中位。pp
              表示百分点。持有区间相互重叠，起点数不能当作独立样本数。仅在加压时列出有对应日期的基金。
            </p>
          </article>
        </div>
        <div class="check-strip">
          <b>{{ mName }} · {{ cases[choice] }}</b>
          <span
            v-for="(label, k) in { stress: '加压', zero: '滞留折零', risk: '最深回撤' }"
            :key="k"
            :class="balances.checks[k] ? 'pass' : 'warn'"
          >
            {{ label }} {{ flag(balances.checks[k]) }}
          </span>
        </div>
        <p>
          常规往返 {{ value.cost }} 基点，加压多收
          {{ value.extra }}
          基点。折零按加压情形把期末仍无法卖出的证券剩余价值记为零。回撤使用常规成本逐日净值。指数按价格计算，{{
            value.fund
          }}
          使用分红调整价格并计入加压费用。前五限上沿只检查开盘上限，不能代表实际计划成交。
        </p>
        <button class="link show-paths" :aria-expanded="pathOpen" @click="pathOpen = !pathOpen">
          <ChevronDown />
          {{ pathOpen ? '收起' : '逐一核对' }}{{ horizon }} 个起点
        </button>
        <div v-if="pathOpen" class="offsets">
          <div class="offset-title">{{ accounts[book] }} · {{ cases[choice] }} · {{ columns[metric] }}</div>
          <div class="offset-row">
            <span>起始观察日</span>
            <span>到期日</span>
            <span>量价融合</span>
            <span>{{ mName }}</span>
            <span>价格指数</span>
          </div>
          <div v-for="r in current.offsets" :key="r.start" class="offset-row">
            <span :title="'首次开盘 ' + r.entry">{{ r.start }}</span>
            <span>{{ r.end }}</span>
            <b>{{ pct(r.arms[book][choice].blend[metricIndex[metric]]) }}</b>
            <b :class="tone(r.arms[book][choice][strategy][metricIndex[metric]])">
              {{ pct(r.arms[book][choice][strategy][metricIndex[metric]]) }}
            </b>
            <span>{{ pct(r.index) }}</span>
          </div>
        </div>
      </section>
      <OutcomeCalibration
        v-else-if="topic === 'calibration'"
        :pool="current.pool"
        :archive="scope !== 'wide'"
        :disabled="restricted"
        @download="downloadEstimates(value, horizon, scope)"
      />
      <section class="card analysis-card gate">
        <header class="between wrap">
          <h3>
            <ShieldCheck />
            {{ mName }} · 跨样本复核
          </h3>
          <span class="decision" :class="mayPass ? 'pass' : 'warn'">
            {{ restricted ? '旧结果待更新' : mayPass ? '需独立样本再验证' : '未满足全部条件' }}
          </span>
        </header>
        <div class="gate-items">
          <div v-for="r in checksByScope" :key="r.key">
            <div class="between wrap">
              <b>{{ r.label }}</b>
              <small>{{ r.end }} {{ r.retained ? '旧档' : '' }}</small>
            </div>
            <p :class="r.failed.length ? 'warn' : 'pass'">
              {{ r.failed.length ? '未通过 ' + r.failed.join('、') : '本段条件满足' }}
            </p>
          </div>
        </div>
        <details class="outcome-def">
          <summary>
            <ChevronDown />
            检验规则和适用范围
          </summary>
          <p>
            只使用历史量价。财报、新闻、政策、个人预算和模拟股数均未纳入。双条件模型取逻辑回归和分类树概率的均值。每个样本都要求前五达标率高于原量价融合，历史全期的差值区间下端也要大于零。
          </p>
          <p v-if="strategy === 'joint'">
            双条件还要求均方误差和对数损失低于相应训练均值，且全期两项改善的区间都高于零。组合与量价融合、原滚动及价格指数比较。
          </p>
          <p v-else>
            同组内挑选还要求平均净盈亏高于原量价融合，足够长的全期差值区间下端为正，最差 5%
            的均值不降低。组合与量价融合、未分组双条件及价格指数比较。
          </p>
          <p>
            三种持股方案按加压年化和滞留折零两项分别考察，超过半数起点要跑赢每个参照，最深回撤不能比两种参照排序更深。美股历史成分另含可核实并购事件延后五个交易日处理。任一项未通过、历史保留旧档或数据未齐时不能通过全部检查。即使通过也须另做前瞻验证，检验不会自动重排计划。
          </p>
        </details>
      </section>
    </template>
  </div>
</template>
<style scoped src="./outcome-study.css"></style>
