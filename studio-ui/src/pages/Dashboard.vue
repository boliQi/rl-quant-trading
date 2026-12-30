<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import {
  Download,
  ChevronRight,
  Target,
  CalendarRange,
  ChevronDown,
  Activity,
  ArrowRight,
  Landmark,
  TriangleAlert,
  CircleHelp,
  ListFilter,
  ArrowUpRight,
  ShieldCheck,
  ChartNoAxesCombined,
} from '@lucide/vue'
import {
  active,
  home,
  go,
  market,
  horizon,
  openStock,
  openGroup,
  openSector,
  version,
  inspectHistory,
  inspectSorting,
  inspectBatch,
} from '../state'
import { armNames } from '../long'
import { num, planDate, shortDate, price, pct, tone, amount, safeLink } from '../format'
import PlanCard from '../components/PlanCard.vue'
import CandidateLens from '../components/CandidateLens.vue'
import { type Lens, lenses, useCandidateRisk } from '../candidateRisk'
import { useCandidateActivity } from '../candidateActivity'
import { readingEntry, saveReferences } from '../reading'
import OpeningReview from '../components/OpeningReview.vue'
import { useBoardOpening } from '../boardOpening'
import PairReview from '../components/PairReview.vue'
import MoveReview from '../components/MoveReview.vue'
import Sparkline from '../components/Sparkline.vue'
import { usePlanTrends } from '../trends'
import MarketCards from '../components/MarketCards.vue'
import EmptyMarket from '../components/EmptyMarket.vue'
import PeriodToggle from '../components/PeriodToggle.vue'

