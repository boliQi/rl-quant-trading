<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import RankingLog from './RankingLog.vue'
import HoldingTest from './HoldingTest.vue'
import ExitTest from './ExitTest.vue'
import EntryTest from './EntryTest.vue'
import EarningsTest from './EarningsTest.vue'
import {
  ArrowDownToLine,
  ArrowRight,
  ChevronRight,
  FlaskConical,
  Info,
  RefreshCw,
  Scale,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { num, pct, tone } from '../format'
import { active, go, horizon, job, market, startTask, sortingRequest } from '../state'
import {
  caseNames,
  descriptions,
  difference,
  scopeNames,
  titles,
  type Scope,
  type Scenario,
} from '../sorting'

const { value, loading, error, retry } = resource(api.sorting)
const SessionStudy = defineAsyncComponent(() => import('./SessionStudy.vue'))
const OutcomeStudy = defineAsyncComponent(() => import('./OutcomeStudy.vue'))
const RankStability = defineAsyncComponent(() => import('./RankStability.vue'))
const mode = ref<
  'price' | 'reports' | 'forward' | 'duration' | 'exit' | 'entry' | 'sessions' | 'outcomes' | 'stability'
>('price')
const groupDay = ref<string>()
const daysToWatch = ref<string>()
watch(
  sortingRequest,
  (request) => {
    if (request) {
      groupDay.value = request.start === 'groups' ? (request.day ?? '') : undefined
      daysToWatch.value = undefined
      mode.value = request.start === 'groups' ? 'forward' : request.start
      sortingRequest.value = undefined
    }
  },
  { immediate: true },
)
function track(days?: string) {
  groupDay.value = undefined
  daysToWatch.value = days
  mode.value = 'forward'
}
const scope = ref<Scope>('full')
const scenario = ref<Scenario>('ten')
const method = ref(horizon.value === '63' ? 'defensive' : 'equal')
const selection = ref(0)
const hard = ref(false)
const compareTo = ref<'blend' | 'hold'>('blend')
const tape = computed(() => value.value?.scopes[scope.value])
const result = computed(() => tape.value?.tests[horizon.value][scenario.value])
const methodTable = computed(() => result.value?.methods || {})
const selected = computed(() => methodTable.value[method.value])
const issues = computed(() => value.value?.checks[horizon.value][method.value])
const turnover = computed(() => tape.value?.turnover)
const marketTest = computed(() => active.value?.plans[horizon.value]?.items[0]?.comparison?.method)
const running = computed(
  () => job.value?.running && job.value.action === 'sorting' && job.value.market === market.value,
)
const compareLabel = computed(() => (compareTo.value === 'blend' ? '模型融合' : '持有指数'))
const steps = computed(() => {
  const data = result.value
  const item = selected.value
  if (!data || !item) return []
  const series = hard.value ? 'floor' : 'series'
  return data.offsets.map((row, i) => {
    const test = item[series][i]
    const base = compareTo.value === 'blend' ? data.methods.blend[series][i] : row.hold
    return { ...row, test, base, delta: test - base }
  })
})
const point = computed(() => steps.value[selection.value])
const max = computed(() => Math.max(0.00001, ...steps.value.map((v) => Math.abs(v.delta))))
const wins = computed(() => steps.value.filter((v) => v.delta > 0).length)
const range = computed(() => {
  const offsets = result.value?.offsets ?? []
  const cycles = offsets.map((r) => r.cycles)
  const span =
    Math.min(...cycles) === Math.max(...cycles)
      ? String(cycles[0])
      : Math.min(...cycles) + '–' + Math.max(...cycles)
  return {
    start: offsets[0]?.start,
    end: offsets
      .map((r) => r.end)
      .sort()
      .at(-1),
    span,
  }
})
watch(job, (next, last) => {
  if (
    last?.running &&
    next?.action === 'sorting' &&
    !next.running &&
    next.done.some((item) => item.market === market.value)
  )
    retry()
})
watch(value, (report) => {
  if (report && !report.scopes[scope.value]) scope.value = 'wide'
})
watch([horizon, market], () => {
  method.value = horizon.value === '63' ? 'defensive' : 'equal'
})
watch([market, horizon, method, scope, scenario], () => {
  selection.value = 0
  if (method.value === 'blend') compareTo.value = 'hold'
})
function move(e: KeyboardEvent, delta: number) {
  const source = e.currentTarget as HTMLElement
  const node = delta < 0 ? source.previousElementSibling : source.nextElementSibling
  if (node instanceof HTMLButtonElement) node.focus()
}
function run() {
  startTask(() => api.maintain(market.value, 'sorting', 0, active.value.id))
}
function exportResults() {
  const test = result.value,
    source = value.value
  if (!test || !source) return
  csv(
    '排序对照-' +
      market.value +
      '-' +
      horizon.value +
      '日-' +
      scope.value +
      '-' +
      scenario.value +
      '-' +
      tape.value!.asOf,
    [
      '市场',
      '行情截止',
      '范围',
      '持有交易日',
      '名额条件',
      '方法',
      '起点组',
      '起始信号',
      '期末',
      '期数',
      '空仓期数',
      '往返基点',
      '加压基点',
      '加压年化',
      '加压且滞留按零年化',
      '持有价格指数年化',
      '同组融合加压年化',
      '同组融合滞留按零年化',
    ],
    Object.entries(test.methods).flatMap(([key, row]) =>
      test.offsets.map((p, i) => [
        active.value.name,
        tape.value!.asOf,
        scopeNames[scope.value],
        horizon.value,
        caseNames[scenario.value],
        titles[key],
        i + 1,
        p.start,
        p.end,
        p.cycles,
        p.cashOnly,
        source.cost,
        source.extra,
        row.series[i],
        row.floor[i],
        p.hold,
        test.methods.blend.series[i],
        test.methods.blend.floor[i],
      ]),
    ),
  )
}
</script>

<template>
  <div class="between wrap trial-switch">
    <div class="trial-toggle" role="group" aria-label="排序研究内容">
      <button :aria-pressed="mode === 'price'" @click="mode = 'price'">量价排序</button>
      <button :aria-pressed="mode === 'stability'" @click="mode = 'stability'">排名稳定性</button>
      <button :aria-pressed="mode === 'outcomes'" @click="mode = 'outcomes'">命中与收益</button>
      <button :aria-pressed="mode === 'entry'" @click="mode = 'entry'">入场与名次</button>
      <button :aria-pressed="mode === 'duration'" @click="mode = 'duration'">换股间隔</button>
      <button :aria-pressed="mode === 'exit'" @click="mode = 'exit'">失效线</button>
      <button :aria-pressed="mode === 'sessions'" @click="mode = 'sessions'">时段检验</button>
      <button :aria-pressed="mode === 'reports'" @click="mode = 'reports'">财报增量</button>
      <button :aria-pressed="mode === 'forward'" @click="track()">发布后跟踪</button>
    </div>
    <small>
      {{
        mode === 'forward'
          ? '首次开盘前记录 · 按原名单核算'
          : mode === 'stability'
            ? '当期复算 · 不改变本期评分'
            : '历史比较 · 不改变本期评分'
      }}
    </small>
  </div>
  <RankingLog v-if="mode === 'forward'" :initial-days="daysToWatch" :initial-group-day="groupDay" />
  <RankStability v-else-if="mode === 'stability'" />
  <EarningsTest v-else-if="mode === 'reports'" />
  <SessionStudy v-else-if="mode === 'sessions'" />
  <OutcomeStudy v-else-if="mode === 'outcomes'" />
  <template v-else>
    <section class="card sorting-study">
      <header class="sort-head between wrap">
        <div>
          <h2 class="title-icon">
            <FlaskConical />
            {{
              mode === 'entry'
                ? '入场时间与量价名次'
                : mode === 'duration'
                  ? '换股间隔对照'
                  : mode === 'exit'
                    ? '跌破失效线后要提前退出吗？'
                    : '量价排序对照'
            }}
          </h2>
          <p v-if="value && mode === 'duration'">
            {{ value.index }} · 保持 {{ horizon }} 日信号不变，比较不同的持有长度
          </p>
          <p v-else-if="value && mode === 'exit'">
            {{ value.index }} · {{ horizon }} 日 · 同一批前五名，比较两种退出时间
          </p>
          <p v-else-if="value && mode === 'entry'">
            {{ value.index }} · {{ horizon }} 日 · 量价融合前 20 名，沿用信号日确定的到期日
          </p>
          <p v-else-if="value">{{ value.index }} · 持有 {{ horizon }} 个交易日 · 仅用当时可见的量价</p>
          <p v-else>离线比较不同排名，在相同日期和费用下重放每一组候选。</p>
        </div>
        <div class="rows wrap">
          <button v-if="result && mode === 'price'" class="btn" @click="exportResults">
            <ArrowDownToLine />
            导出起点明细
          </button>
          <button class="btn" :disabled="loading || job?.running" @click="run">
            <RefreshCw :class="{ spin: running }" />
            {{ running ? '正在检验' : value ? '在本机重算' : '开始本机检验' }}
          </button>
        </div>
      </header>
      <div v-if="loading" class="empty">正在读取排序对照</div>
      <div v-else-if="error" class="hint caution">
        {{ error }}
        <button class="link" @click="retry">重试</button>
      </div>
      <div class="empty" v-else-if="!value">
        <Scale />
        <h3>{{ running ? '正在按交易日重新生成候选' : '本市场还没有排序对照记录' }}</h3>
        <p>
          用本机日线检验两个周期，通常需要几分钟，可中途停止。若历史成分暂缺，将仅比较当前股票池。不会修改计划或预算。
        </p>
        <button class="link" @click="go('sources')">
          检查资料覆盖
          <ArrowRight />
        </button>
      </div>
      <template v-else-if="tape && result && selected">
        <div v-if="value.stale || value.note" class="hint caution">
          <TriangleAlert />
          <span>
            {{ value.stale ? '本期行情或方法已更新，对照沿用 ' + value.asOf + ' 的量价版本。' : ''
            }}{{ value.note }}
          </span>
        </div>
        <HoldingTest v-if="mode === 'duration'" :report="value" @observe="track" />
        <EntryTest v-else-if="mode === 'entry'" :report="value" />
        <ExitTest v-else-if="mode === 'exit'" :report="value" />
        <template v-else>
          <div class="sort-controls between wrap">
            <div class="tabs" role="group" aria-label="对照股票池">
              <button
                v-for="(name, key) in scopeNames"
                :key="key"
                :class="{ on: scope === key }"
                :aria-pressed="scope === key"
                :disabled="!value.scopes[key]"
                @click="scope = key"
              >
                {{ name }}
              </button>
            </div>
            <select class="field" aria-label="持仓与开盘条件" v-model="scenario">
              <option v-for="(name, key) in caseNames" :key="key" :value="key">{{ name }}</option>
            </select>
          </div>
          <div class="study-meta">
            <span>{{ range.start }} 至 {{ range.end }}</span>
            <span>{{ num(tape.symbols, 0) }} 只档案证券</span>
            <span>{{ horizon }} 个重叠起点 · 每组 {{ range.span }} 期</span>
            <span>原往返 {{ value.cost }} 基点 · 加压至 {{ value.cost + value.extra }} 基点</span>
          </div>
          <p class="scope-warning" v-if="scope === 'wide'">
            按 {{ tape.asOf }} 的证券范围回看 2025
            年以来，仅作敏感性检查。存续至今的股票可能使历史结果偏乐观。
          </p>
          <p class="scope-warning" v-else-if="market === 'hk'">
            恒指早年成分覆盖有限，2023 年 8 月前缺少独立的完整分母。
          </p>
          <p class="scope-warning" v-else-if="market === 'us'">
            增强档案含已退出成分。缺失退市结算时，留意期末滞留资产全部按零计算的结果。
          </p>
          <div class="sort-scroll">
            <table class="sort-table">
              <thead>
                <tr>
                  <th>排名方法</th>
                  <th>常规年化</th>
                  <th class="emphasis">加压年化</th>
                  <th>同组比融合</th>
                  <th>加压胜指数</th>
                  <th>最深回撤</th>
                  <th>滞留按零</th>
                  <th>成交占比</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(row, k) in methodTable"
                  :key="k"
                  :class="{ chosen: method === k }"
                  @click="method = String(k)"
                >
                  <th>
                    <button
                      :title="descriptions[k]"
                      :aria-pressed="method === k"
                      @click.stop="method = String(k)"
                    >
                      <ChevronRight />
                      {{ titles[k] }}
                      <small v-if="k === 'blend'">参照</small>
                      <small v-else-if="k === marketTest">当前</small>
                    </button>
                  </th>
                  <td>{{ pct(row.annual) }}</td>
                  <td class="emphasis">
                    <b :class="tone(row.stress)">{{ pct(row.stress) }}</b>
                  </td>
                  <td :class="tone(row.difference)">
                    {{ k === 'blend' ? '—' : num(row.difference * 100, 2, true) + ' 百分点' }}
                  </td>
                  <td>
                    <span class="wins-track">
                      <i :style="{ width: (100 * row.indexWins) / result.offsets.length + '%' }"></i>
                    </span>
                    {{ row.indexWins }} / {{ horizon }}
                  </td>
                  <td>{{ pct(row.worst, 1) }}</td>
                  <td>{{ pct(row.hard) }}</td>
                  <td>{{ pct(row.fill, 1, false, false) }}</td>
                </tr>
                <tr class="index-line">
                  <th>持有价格指数</th>
                  <td>{{ pct(result.hold) }}</td>
                  <td colspan="6">按各组首次开盘买入并持有，不计指数交易费</td>
                </tr>
              </tbody>
            </table>
          </div>
          <footer class="small-print">
            年化取各组中位数。同组比融合取逐组加压年化差的中位数，单位为百分点。最深回撤取常规费用下最差一组。滞留按零在加压基础上扣除期末未卖出资产。{{
              marketTest ? '本期量价方法为' + titles[marketTest] + '。' : ''
            }}
          </footer>
        </template>
      </template>
    </section>

    <section v-if="mode === 'price' && value && result && selected && point" class="study-grid">
      <article class="card study-detail">
        <div class="between wrap">
          <h2>{{ titles[method] }} · 逐组差异</h2>
          <div class="tabs" role="group" aria-label="逐组参照">
            <button
              v-if="method !== 'blend'"
              :class="{ on: compareTo === 'blend' }"
              :aria-pressed="compareTo === 'blend'"
              @click="compareTo = 'blend'"
            >
              比融合
            </button>
            <button
              :class="{ on: compareTo === 'hold' }"
              :aria-pressed="compareTo === 'hold'"
              @click="compareTo = 'hold'"
            >
              比指数
            </button>
          </div>
        </div>
        <div class="between wrap axis-title">
          <span>
            加压年化高于{{ compareLabel }}
            <b>{{ wins }} / {{ steps.length }} 组</b>
          </span>
          <label>
            <input type="checkbox" v-model="hard" />
            期末滞留也按零计
          </label>
        </div>
        <div class="spread" role="group" aria-label="逐组年化差">
          <span class="limit top">+{{ num(max * 100, 1) }}</span>
          <span class="limit mid">0</span>
          <span class="limit bottom">−{{ num(max * 100, 1) }}</span>
          <div class="bars" :class="{ sparse: steps.length < 10 }">
            <button
              v-for="(row, i) in steps"
              :key="i"
              :class="[{ marked: i === selection }, tone(row.delta)]"
              :aria-label="'第 ' + (i + 1) + ' 组，与' + compareLabel + '相差' + difference(row.delta)"
              :aria-pressed="i === selection"
              :tabindex="i === selection ? 0 : -1"
              @click="selection = i"
              @pointerenter="selection = i"
              @focus="selection = i"
              @keydown.left.prevent="move($event, -1)"
              @keydown.right.prevent="move($event, 1)"
            >
              <i
                :style="{
                  height: Math.abs((47 * row.delta) / max) + '%',
                  bottom: row.delta >= 0 ? '50%' : 'auto',
                  top: row.delta >= 0 ? 'auto' : '50%',
                }"
              ></i>
            </button>
          </div>
        </div>
        <div class="between axis-foot">
          <span>第 1 组</span>
          <span>相差百分点</span>
          <span>第 {{ horizon }} 组</span>
        </div>
        <div class="focus-step">
          <div class="between wrap">
            <div class="offset-stepper">
              <button
                aria-label="上一组起点"
                title="上一组起点"
                @click="selection--"
                :disabled="selection === 0"
              >
                <ChevronRight />
              </button>
              <b>第 {{ selection + 1 }} 组</b>
              <button
                aria-label="下一组起点"
                title="下一组起点"
                @click="selection++"
                :disabled="selection >= steps.length - 1"
              >
                <ChevronRight />
              </button>
            </div>
            <span>
              {{ point.start }} 至 {{ point.end }} · {{ point.cycles }} 期
              <span v-if="point.cashOnly">· 未新建仓 {{ point.cashOnly }} 期</span>
            </span>
          </div>
          <div class="between wrap detail-numbers">
            <span>
              {{ titles[method] }}
              <b>{{ pct(point.test) }}</b>
            </span>
            <span>
              {{ compareLabel }}
              <b>{{ pct(point.base) }}</b>
            </span>
            <b :class="tone(point.delta)">{{ difference(point.delta) }}</b>
          </div>
        </div>
        <p class="small-print">
          横轴表示起始交易日依次错开一天。起点间持仓期重叠，不能当成互相独立的试验。柱高表示加压后的年化差值。
        </p>
      </article>
      <article class="card study-detail">
        <h2 class="title-icon">
          <Info />
          {{ titles[method] }} · 如何解读
        </h2>
        <p class="method-explain">{{ descriptions[method] }}</p>
        <div v-if="issues" class="review-info">
          <strong :class="issues.length ? 'warn' : 'brand'">
            {{ issues.length ? '未通过全部对照条件' : '可优先复核，仍需新样本' }}
          </strong>
          <ul>
            <li v-for="issue in issues" :key="issue">{{ issue }}</li>
          </ul>
        </div>
        <p v-else class="method-explain">
          这项既有排序用来比较新方法。本期选择哪项方法依据原验证规则，表中各方法都在同一批日期上重放。
        </p>
        <p class="small-print">
          检查前 10 名在三种股票范围的表现，并复查前 5
          名与开盘限制。若多数起点在加压后盈利、超过融合和指数，且最差与中位回撤没有加深，才列为优先复核。
        </p>
        <p class="small-print">
          试验只比较量价排序。财报、公告、新闻、实际仓位和风险预算另行评估。对照结果不会自动替换本期计划。
        </p>
      </article>
    </section>
    <section v-if="mode === 'price' && turnover && horizon === '5'" class="card study-detail turnover">
      <div class="between wrap">
        <h2 class="title-icon">
          <Scale />
          5 日少换股试验
        </h2>
        <span>{{ turnover.start }} 至 {{ turnover.end }}</span>
      </div>
      <p class="method-explain">
        固定用融合选 10 只，每 5 个交易日开盘调仓。尝试保留上期仍在前 20
        名的候选，其余按本期排名补齐。两组都只成交净差额，跨夜持有至下次开盘。此项独立于上面的收盘退出试验。
      </p>
      <div class="sort-scroll">
        <table class="sort-table">
          <thead>
            <tr>
              <th>名单</th>
              <th>年双边换手</th>
              <th>常规年化</th>
              <th>加压年化</th>
              <th>加压胜指数</th>
              <th>最深回撤</th>
              <th>滞留按零</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(leg, i) in [turnover.direct, turnover.keep]" :key="i">
              <th>{{ i ? '保留前 20 内旧候选' : '每次取前 10' }}</th>
              <td>{{ num(leg.turnover, 1) }} 倍</td>
              <td>{{ pct(leg.annual) }}</td>
              <td :class="tone(leg.stressAnnual)">{{ pct(leg.stressAnnual) }}</td>
              <td>{{ leg.wins }} / {{ turnover.count }}</td>
              <td>{{ pct(leg.worst) }}</td>
              <td>{{ pct(leg.hardAnnual) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="small-print">
        换手按全年买卖成交额相对净值估算。减少更换后，加压年化逐组变化的中位数为
        {{ difference(turnover.paired) }}，同期持有指数年化中位数为 {{ pct(turnover.hold) }}。
      </p>
    </section>
  </template>
</template>

<style scoped>
.trial-switch {
  margin-block: -7px -5px;
}
.trial-toggle {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  padding: 3px;
  border: 1px solid var(--edge);
  border-radius: 9px;
  background: var(--surface);
}
.trial-toggle button {
  font-size: 12.5px;
  font-weight: 540;
  border-radius: 6px;
  padding: 6px 14px;
  color: var(--sub);
}
.trial-toggle button[aria-pressed='true'] {
  background: var(--brand-bg);
  color: var(--brand);
  font-weight: 620;
}
.offset-stepper {
  display: flex;
  align-items: center;
  gap: 4px;
}
.offset-stepper b {
  width: 57px;
  text-align: center;
}
.offset-stepper button {
  height: 30px;
  width: 32px;
  display: grid;
  place-items: center;
  color: var(--brand);
  background: var(--surface);
  border: 1px solid var(--edge);
  border-radius: 6px;
}
.offset-stepper button:first-child svg {
  transform: rotate(180deg);
}
.offset-stepper svg {
  width: 15px;
}
@media (max-width: 650px) {
  .trial-switch small {
    display: none;
  }
  .trial-toggle {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .trial-toggle button {
    padding: 7px 2px;
    font-size: 12px;
    white-space: nowrap;
  }
  .offset-stepper button {
    width: 38px;
    height: 35px;
  }
}
.sorting-study,
.study-detail {
  min-width: 0;
  padding: 21px 24px;
}
.sort-head p,
.method-explain,
.small-print,
.scope-warning,
.review-info,
.turnover > div > span {
  font-size: 13px;
  line-height: 1.7;
  color: var(--sub);
}
.sort-head p {
  margin-top: 4px;
}
.sort-controls,
.sorting-study .hint {
  margin: 16px 0 12px;
}
.sort-controls .field {
  min-height: 34px;
  width: auto;
  font-size: 13px;
  background: var(--surface);
  color: var(--text);
  padding: 4px 12px;
  border: 1px solid var(--edge);
  border-radius: 8px;
}
.study-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 20px;
  font-size: 12px;
  color: var(--sub);
}
.study-meta span {
  position: relative;
}
.study-meta span:not(:first-child)::before {
  position: absolute;
  content: '';
  background: var(--edge);
  height: 10px;
  width: 1px;
  left: -10px;
  top: 4px;
}
.scope-warning {
  margin-top: 6px;
  color: var(--gold);
  font-size: 12px;
}
.sort-scroll {
  max-width: 100%;
  overflow: auto;
  margin-top: 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
}
.sort-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  white-space: nowrap;
  font-size: 13px;
  text-align: right;
}
.sort-table th,
.sort-table td {
  text-align: right;
  padding: 11px 13px;
  border-bottom: 1px solid var(--line);
}
.sort-table tr:last-child > * {
  border-bottom: 0;
}
.sort-table th:first-child {
  text-align: left;
  font-weight: 570;
  position: sticky;
  left: 0;
  z-index: 1;
  background: var(--surface);
}
.sort-table thead th,
.sort-table thead th:first-child,
.sort-table .index-line > * {
  background: var(--flat);
  color: var(--sub);
  font-weight: 500;
  font-size: 12px;
}
.sort-table thead th:first-child,
.sort-table tr.index-line th:first-child {
  padding-left: 24px;
}
.sort-table th button {
  display: flex;
  align-items: center;
  gap: 5px;
  width: 100%;
  font-weight: 560;
  color: inherit;
  min-height: 24px;
}
.sort-table th button svg {
  width: 14px;
  height: 14px;
  color: var(--brand);
  opacity: 0;
  margin-left: -9px;
}
.sort-table th small {
  padding: 1px 5px;
  font-size: 10px;
  background: var(--blue-bg);
  color: var(--blue);
  border-radius: 4px;
}
.sort-table td.emphasis {
  background: var(--flat);
}
.sorting-study .sort-table tbody tr:not(.index-line) {
  cursor: pointer;
}
.sorting-study .sort-table tbody tr:not(.index-line):hover > * {
  background: var(--hover);
}
.sort-table .chosen > * {
  background: var(--brand-faint) !important;
}
.sort-table tr.chosen th {
  box-shadow: inset 3px 0 var(--brand);
  color: var(--brand);
}
.sort-table .chosen th svg {
  opacity: 1;
}
.sort-table .index-line td:last-child {
  text-align: left;
}
.wins-track {
  display: inline-block;
  vertical-align: middle;
  width: 44px;
  height: 5px;
  border-radius: 3px;
  overflow: hidden;
  background: var(--edge);
  margin-right: 10px;
}
.wins-track i {
  display: block;
  height: 100%;
  background: var(--brand);
  border-radius: 3px;
}
.small-print {
  font-size: 12px;
  margin-top: 12px;
}
.study-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(310px, 1fr);
  gap: var(--space);
}
.axis-title,
.axis-foot,
.focus-step {
  font-size: 12px;
  color: var(--sub);
}
.axis-title {
  margin: 14px 0 8px;
}
.axis-title label {
  display: flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
}
.axis-title input {
  accent-color: var(--brand);
}
.spread {
  position: relative;
  height: 138px;
  padding-left: 52px;
}
.limit {
  position: absolute;
  left: 0;
  font-size: 11px;
  color: var(--muted);
  min-width: 44px;
  text-align: right;
}
.top {
  top: 0;
}
.mid {
  top: 50%;
  transform: translateY(-50%);
}
.bottom {
  bottom: 0;
}
.bars {
  position: relative;
  height: 100%;
  display: flex;
  align-items: stretch;
  border-block: 1px dashed var(--edge);
}
.bars::before {
  position: absolute;
  content: '';
  height: 1px;
  background: var(--edge);
  top: 50%;
  width: 100%;
}
.bars button {
  position: relative;
  flex: 1;
  min-width: 0;
}
.bars button.marked {
  background: var(--hover);
  box-shadow: inset 0 0 0 1px var(--edge);
}
.bars button i {
  position: absolute;
  left: 12%;
  width: 76%;
  min-height: 1px;
  background: currentColor;
  border-radius: 2px;
  opacity: 0.76;
}
.bars button.marked i {
  opacity: 1;
}
.bars.sparse i {
  width: 30%;
  left: 35%;
}
.axis-foot {
  margin: 6px 0 12px 52px;
  color: var(--muted);
}
.focus-step {
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--flat);
  border: 1px solid var(--line);
}
.detail-numbers {
  margin-top: 5px;
  font-size: 13px;
}
.method-explain {
  margin: 12px 0;
}
.review-info {
  background: var(--flat);
  border-radius: 10px;
  padding: 12px 16px;
}
.review-info ul {
  list-style: disc;
  padding-left: 16px;
  font-size: 12px;
  line-height: 1.7;
}
.review-info li {
  margin-top: 5px;
}
.turnover .sort-table th:first-child {
  padding-left: 15px;
}
@media (max-width: 1280px) {
  .sort-table th,
  .sort-table td {
    padding: 9px;
  }
  .wins-track {
    display: none;
  }
  .sorting-study,
  .study-detail {
    padding: 16px;
  }
}
@media (max-width: 1080px) {
  .study-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 670px) {
  .sort-head .btn,
  .sort-controls .tabs button {
    font-size: 12px;
    padding-inline: 8px;
  }
  .sort-table th,
  .sort-table td {
    font-size: 12px;
  }
  .study-meta span:not(:first-child)::before {
    display: none;
  }
  .study-meta {
    gap: 6px 12px;
  }
  .sort-table th:first-child {
    box-shadow: 2px 0 6px #09152808;
  }
  .sort-head h2,
  .study-detail h2 {
    font-size: 15px;
  }
  .sorting-study,
  .study-detail {
    padding: 14px 12px;
  }
}
</style>