const basket = computed(() => active.value?.plans?.[horizon.value])
const {
  strips,
  association,
  recent,
  pending: chartPending,
  error: chartError,
  retry: retryCharts,
} = usePlanTrends(basket)
const previous = computed(() =>
  active.value?.preopen?.changes.find((row) => row.horizon === horizon.value && !row.sameDay),
)
const added = computed(
  () => new Set(previous.value?.rows.filter((row) => row.kind === 'added').map((row) => row.symbol)),
)
const test = computed(() => basket.value?.history)
const selected = ref(0)
const lens = ref<Lens>('price')
const {
  result: funding,
  busy: fundBusy,
  error: fundError,
  retry: retryFunds,
  download: saveFunds,
} = useCandidateActivity(basket, lens)
const lensLabel = computed(() =>
  lens.value === 'risk' ? '导出历史区间' : lens.value === 'activity' ? '导出候选资金' : '导出资料核查',
)
const flowCount = computed(() => funding.value?.items.filter((x) => x.latest != null).length || 0)
const lensBar = ref<HTMLDivElement>()
const preview = ref<InstanceType<typeof PlanCard>>()
const { years, paired, stress, response, summaries, busy, error, retry, download } = useCandidateRisk(
  basket,
  lens,
)
const readings = computed(() =>
  home.value ? (basket.value?.items || []).map((p) => readingEntry(p, home.value!)) : [],
)
const reviews = computed(() => readings.value.filter((e) => e.priority).length)
const gaps = computed(() => readings.value.filter((e) => e.gap).length)
const industryCount = computed(
  () => new Set((basket.value?.items || []).map((p) => p.sector).filter((v) => v && v !== '未分类')).size,
)
const gainers = computed(
  () => (basket.value?.items || []).filter((p) => p.change != null && p.change > 0).length,
)
const losers = computed(
  () => (basket.value?.items || []).filter((p) => p.change != null && p.change < 0).length,
)
const unchanged = computed(() => (basket.value?.items || []).filter((p) => p.change === 0).length)
function detailFromLens(i: number) {
  const item = basket.value.items[i]
  if (!item) return
  if (lens.value === 'activity')
    openStock(market.value, item.symbol, 'activity', horizon.value, funding.value?.day || undefined, true)
  else openStock(market.value, item.symbol, lens.value === 'evidence' ? 'news' : 'plan')
}
function showPreview(i: number) {
  selected.value = i
  if (window.innerWidth <= 900) nextTick(() => preview.value?.$el?.scrollIntoView({ block: 'nearest' }))
}
function exportLens() {
  if (lens.value === 'risk') download(basket.value.items)
  else if (lens.value === 'activity') saveFunds()
  else if (lens.value === 'evidence' && home.value) saveReferences(readings.value, active.value.created)
}
const plan = computed(() => basket.value.items[selected.value] || basket.value.items[0])
const funded = computed(() => basket.value?.items.filter((item) => item.sizing.shares > 0).length || 0)
const expired = computed(
  () =>
    !!basket.value?.items.length && basket.value.items.every((item) => item.sizing.limitLabel === '已过期'),
)
const review = ref<InstanceType<typeof OpeningReview>>()
const { board, notice, reviewed } = useBoardOpening(basket, expired)
const guidance = computed(() => {
  const diag = basket.value.diagnostic
  if (expired.value) return notice.value
  if (active.value.stale) return '行情待补齐，保留上一期观察名单'
  if (!diag.scale) return (diag.notes[0] || '完整周期较少') + '，暂停模拟建仓'
  if (!funded.value) return plan.value?.sizing?.reason || '本期没有可安排的模拟仓位'
  if (diag.notes.length) return diag.notes.slice(0, 2).join('，') + '，仅供模拟'
  return '量价历史检验仅供参考，开盘前仍需复核公告和风险'
})
function shiftCandidate(event: KeyboardEvent, delta: number) {
  const current = event.currentTarget as HTMLElement
  const node = delta > 0 ? current.nextElementSibling : current.previousElementSibling
  if (node instanceof HTMLButtonElement) {
    node.focus()
    selected.value = Number(node.dataset.index)
  }
}
const sectors = computed(() => active.value.breadth.sectors)
const breadth = computed(() => active.value.breadth)
const risk = computed(() => active.value.risk)
const mood = computed(() =>
  risk.value.factor === 1 ? 'positive' : risk.value.factor > 0 ? 'caution' : 'negative',
)
const stats = computed(
  () =>
    [
      ['上涨', breadth.value.up, 'up'],
      ['平盘', breadth.value.flat, 'muted'],
      ['下跌', breadth.value.down, 'down'],
    ] as const,
)
watch([horizon, market, version], () => (selected.value = 0))
function select(index: number) {
  selected.value = index
  if (window.innerWidth <= 900) openStock(market.value, basket.value.items[index].symbol, 'plan')
}
</script>
<template>
  <MarketCards />
  <EmptyMarket v-if="!active.id" />
  <template v-else>
    <section class="top-grid">
      <article class="card plan-board">
        <header class="card-heading">
          <div class="rows title-block">
            <h2>
              <Target />
              投资计划
            </h2>
            <span
              :class="['pill', { caution: !funded }]"
              :title="basket.diagnostic.notes.join('、') || '模拟计划，不连接交易系统'"
            >
              {{ active.currency }} · {{ expired ? '已开盘' : funded ? '模拟 ' + funded + ' 只' : '仅观察' }}
            </span>
          </div>
          <PeriodToggle />
        </header>
        <div class="board-strip">
          <div class="rows" v-if="plan">
            <CalendarRange />
            <span>{{ planDate(plan.entry, plan.asOf) }} {{ expired ? '已开盘' : '开盘' }}</span>
            <ArrowRight />
            <button
              class="link batch-link"
              :title="'查看 ' + plan.asOf + ' 盘前首版的逐日估值'"
              aria-label="查看本期逐日复盘"
              @click="inspectBatch(market, horizon, plan.asOf)"
            >
              {{ planDate(plan.expires, plan.asOf) }} 复盘
            </button>
          </div>
          <OpeningReview ref="review" compact v-if="plan" :edition="board?.edition" @reviewed="reviewed" />
          <button class="budget-link" @click="go('settings')" title="调整模拟资金和风险预算">
            <span class="budget-name">
              <span>周期</span>
              预算
            </span>
            <b>{{ num(basket.budget, 0) }}</b>
            <ChevronDown />
          </button>
        </div>
        <button
          class="test-note"
          :class="{ caution: !funded || basket.diagnostic.notes.length }"
          @click="expired ? review?.show() : go('validation')"
          :title="
            expired ? '查看盘前名单和首日开盘价，不能据此推断实际成交' : basket.diagnostic.notes.join('、')
          "
        >
          <TriangleAlert v-if="!funded || basket.diagnostic.notes.length" />
          <ShieldCheck v-else />
          <span class="risk-copy">
            <b>{{ expired ? '已过期' : funded ? '近期验证' : '仅观察' }}</b>
            <span class="risk-text">{{ guidance }}</span>
          </span>
          <span class="rows push">
            {{ expired ? '核对详情' : '验证详情' }}
            <ChevronRight />
          </span>
        </button>
        <div v-if="plan" class="lens-bar" ref="lensBar">
          <div class="lens-tabs" role="group" aria-label="候选视角">
            <button v-for="(name, key) in lenses" :key="key" :aria-pressed="lens === key" @click="lens = key">
              {{ name }}
              <i v-if="key === 'evidence' && reviews" :title="reviews + ' 只股票有待核查的标题'"></i>
            </button>
          </div>
          <div class="lens-tools" v-if="lens === 'risk'">
            <select aria-label="风险回看年数" v-model.number="years">
              <option v-for="n in [1, 3, 5]" :key="n" :value="n">近 {{ n }} 年</option>
            </select>
            <label title="只看所有候选都可核对的同期区间">
              <input type="checkbox" v-model="paired" />
              同日对照
            </label>
            <label title="往返成本额外增加 20 个基点">
              <input type="checkbox" v-model="stress" />
              加压费用
            </label>
          </div>
          <div class="lens-meta" v-else-if="lens === 'activity'">
            <template v-if="funding?.day">
              <span :class="{ warn: funding.old }">
                {{ shortDate(funding.day) }}
                <em class="flow-unit">统计</em>
              </span>
              <span>
                <em class="flow-unit">匹配</em>
                <b :class="{ warn: flowCount < funding.items.length }">
                  {{ flowCount }} / {{ funding.items.length }}
                </b>
                只
              </span>
            </template>
            <span v-else>{{ fundBusy ? '载入中' : fundError ? '未能载入' : '本期暂无统计' }}</span>
          </div>
          <div class="lens-meta" v-else-if="lens === 'evidence'">
            <span>
              标题待核
              <b :class="{ warn: reviews }">{{ reviews }}</b>
              只
            </span>
            <span>
              有缺口
              <b :class="{ warn: gaps }">{{ gaps }}</b>
              只
            </span>
          </div>
          <div class="lens-meta" v-else>
            <span>{{ industryCount }} 个行业</span>
            <span class="breadth-label">
              收盘
              <b class="up">{{ gainers }} 涨</b>
              <b class="down">{{ losers }} 跌</b>
            </span>
            <span v-if="unchanged">{{ unchanged }} 平</span>
          </div>
          <button
            v-if="lens !== 'price'"
            class="lens-export"
            :disabled="
              lens === 'risk'
                ? !summaries.some((s) => s.n)
                : lens === 'activity'
                  ? !funding?.items.some((x) => x.n)
                  : !readings.length
            "
            :aria-label="lensLabel"
            :title="lensLabel"
            @click="exportLens"
          >
            <Download />
          </button>
        </div>
        <CandidateLens
          v-if="plan && lens !== 'price'"
          :items="basket.items"
          :selected="selected"
          :lens="lens"
          :risk="summaries"
          :readings="readings"
          :response="response"
          :funding="funding"
          :pending="lens === 'activity' ? fundBusy : busy"
          :error="lens === 'activity' ? fundError : error"
          :paired="paired"
          :stress="stress"
          @select="showPreview"
          @retry="lens === 'activity' ? retryFunds() : retry()"
          @open="detailFromLens"
        />
        <div class="candidate-table" v-else-if="basket.items.length">
          <div class="plan-row headings">
            <span>候选股票</span>
            <span>收盘价</span>
            <span>综合分</span>
            <span>开盘观察区间</span>
            <span class="mini-series">20 日走势</span>
            <span>{{ board ? '开盘核对' : expired ? '计划状态' : '模拟股数' }}</span>
            <span></span>
          </div>
          <button
            v-for="(item, i) in basket.items"
            :key="item.symbol"
            :class="['plan-row', 'candidate', { current: i === selected }]"
            :aria-pressed="i === selected"
            :data-index="i"
            @click="select(i)"
            @keydown.down.prevent="shiftCandidate($event, 1)"
            @keydown.up.prevent="shiftCandidate($event, -1)"
            @keydown.enter.prevent="openStock(market, item.symbol, 'plan')"
            @dblclick="openStock(market, item.symbol)"
            :title="item.name + ' · ' + item.symbol"
          >
            <span class="rows ticker-cell">
              <span class="ordinal">{{ (i + 1).toString().padStart(2, '0') }}</span>
              <span class="ticker">
                <b class="ellipsis">{{ item.name }}</b>
                <small>
                  {{ item.symbol }}
                  <em v-if="added.has(item.symbol)" :title="'相对 ' + previous?.day + ' 首版新入选'">新</em>
                </small>
              </span>
            </span>
            <span class="quote">
              <b>{{ price(item.price, market) }}</b>
              <small :class="tone(item.change)">{{ pct(item.change, 2, true) }}</small>
            </span>
            <span class="rating">
              <b>{{ num(item.score, 1) }}</b>
              <i><i :style="{ width: item.score + '%' }"></i></i>
            </span>
            <span class="range">
              {{ price(item.levels.low, market) }} – {{ price(item.levels.high, market) }}
            </span>
            <span
              class="mini-series"
              :title="
                recent[item.symbol]?.points.length
                  ? '图中首尾收盘变化 ' + pct(recent[item.symbol].change)
                  : undefined
              "
            >
              <Sparkline
                v-if="recent[item.symbol]?.points.length > 1"
                :label="item.name + ' 最近 20 个交易日走势'"
                :values="recent[item.symbol].points"
                :class="tone(recent[item.symbol].change)"
              />
              <span v-else>—</span>
            </span>
            <span
              v-if="board"
              class="quantity checked-open"
              :class="{ warn: board.cells[i].warning }"
              :title="board.cells[i].tip"
            >
              <b>{{ board.cells[i].value || board.cells[i].label }}</b>
              <small>{{ board.cells[i].value ? board.cells[i].label : board.cells[i].role }}</small>
            </span>
            <span v-else-if="item.sizing.shares" class="quantity">
              <b>{{ num(item.sizing.shares, 0) }}</b>
              <small>{{ pct(item.sizing.exposure, 1, false, false) }}</small>
            </span>
            <span v-else class="quantity" :title="item.sizing.reason">
              <span class="pill">{{ item.sizing.limitLabel || '观察' }}</span>
            </span>
            <ChevronRight />
          </button>
        </div>
        <div v-else class="empty grow">
          <ListFilter />
          <h3>当前没有符合条件的计划</h3>
          <p>可以查看筛选结果或更新公告数据。没有合适候选时，预算将保留为现金。</p>
          <button class="btn" @click="go('screener')">浏览候选池</button>
        </div>
        <footer class="board-foot">
          <div class="rows open-summary" v-if="expired">
            <span v-if="board?.known">{{ board.summary }}</span>
            <i v-if="board?.known" class="split-line"></i>
            <span>仅供复盘，不代表成交</span>
          </div>
          <div v-else class="rows">
            <span>
              模拟占用
              <b>{{ num(basket.budget - basket.remaining, 0) }}</b>
            </span>
            <i class="split-line"></i>
            <span>
              可用
              <b>{{ num(basket.remaining, 0) }}</b>
            </span>
          </div>
          <div class="board-links">
            <button
              class="link"
              @click="openGroup('rated', { periods: true })"
              title="查看本期候选在 5 日与 63 日排名中的位置"
            >
              周期对照
              <ChevronRight />
            </button>
            <button
              class="link"
              @click="
                lens === 'risk'
                  ? inspectSorting(market, horizon, 'stability')
                  : openGroup('rated', { changes: true })
              "
              :title="lens === 'risk' ? '对照同一批数据五次训练的名次变化' : '查看本期候选相对前期的名次变化'"
            >
              {{ lens === 'risk' ? '排名稳定' : '排名变化' }}
              <ChevronRight />
            </button>
            <button
              class="link sort-shortcut"
              @click="inspectSorting(market, horizon, lens === 'risk' ? 'outcomes' : 'price')"
            >
              {{ lens === 'risk' ? '命中与收益' : '排序对照' }}
              <ChevronRight />
            </button>
            <MoveReview
              v-if="plan"
              :trial="lens === 'risk' && basket.items.length === 5"
              :m="market"
              :h="horizon"
              :version="version"
              :as-of="active.asOf"
              :symbols="basket.items.map((p) => p.symbol)"
              :selected="plan.symbol"
            />
            <PairReview
              v-if="association && basket.items.length > 1"
              :association="association"
              :items="basket.items"
              :strips="strips"
            />
            <button class="link" @click="go('screener')">
              全部 {{ num(active.coverage.rated, 0) }} 只
              <ChevronRight />
            </button>
          </div>
        </footer>
        <button
          v-if="test"
          class="across"
          @click="inspectHistory(market, horizon)"
          :title="armNames[test.method] + ' · ' + test.benchmark + '历史成分，按各起点组比较，仅检验量价。'"
        >
          <ChartNoAxesCombined />
          <span>量价检验 {{ test.start.slice(0, 4) }}–{{ test.end.slice(0, 4) }}</span>
          <span>
            最深回撤
            <b class="down">{{ pct(test.drawdown, 1) }}</b>
          </span>
          <span class="phase-count">超越持有指数 {{ test.beat }} / {{ test.phases }} 组</span>
          <span class="push rows">
            跨年代检验
            <ChevronRight />
          </span>
        </button>
      </article>
      <PlanCard
        v-if="plan"
        ref="preview"
        :lens="lens"
        :risk-row="summaries[selected]"
        :funding="funding"
        :funding-item="funding?.items[selected]"
        :funding-pending="fundBusy"
        :funding-error="fundError"
        :risk-response="response"
        :risk-cost="(response?.cost || 0) + (stress ? response?.extra || 0 : 0)"
        :risk-pending="busy"
        :risk-error="error"
        :risk-paired="paired"
        @back="lensBar?.scrollIntoView({ block: 'start' })"
        :plan="plan"
        :closes="strips[plan.symbol] || []"
        :pending="chartPending"
        :error="chartError"
        :previous="previous"
        @retry="retryCharts"
      />
      <div v-else class="card empty">
        <Target />
        <h3>还没有可展示的计划</h3>
        <button class="link" @click="go('sources')">
          检查数据源
          <ArrowRight />
        </button>
      </div>
    </section>

    <section class="lower-grid">
      <article class="card pulse">
        <header class="card-heading">
          <h2>
            <Activity />
            市场温度
          </h2>
          <span :class="['pill', mood]">{{ active.index.trend }} · {{ risk.state }}</span>
        </header>
        <div class="pulse-inner">
          <div class="width-stat">
            <div class="between">
              <span class="sub">上涨占比</span>
              <small>{{ active.asOf }} 收盘</small>
            </div>
            <div class="between">
              <strong>{{ pct(breadth.advance, 1, false, false) }}</strong>
              <small>成交额 {{ amount(breadth.amount) }}</small>
            </div>
            <div class="bar">
              <div
                v-for="[title, count, cls] in stats"
                :key="title"
                :class="cls"
                :style="{ width: (100 * count) / breadth.count + '%' }"
              ></div>
            </div>
            <div class="between width-labels">
              <span v-for="[title, count, cls] in stats" :key="title" :class="cls">
                {{ title }} {{ num(count, 0) }}
              </span>
            </div>
          </div>
          <div class="industry-list">
            <div class="between">
              <span class="sub">行业表现</span>
              <small>涨跌幅中位数</small>
            </div>
            <button
              v-for="sector in [...sectors.slice(0, 2), ...sectors.slice(-2)]"
              :key="sector.name"
              @click="openSector(sector.name)"
            >
              <span class="ellipsis">{{ sector.name }}</span>
              <b :class="tone(sector.median)">{{ pct(sector.median) }}</b>
            </button>
          </div>
        </div>
        <footer class="card-foot">
          <CircleHelp />
          {{
            risk.reasons.length
              ? risk.reasons.join('，') + '，模拟风险额度按 ' + pct(risk.factor, 0, false, false) + ' 计。'
              : '本期市场条件未触发额外缩减，模拟仓位仍受单笔风险限制。'
          }}
        </footer>
      </article>
      <article class="card outside">
        <header class="card-heading">
          <h2>
            <Landmark />
            宏观与政策
          </h2>
          <button class="link" @click="go('events')">
            信息追踪
            <ChevronRight />
          </button>
        </header>
        <div class="macro-pair">
          <a
            v-for="item in active.context.macro.slice(0, 2)"
            :key="item.name"
            :href="safeLink(item.url)"
            target="_blank"
            rel="noopener noreferrer"
          >
            <span>{{ item.name }}</span>
            <div class="rows">
              <strong>
                {{ num(item.value, item.value % 0.01 !== 0 && item.unit === '%' ? 3 : 2) }}{{ item.unit }}
              </strong>
              <small>{{ shortDate(item.day) }}</small>
            </div>
          </a>
        </div>
        <div class="policy-lines">
          <a
            v-for="v in active.context.policy.slice(0, 3)"
            :key="v.url"
            :href="safeLink(v.url)"
            target="_blank"
            rel="noopener noreferrer"
            :title="v.title"
          >
            <small>{{ shortDate(v.day) }}</small>
            <span class="ellipsis">{{ v.title }}</span>
            <ArrowUpRight />
          </a>
          <small v-if="!active.context.policy.length">本期没有可用机构发布，详见数据中心。</small>
        </div>
      </article>
    </section>
  </template>
</template>
<style scoped>
.top-grid,
.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.85fr) minmax(348px, 1fr);
  gap: var(--space);
}
.plan-board {
  container: candidates / inline-size;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.plan-board .card-heading {
  padding-block: 17px 13px;
}
.title-block {
  gap: 12px;
}
.title-block .pill {
  font-size: 11px;
  color: var(--sub);
  font-weight: 500;
}
.board-strip,
.board-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  color: var(--sub);
  padding: 0 22px;
}
.board-strip {
  padding-bottom: 14px;
  flex-wrap: wrap;
}
.board-strip .lucide {
  height: 15px;
  width: 15px;
}
.board-strip .rows .lucide:nth-child(3) {
  height: 13px;
  width: 13px;
  color: var(--muted);
}
.board-strip button {
  display: flex;
  gap: 6px;
  align-items: center;
}
.board-strip button:hover b {
  color: var(--brand);
}
.board-strip .budget-link {
  margin-left: auto;
}
.board-strip b,
.board-foot b {
  font-weight: 580;
}
.board-strip .rows,
.board-foot .rows {
  white-space: nowrap;
}
.candidate-table {
  flex: 1;
  display: flex;
  flex-direction: column;
}
.lens-bar,
.lens-tabs,
.lens-tools,
.lens-meta,
.lens-tools label,
.lens-export {
  display: flex;
  align-items: center;
}
.lens-bar {
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 0 clamp(14px, 3cqi, 22px);
  min-height: 41px;
  scroll-margin-top: 68px;
}
.lens-tools,
.lens-meta {
  margin-left: auto;
  font-size: 12px;
  color: var(--sub);
  gap: 14px;
  white-space: nowrap;
}
.lens-meta b {
  font-variant-numeric: tabular-nums;
  font-weight: 560;
}
.lens-meta b + b {
  margin-left: 4px;
}
.lens-tabs {
  gap: 20px;
  align-self: stretch;
}
.lens-tabs button {
  position: relative;
  font-size: 13px;
  font-weight: 530;
  color: var(--sub);
  min-height: 38px;
  align-self: stretch;
}
.lens-tabs button:hover,
.lens-tabs button[aria-pressed='true'],
.lens-export:hover {
  color: var(--accent);
}
.lens-tabs button[aria-pressed='true'] {
  font-weight: 660;
}
.lens-tabs button[aria-pressed='true']::before {
  content: '';
  position: absolute;
  inset: auto 0 0;
  height: 3px;
  border-radius: 3px 3px 0 0;
  background: currentColor;
}
.lens-tabs i {
  position: absolute;
  width: 5px;
  height: 5px;
  top: 22%;
  right: -6px;
  background: var(--gold);
  border-radius: 50%;
}
.lens-tools select {
  border-radius: 6px;
  min-height: 28px;
  color: var(--text);
  background: var(--flat);
  font: inherit;
  padding: 0 4px;
  cursor: pointer;
}
.lens-tools label {
  gap: 4px;
  cursor: pointer;
}
.lens-tools input {
  margin: 0;
  width: 14px;
  height: 14px;
  accent-color: var(--accent);
}
.lens-export {
  min-height: 28px;
  min-width: 28px;
  justify-content: center;
  border-radius: 7px;
  color: var(--sub);
}
.lens-export svg {
  width: 16px;
}
.lens-export:disabled {
  opacity: 0.4;
}
@container candidates (max-width: 515px) {
  .lens-bar {
    gap: 4px 8px;
    padding-inline: 12px;
  }
  .lens-tabs {
    gap: 14px;
  }
  .lens-tools,
  .lens-meta {
    gap: 8px;
    font-size: 11px;
  }
  .lens-tools select {
    padding: 0;
  }
}
@container candidates (max-width: 427px) {
  .lens-tools {
    order: 3;
    width: 100%;
    justify-content: space-between;
    padding-bottom: 7px;
    gap: 6px;
  }
  .lens-meta + .lens-export {
    margin: 0;
  }
  .lens-export {
    margin-left: auto;
  }
  .lens-meta {
    gap: 6px;
  }
  .lens-tools input {
    width: 13px;
    height: 13px;
  }
}
.flow-unit {
  font-style: normal;
}
@container candidates (max-width: 350px) {
  .flow-unit {
    display: none;
  }
  .lens-tabs button {
    font-size: 12px;
  }
  .lens-tabs {
    gap: 12px;
  }
  .lens-bar {
    padding-inline: 9px;
    gap: 3px 5px;
  }
  .lens-meta {
    font-size: 10px;
  }
  .lens-meta span:last-child:not(:first-child):nth-child(3) {
    display: none;
  }
}
.plan-row {
  width: 100%;
  display: grid;
  grid-template-columns:
    minmax(128px, 1.45fr) minmax(68px, 0.82fr) minmax(60px, 0.68fr) minmax(120px, 1.3fr)
    minmax(68px, 0.8fr) 18px;
  align-items: center;
  padding: 0 19px 0 22px;
  text-align: right;
  column-gap: clamp(8px, 1vw, 17px);
  white-space: nowrap;
}
.plan-row > span:first-child {
  text-align: left;
}
.headings {
  font-size: 12px;
  color: var(--sub);
  min-height: 36px;
  border-block: 1px solid var(--line);
  background: var(--flat);
}
.candidate {
  position: relative;
  flex: 1;
  min-height: 65px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  color: var(--text);
}
.candidate:hover {
  background: var(--flat);
}
.candidate.current {
  background: var(--brand-faint);
}
.candidate.current:before {
  content: '';
  position: absolute;
  left: 0;
  width: 3px;
  height: 64%;
  background: var(--accent);
  border-radius: 0 3px 3px 0;
}
.candidate > .lucide {
  height: 16px;
  width: 16px;
  color: var(--muted);
  justify-self: end;
}
.candidate.current > .lucide {
  color: var(--brand);
  stroke-width: 2.3;
}
.ticker-cell {
  gap: 13px;
}
.ordinal {
  color: var(--muted);
  font-size: 12px;
  font-weight: 545;
}
.current .ordinal {
  color: var(--brand);
}
.ticker {
  min-width: 0;
}
.ticker b,
.quote b,
.quantity b,
.ticker small,
.quote small,
.quantity small {
  display: block;
}
.ticker b {
  font-weight: 615;
  font-size: 14px;
}
.ticker small {
  color: var(--muted);
  font-size: 11.5px;
  margin-top: 2px;
}
.quote small,
.quantity small {
  margin-top: 2px;
  font-size: 11.5px;
  font-weight: 510;
}
.quantity small {
  color: var(--muted);
}
.checked-open b {
  font-size: 12px;
  font-weight: 600;
}
.checked-open {
  min-width: 0;
}
.checked-open b,
.checked-open small {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.3;
}
.checked-open.warn b {
  color: var(--gold);
}
.board-foot .open-summary {
  flex-wrap: wrap;
  gap: 3px 7px;
}
.quote b,
.quantity b {
  font-size: 13.5px;
  font-weight: 560;
}
.rating {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 5px;
}
.rating b {
  font-size: 14px;
  font-weight: 650;
  color: var(--ink);
}
.rating > i,
.rating > i > i {
  display: block;
  border-radius: 2px;
  height: 3px;
}
.rating > i {
  width: 38px;
  background: var(--edge);
}
.rating > i > i {
  background: var(--accent);
}
.range {
  font-size: 13px;
  font-weight: 490;
}
.board-foot {
  min-height: 47px;
  flex-wrap: wrap;
  padding-block: 9px 10px;
}
.board-foot .rows {
  gap: 14px;
}
.board-foot b {
  margin-left: 4px;
}
.board-foot .link {
  font-size: 12px;
}
.board-links {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.board-links :deep(.link) {
  font-size: 12px;
  gap: 2px;
  white-space: nowrap;
}
.test-note {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 13px;
  font-size: 12px;
  text-align: left;
  margin: 0 20px 12px;
  border-radius: 8px;
  background: var(--brand-faint);
  color: var(--brand);
}
.test-note.caution {
  background: var(--gold-bg);
  color: var(--gold);
}
.risk-copy {
  min-width: 0;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.risk-copy b {
  margin-right: 7px;
}
.across {
  display: flex;
  align-items: center;
  gap: 8px 12px;
  color: var(--sub);
  font-size: 12px;
  text-align: left;
  margin: -3px 22px 14px;
  flex-wrap: wrap;
  line-height: 1.35;
}
.across .lucide {
  width: 15px;
  height: 15px;
  color: var(--brand);
}
.across .push {
  color: var(--brand);
  gap: 3px;
  white-space: nowrap;
}
.across:hover .push {
  text-decoration: underline;
}
@media (max-width: 1430px) {
  .phase-count {
    display: none;
  }
}
@media (max-width: 650px) {
  .across {
    margin-inline: 14px;
    gap: 5px 8px;
    font-size: 11px;
  }
  .across > .lucide {
    display: none;
  }
}
.test-note > .lucide {
  width: 16px;
  height: 16px;
}
.test-note .rows {
  flex: none;
  gap: 3px;
  font-weight: 530;
  white-space: nowrap;
}
.test-note .rows .lucide {
  width: 14px;
  height: 14px;
}
.test-note:hover .rows {
  text-decoration: underline;
}
.lower-grid .card-heading {
  padding-block: 18px 13px;
  min-height: 0;
}
.pulse {
  display: flex;
  flex-direction: column;
}
.pulse-inner {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
  gap: 26px;
  padding: 4px 22px 20px;
  font-size: 13px;
  flex: 1;
}
.width-stat {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.width-stat strong {
  font-size: 31px;
  letter-spacing: -1px;
  font-weight: 625;
}
.bar {
  display: flex;
  align-items: center;
  gap: 3px;
}
.bar > div {
  height: 9px;
  border-radius: 2px;
  background: currentColor;
}
.bar > div.muted {
  background: var(--edge);
}
.width-labels {
  font-size: 12px;
  gap: 5px;
}
.industry-list {
  padding-left: 25px;
  border-left: 1px solid var(--edge);
  display: flex;
  flex-direction: column;
  gap: 5px;
  justify-content: space-between;
}
.industry-list .between {
  margin-bottom: 3px;
}
.industry-list button {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  gap: 8px;
}
.industry-list button:hover {
  color: var(--brand);
}
.industry-list b {
  font-weight: 560;
}
.pulse .card-foot {
  line-height: 1.7;
}
.pulse .lucide {
  width: 16px;
  height: 16px;
}
.macro-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 11px;
  padding: 0 22px 8px;
}
.macro-pair a {
  padding: 9px 12px;
  font-size: 12px;
  color: var(--sub);
  background: var(--flat);
  border-radius: 8px;
}
.macro-pair a:hover {
  background: var(--brand-faint);
}
.macro-pair strong {
  font-size: 16px;
}
.macro-pair .rows {
  align-items: baseline;
  margin-top: 2px;
}
.macro-pair small {
  font-size: 10.5px;
  color: var(--muted);
}
.policy-lines {
  padding: 0 22px 16px;
}
.policy-lines a {
  display: flex;
  font-size: 12.5px;
  align-items: center;
  gap: 10px;
  color: var(--text);
  min-height: 35px;
  border-bottom: 1px solid var(--line);
}
.policy-lines a:last-child {
  border: 0;
}
.policy-lines a:hover {
  color: var(--brand);
}
.policy-lines .lucide {
  width: 14px;
  height: 14px;
  color: var(--muted);
  margin-left: auto;
}
@media (min-width: 1650px) {
  .candidate {
    min-height: 72px;
    font-size: 14px;
  }
  .ticker b {
    font-size: 15px;
  }
  .range,
  .quote b,
  .quantity b {
    font-size: 14px;
  }
  .top-grid,
  .lower-grid {
    grid-template-columns: minmax(0, 1.95fr) minmax(400px, 1fr);
  }
}
@media (max-width: 1360px) {
  .top-grid,
  .lower-grid {
    grid-template-columns: minmax(0, 1.8fr) minmax(318px, 1fr);
  }
  .plan-row {
    column-gap: 8px;
    padding: 0 14px 0 18px;
    grid-template-columns:
      minmax(112px, 1.35fr) minmax(60px, 0.75fr) minmax(54px, 0.65fr) minmax(116px, 1.3fr)
      minmax(62px, 0.78fr) 16px;
  }
  .plan-board .card-heading {
    padding-block: 13px 10px;
  }
  .board-strip,
  .board-foot {
    padding-inline: 18px;
  }
  .board-strip {
    padding-bottom: 12px;
  }
  .ticker-cell {
    gap: 9px;
  }
  .candidate {
    min-height: 60px;
  }
  .headings {
    min-height: 33px;
  }
  .board-foot {
    min-height: 43px;
  }
  .test-note {
    margin: 0 15px 10px;
  }
  .pulse-inner {
    padding: 4px 18px 18px;
    gap: 18px;
  }
  .industry-list {
    padding-left: 18px;
  }
  .macro-pair,
  .policy-lines {
    padding-inline: 18px;
  }
  .macro-pair a {
    padding: 9px 10px;
  }
  .macro-pair strong {
    font-size: 15px;
  }
}
@media (max-width: 1190px) and (min-width: 901px) {
  .top-grid,
  .lower-grid {
    grid-template-columns: minmax(0, 1.7fr) minmax(293px, 1fr);
  }
  .plan-row {
    grid-template-columns:
      minmax(100px, 1.5fr) minmax(61px, 0.8fr) minmax(46px, 0.6fr) minmax(66px, 0.85fr)
      15px;
  }
  .plan-row > span:nth-child(4) {
    display: none;
  }
  .title-block .pill {
    display: none;
  }
  .width-labels {
    font-size: 11px;
  }
  .pulse-inner {
    gap: 12px;
  }
  .industry-list {
    padding-left: 12px;
  }
  .macro-pair small {
    display: none;
  }
  .width-stat .between:nth-child(2) {
    align-items: start;
    flex-direction: column;
    gap: 2px;
  }
}
@media (max-width: 900px) {
  .top-grid,
  .lower-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .plan-row {
    grid-template-columns:
      minmax(95px, 1.42fr) minmax(59px, 0.8fr) minmax(42px, 0.6fr) minmax(60px, 0.8fr)
      13px;
    padding: 0 10px 0 14px;
    column-gap: 6px;
  }
  .plan-row > span:nth-child(4),
  .title-block .pill,
  .ticker-cell .ordinal,
  .board-strip .lucide:first-child {
    display: none;
  }
  .ticker b {
    font-size: 13px;
  }
  .ticker small {
    font-size: 11px;
  }
  .pulse-inner {
    grid-template-columns: 1fr;
    gap: 18px;
  }
  .industry-list {
    padding: 15px 0 0;
    border: 0;
    border-top: 1px solid var(--line);
  }
  .board-strip,
  .board-foot {
    font-size: 11.5px;
    padding-inline: 14px;
  }
  .board-foot .rows {
    gap: 7px;
  }
  .board-foot .link {
    font-size: 11.5px;
  }
  .plan-board .card-heading {
    padding-inline: 14px;
  }
  .test-note {
    margin-inline: 12px;
    font-size: 11px;
  }
  .board-foot .rows:not(.open-summary) span:nth-child(3),
  .board-foot .split-line {
    display: none;
  }
}
@media (max-width: 510px) {
  .board-links {
    flex: 1 0 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
    padding-block: 4px;
  }
  .board-links :deep(.link) {
    justify-content: center;
    font-size: 11.5px;
    min-height: 33px;
    border: 1px solid var(--line);
    border-radius: 6px;
  }
  .board-links :deep(.link svg) {
    display: none;
  }
  .test-note {
    display: grid;
    grid-template-columns: 16px 1fr auto;
    gap: 4px 6px;
    padding: 9px 11px;
    font-size: 12px;
  }
  .risk-copy {
    display: contents;
  }
  .test-note .risk-text {
    grid-column: 1 / -1;
    grid-row: 2;
    line-height: 1.55;
  }
  .board-foot {
    row-gap: 3px;
  }
  .board-foot .rows:not(.open-summary) span:nth-child(3),
  .board-foot .rows .split-line {
    display: inline-block;
  }
  .board-foot .rows {
    width: 100%;
    gap: 9px;
    flex-wrap: wrap;
  }
  .budget-name > span {
    display: none;
  }
}
@media (max-width: 420px) {
  .board-foot :deep(.link svg) {
    display: none;
  }
  .board-strip {
    flex-wrap: wrap;
    gap: 6px 5px;
  }
  .board-strip button {
    white-space: nowrap;
  }
  .plan-row {
    grid-template-columns: minmax(68px, 1fr) minmax(55px, 0.78fr) minmax(38px, 0.5fr) minmax(56px, 0.78fr);
    gap: 4px;
    padding-inline: 10px;
  }
  .plan-row > .lucide,
  .headings > span:last-child {
    display: none;
  }
  .quantity .pill {
    padding-inline: 4px;
    font-size: 11px;
  }
  .quantity.checked-open b,
  .quantity.checked-open small {
    font-size: 10.75px;
  }
  .quote b,
  .quantity b {
    font-size: 12px;
  }
  .plan-row .ticker-cell {
    min-width: 0;
  }
  .board-foot {
    gap: 6px;
  }
  .board-foot .link {
    gap: 1px;
  }
  .board-foot .link svg {
    width: 12px;
  }
  .plan-board .card-heading h2 .lucide {
    display: none;
  }
  .board-strip .rows {
    gap: 4px;
  }
  .board-strip button {
    gap: 3px;
  }
  .board-strip .rows .lucide {
    width: 11px;
  }
  .plan-board h2 {
    font-size: 15px;
  }
}
.ticker em {
  font-size: 10px;
  font-weight: 550;
  font-style: normal;
  background: var(--brand-bg);
  color: var(--brand);
  margin-left: 5px;
  padding: 1px 4px;
  border-radius: 4px;
}
.current .ticker em {
  background: var(--surface);
}
.mini-series {
  display: none;
}
@container candidates (min-width:686px) {
  .plan-row > span:nth-child(4) {
    display: block;
  }
  .plan-row {
    grid-template-columns:
      minmax(120px, 1.42fr) minmax(63px, 0.72fr) minmax(47px, 0.56fr) minmax(119px, 1.28fr)
      minmax(64px, 0.83fr) minmax(66px, 0.75fr) 15px;
    column-gap: clamp(8px, 1.35cqi, 15px);
    padding-inline: 18px 15px;
  }
  .mini-series {
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 0;
  }
  .mini-series svg {
    width: 100%;
    max-width: 108px;
    height: 33px;
  }
}
@media (max-width: 640px) {
  .board-strip .budget-link {
    min-height: 24px;
  }
  .ticker em {
    font-size: 9px;
    padding: 1px 3px;
    margin-left: 3px;
  }
}
@media (max-width: 385px) {
  .board-strip .rows {
    flex-basis: 100%;
  }
  .board-strip .budget-link {
    order: 1;
    margin-left: 0;
  }
  .board-strip :deep(.launch) {
    order: 2;
    padding: 4px 9px;
    border-radius: 6px;
    background: var(--brand-bg);
    border: 0;
  }
}
</style>
