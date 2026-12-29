<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ArrowRight,
  Columns3,
  Download,
  Info,
  LoaderCircle,
  Star,
  TrendingDown,
  TrendingUp,
  X,
} from '@lucide/vue'
import { api } from '../api'
import { active, market, version, horizon, message, openStock, go } from '../state'
import { names, num, pct, tone, dt } from '../format'
import { choices, compareStock } from '../compare'
import { csv, paginate } from '../data'
import {
  arrangeRows,
  checkedRanks,
  inView,
  movers,
  views,
  type ShiftItem,
  type ShiftSort,
  type RankChanges,
  type RankSource,
  type ShiftView,
  type Snapshot,
} from '../rankChanges'
import type { Stock } from '../types'
import Pager from './Pager.vue'
import PeriodToggle from './PeriodToggle.vue'
import WatchButton from './WatchButton.vue'
import WatchImport from './WatchImport.vue'

const props = defineProps<{ book: Snapshot; rows: Stock[]; scope: string; plansOnly?: boolean }>()
const emit = defineEmits<{ reset: []; includeAll: []; choose: [value: ShiftView] }>()
const requested = ref('')
const stored = shallowRef<RankChanges>()
const error = ref('')
const retry = ref(0)
const loading = ref(false)
const basis = ref<RankSource>('composite')
const filter = ref<ShiftView>(props.plansOnly ? 'plans' : 'all')
const threshold = ref(10)
const field = ref<ShiftSort>('after')
const desc = ref(false)
const table = ref<HTMLElement>()
const importer = ref<InstanceType<typeof WatchImport>>()
const report = computed(() => {
  const r = stored.value
  if (
    r?.id !== version.value ||
    props.book.id !== version.value ||
    r.market !== market.value ||
    r.h !== Number(horizon.value) ||
    r.asOf !== active.value.asOf ||
    active.value.coverage.provisional
  )
    return null
  return r.report
})
const plans = computed(() => new Set(active.value.plans[horizon.value].items.map(({ symbol }) => symbol)))
const sourceLabel = computed(() => {
  const code = report.value?.method
  return code && Object.hasOwn(names, code) ? names[code as keyof typeof names] : '量价排名'
})
const pickLimit = computed(() => Math.ceil(((report.value?.shared || 0) * threshold.value) / 100))
const absentFromBook = computed(() => {
  const v = report.value
  if (!v) return 0
  const codes = new Set(props.book.items.map((t) => t.symbol))
  return Object.keys(v.composite).filter((k) => !codes.has(k)).length
})
const rows = computed(() => {
  const r = report.value
  return r
    ? movers(r, basis.value, threshold.value, horizon.value, props.rows, plans.value, props.book.asOf)
    : []
})
const matched = computed(() => rows.value.filter((r) => r.move !== null).length)
const keys: ShiftView[] = [
  'all',
  'newTop',
  'lostTop',
  'remain',
  'up',
  'down',
  'fresh',
  'absent',
  'unmatched',
  'plans',
]
const counts = computed(
  () =>
    Object.fromEntries(keys.map((k) => [k, rows.value.filter((row) => inView(row, k)).length])) as Record<
      ShiftView,
      number
    >,
)
const cards: ShiftView[] = ['all', 'newTop', 'lostTop', 'remain']
const picks: ShiftView[] = ['up', 'down', 'fresh', 'absent', 'unmatched', 'plans']
const showPriorOnly = computed(
  () =>
    !!report.value &&
    report.value.before - report.value.shared > report.value.relisted.length + absentFromBook.value,
)
const scopeHidesPrior = computed(() => ['rated', 'core', 'extended'].includes(props.scope))
const visiblePicks = computed(() =>
  picks.filter((k) => {
    if (k === 'absent') return filter.value === k || (!scopeHidesPrior.value && showPriorOnly.value)
    return k !== 'unmatched' || !!report.value?.relisted.length
  }),
)
const columns: Record<ShiftSort, string> = {
  before: '前期',
  after: '本期',
  move: '名次变化',
  rank: '本期全池',
  score: '综合分',
  change: '当日涨跌',
}
const heading = (k: ShiftView) => {
  if (k === 'all') return '筛选结果'
  if (k === 'remain') return '保持前 ' + threshold.value + '%'
  if (k === 'newTop' || k === 'lostTop') return views[k] + '前 ' + threshold.value + '%'
  return views[k]
}
const filtered = computed(() =>
  arrangeRows(
    rows.value.filter((r) => inView(r, filter.value)),
    field.value,
    desc.value,
  ),
)
const maxMove = computed(() => filtered.value.reduce((max, r) => Math.max(max, Math.abs(r.move ?? 0)), 1))
const { page, size, count, subset } = paginate(() => filtered.value, 15)
watch([page, filtered], () => {
  if (table.value) table.value.scrollTop = 0
})
watch(filter, (value) => emit('choose', value))
watch([market, version, horizon], () => {
  requested.value = ''
})
watch(
  [market, version, horizon, requested, retry],
  async ([m, id, h, day], _, cleanup) => {
    const ac = new AbortController()
    cleanup(() => ac.abort())
    loading.value = true
    stored.value = undefined
    error.value = ''
    try {
      const z = await api.rankChanges(m, h, day, ac.signal)
      if (
        ac.signal.aborted ||
        props.book.id !== id ||
        version.value !== id ||
        market.value !== m ||
        horizon.value !== h
      )
        return
      stored.value = checkedRanks(z, props.book, h, day, active.value.coverage.rated)
      if (!z.report?.price) basis.value = 'composite'
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
function reload() {
  requested.value = ''
  retry.value++
}
function choose(k: ShiftView) {
  filter.value = filter.value === k ? 'all' : k
  const f = filter.value
  field.value = f === 'up' || f === 'down' || f === 'lostTop' ? 'move' : f === 'fresh' ? 'rank' : 'after'
  desc.value = f === 'up'
}
function showAbsent() {
  emit('includeAll')
  if (filter.value !== 'absent') choose('absent')
}
function order(k: ShiftSort) {
  desc.value = field.value === k ? !desc.value : ['score', 'move', 'change'].includes(k)
  field.value = k
}
function reason(r: ShiftItem) {
  const v = r.stock
  return [
    v.name,
    v.sector,
    (horizon.value === '5' ? v.shortBlock : v.longBlock) || v.alert,
    r.plan ? '计划候选' : '',
    r.move === null ? heading(r.flag as ShiftView) : '',
  ]
    .filter(Boolean)
    .join(' / ')
}
function showPrice(code: string) {
  openStock(market.value, code, 'plan', horizon.value)
}
function addPage() {
  importer.value?.open(
    subset.value.map(({ stock: s }) => ({
      symbol: s.symbol,
      name: s.name,
      market: s.market,
      snapshot: props.book.id,
    })),
  )
}
function save() {
  const v = report.value
  if (!v || !filtered.value.length) return
  const label = basis.value === 'composite' ? '综合排名' : sourceLabel.value
  csv(
    '排名变化-' + market.value + '-' + horizon.value + '日-' + v.day + '-' + props.book.asOf + '-' + label,
    [
      '市场',
      '周期',
      '前期收盘',
      '本期收盘',
      '前期保存时间',
      '相隔交易日',
      '排名口径',
      '范围',
      '分界（%）',
      '前期全池数',
      '本期全池数',
      '两期共同股票数',
      '代码',
      '名称',
      '行业',
      '前期全池名次',
      '本期全池名次',
      '前期可比名次',
      '本期可比名次',
      '前移名数',
      '状态',
      '计划候选',
      '当期综合分',
      '当日涨跌（%）',
      '当期限制',
      '模型版本是否变化',
    ],
    filtered.value.map((r) => [
      market.value,
      Number(horizon.value),
      v.day,
      props.book.asOf,
      v.created,
      v.distance,
      label,
      heading(filter.value),
      threshold.value,
      v.before,
      v.after,
      v.shared,
      r.stock.symbol,
      r.stock.name,
      r.stock.sector,
      r.priorRank,
      r.rank,
      r.before,
      r.after,
      r.move,
      r.flag === 'other' ? '' : heading(r.flag),
      r.plan ? '是' : '',
      r.score,
      r.change,
      (horizon.value === '5' ? r.stock.shortBlock : r.stock.longBlock) || r.stock.alert,
      v.oldVersion ? '是' : '否',
    ]),
  )
}
</script>
<template>
  <div class="rank-moves">
    <div class="topbar between wrap">
      <div class="rows wrap options">
        <PeriodToggle />
        <div class="segment mode" aria-label="排名口径" v-if="report">
          <button
            :class="{ on: basis === 'composite' }"
            :aria-pressed="basis === 'composite'"
            @click="basis = 'composite'"
          >
            综合排名
          </button>
          <button
            :class="{ on: basis === 'price' }"
            :aria-pressed="basis === 'price'"
            @click="basis = 'price'"
            :disabled="!report.price"
            :title="report.price ? '使用两期相同的主量价方法' : '两期主量价方法不同或数据不完整'"
          >
            {{ sourceLabel }}
          </button>
        </div>
      </div>
      <div class="rows tools wrap" v-if="report">
        <button class="btn sm" :disabled="!subset.length" @click="addPage">
          <Star />
          本页自选
        </button>
        <button class="btn sm" :class="{ tint: choices[market].length }" @click="go('compare')">
          <Columns3 />
          对比 {{ choices[market].length }}/4
        </button>
        <button class="btn sm" :disabled="!filtered.length" @click="save">
          <Download />
          导出 CSV
        </button>
      </div>
    </div>
    <div class="empty" v-if="loading">
      <LoaderCircle class="spin" />
      读取盘前保存的排名
    </div>
    <div class="empty" v-else-if="error">
      <p>{{ error }}</p>
      <button class="btn" @click="reload">重新加载</button>
    </div>
    <div class="empty" v-else-if="!report">
      <Info />
      <template v-if="stored?.reason === 'first'">
        <h3>还没有前一期的完整排名</h3>
        <p>程序会在收盘核对完成后、下次开盘前保存首份评分。积累两期就能比较名次。</p>
      </template>
      <template v-else>
        <h3>本期还需核对收盘资料</h3>
        <p>两期都有完整评分后才会显示变化。</p>
      </template>
      <button class="btn" @click="go('sources')">查看数据中心</button>
    </div>
    <template v-else>
      <div class="overview">
        <div class="between wrap status">
          <div class="rows wrap">
            <label class="time-control" v-if="report.days.length > 1">
              <select
                aria-label="选择前期收盘日"
                :value="report.day"
                @change="requested = ($event.target as HTMLSelectElement).value"
              >
                <option v-for="d in report.days" :key="d" :value="d">{{ d }}</option>
              </select>
            </label>
            <b v-else>{{ report.day }}</b>
            <ArrowRight />
            <b>{{ book.asOf }}</b>
            <span>相隔 {{ report.distance }} 个交易日</span>
            <span>
              共同评分
              <b>{{ num(report.shared, 0) }}</b>
              只
            </span>
          </div>
          <label class="rows">
            <span>分界</span>
            <select aria-label="名次分界" v-model.number="threshold">
              <option v-for="n in [5, 10, 20, 50]" :key="n" :value="n">前 {{ n }}%</option>
            </select>
          </label>
        </div>
        <div class="totals" role="group" aria-label="前列变化">
          <button
            v-for="k in cards"
            :key="k"
            @click="choose(k)"
            :aria-pressed="filter === k"
            :class="[k, { picked: filter === k }]"
          >
            <span>{{ heading(k) }}</span>
            <b>{{ num(counts[k], 0) }}</b>
            <TrendingUp v-if="k === 'newTop'" class="up" />
            <TrendingDown v-if="k === 'lostTop'" class="down" />
            <small v-if="k === 'all'">可比 {{ num(matched, 0) }}</small>
            <small v-if="k === 'remain' && pickLimit > 0">第 1–{{ num(pickLimit, 0) }} 名</small>
          </button>
        </div>
        <div class="extra-picks rows wrap" role="group" aria-label="异动筛选">
          <button
            v-for="k in visiblePicks"
            :key="k"
            :aria-pressed="filter === k"
            @click="choose(k)"
            :class="{ picked: filter === k }"
          >
            {{ heading(k) }}
            <span>{{ num(counts[k], 0) }}</span>
          </button>
        </div>
        <details class="rules">
          <summary>
            <Info />
            {{ num(report.shared, 0) }} 只共同股票重排 · 计算说明
          </summary>
          <p>
            两期相隔 {{ report.distance }} 个交易日，前期是
            {{ dt(report.created, true) }} 保存的盘前首份排名，本期采用最新完整评分。前期
            {{ num(report.before, 0) }} 只，本期 {{ num(report.after, 0) }} 只，前 {{ threshold }}% 按
            {{ num(report.shared, 0) }} 只共同股票向上取整。
            两期都只在共同股票中重排，筛选不会改变名次。前移名数等于前期名次减去本期名次。变化条以当前筛选中最大的变动幅度为基准，前移与股价上涨可能方向不同。
          </p>
          <p>
            仅一期有分、上市日期晚于前期的同代码股票不计入升降。可比性仍可能受更名、代码复用和资料更新影响。
            标有「全池」的名次按所选口径在各自评分池内排序，始终排在可比名次之后。排名变化只供复盘，未给评分或仓位加权。
          </p>
          <p v-if="absentFromBook">另有 {{ absentFromBook }} 只前期证券已不在现名录，表中省略。</p>
        </details>
        <p class="warn" v-if="report.oldVersion">两期使用的评分版本不同，名次变化也可能来自模型更新。</p>
      </div>
      <div class="between wrap subbar">
        <div class="rows">
          <b>{{ heading(filter) }}</b>
          <span>{{ num(filtered.length, 0) }} 只</span>
          <button v-if="filter !== 'all'" class="icon sm" aria-label="清除异动筛选" @click="choose('all')">
            <X />
          </button>
        </div>
        <button v-if="scopeHidesPrior && showPriorOnly" class="link" @click="showAbsent">
          查看退出评分池
        </button>
      </div>
      <div class="empty" v-if="!filtered.length">
        <p>{{ rows.length ? '这组没有符合条件的股票' : '当前范围没有可核对的股票' }}</p>
        <button v-if="rows.length && filter !== 'all'" class="btn" @click="choose('all')">
          清除异动筛选
        </button>
        <button class="btn" @click="emit('reset')">查看已评分股票</button>
      </div>
      <div class="move-scroll" ref="table" v-else>
        <table>
          <thead>
            <tr>
              <th>股票 / 行业</th>
              <th
                v-for="(label, k) in columns"
                :key="k"
                :class="'r-' + k"
                :aria-sort="field !== k ? 'none' : desc ? 'descending' : 'ascending'"
              >
                <button :class="{ brand: field === k }" @click="order(k)">
                  {{ label }}
                  <component :is="field !== k ? ArrowUpDown : desc ? ArrowDown : ArrowUp" />
                </button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in subset"
              :key="r.stock.symbol"
              :data-code="r.stock.symbol"
              class="clickable"
              @click="openStock(market, r.stock.symbol)"
            >
              <td>
                <div class="name-row">
                  <input
                    type="checkbox"
                    :aria-label="'对比 ' + r.stock.symbol"
                    :title="'对比 ' + r.stock.name"
                    :checked="choices[market].includes(r.stock.symbol)"
                    :disabled="choices[market].length >= 4 && !choices[market].includes(r.stock.symbol)"
                    @click.stop
                    @change="compareStock(market, r.stock.symbol, false)"
                  />
                  <WatchButton :m="market" :symbol="r.stock.symbol" />
                  <button
                    class="stock-name"
                    :title="reason(r)"
                    @click.stop="openStock(market, r.stock.symbol)"
                  >
                    <b class="ellipsis">{{ r.stock.name }}</b>
                    <small class="ellipsis">{{ r.stock.symbol }} · {{ r.stock.sector }}</small>
                  </button>
                  <button
                    v-if="r.plan"
                    class="member"
                    :aria-label="'查看 ' + r.stock.name + ' 计划'"
                    @click.stop="showPrice(r.stock.symbol)"
                  >
                    计划
                  </button>
                </div>
              </td>
              <td class="r-before" :title="'前期全池 ' + num(r.priorRank, 0)">
                <template v-if="r.before !== null">{{ num(r.before, 0) }}</template>
                <span v-else-if="r.priorRank !== null" class="single-rank">
                  {{ num(r.priorRank, 0) }}
                  <small>全池</small>
                </span>
                <template v-else>—</template>
              </td>
              <td class="r-after" :class="{ brand: r.after !== null && r.after <= pickLimit }">
                <button
                  v-if="r.rank !== null"
                  :aria-label="r.stock.symbol + ' ' + horizon + ' 日计划'"
                  @click.stop="showPrice(r.stock.symbol)"
                >
                  <span v-if="r.after === null" class="single-rank">
                    {{ num(r.rank, 0) }}
                    <small>全池</small>
                  </span>
                  <template v-else>{{ num(r.after, 0) }}</template>
                </button>
                <template v-else>—</template>
              </td>
              <td class="r-move" :class="tone(r.move)">
                <div v-if="r.move !== null" class="move-strip">
                  <div class="rail" aria-hidden="true">
                    <span
                      v-if="r.move !== 0"
                      :style="{
                        width: (Math.abs(r.move) * 50) / maxMove + '%',
                      }"
                      :class="{ negative: r.move < 0 }"
                    />
                  </div>
                  <b>{{ num(r.move, 0, true) }}</b>
                </div>
                <small v-else>{{ views[r.flag as ShiftView] }}</small>
              </td>
              <td class="r-rank">{{ num(r.rank, 0) }}</td>
              <td class="r-score">{{ num(r.score, 1) }}</td>
              <td class="r-change" :class="tone(r.change)">{{ pct(r.change, 2, true, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <Pager
        v-if="filtered.length"
        v-model:page="page"
        v-model:size="size"
        :count="count"
        :total="filtered.length"
      />
      <WatchImport ref="importer" />
    </template>
  </div>
</template>
<style scoped>
.rank-moves {
  container-type: inline-size;
  min-width: 0;
}
.topbar {
  gap: 10px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--line);
}
.topbar .tools {
  gap: 8px;
}
.topbar label,
.status label {
  color: var(--sub);
  font-size: 12px;
  gap: 6px;
}
.time-control select,
.status select {
  height: 30px;
  padding-block: 3px;
  font-size: 12px;
  color: var(--ink);
}
.topbar .options {
  gap: 14px;
}
.topbar .mode button {
  font-size: 12px;
}
.overview {
  background: var(--surface);
  padding: 12px 20px 10px;
  border-bottom: 1px solid var(--line);
}
.status {
  font-size: 13px;
  color: var(--sub);
  gap: 6px 14px;
}
.status > .rows {
  gap: 7px;
}
.status b {
  color: var(--ink);
  font-weight: 600;
}
.status svg {
  width: 15px;
  height: 15px;
}
.status .rows > span {
  padding-left: 10px;
}
.totals {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 9px 0 8px;
}
.totals button {
  display: grid;
  align-items: center;
  grid-template-columns: 1fr auto;
  gap: 3px 6px;
  text-align: left;
  border: 1px solid var(--line);
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--surface);
  color: var(--sub);
  font-size: 12px;
  line-height: 1.4;
}
.totals button span {
  grid-column: 1/-1;
}
.totals button b {
  font-size: 22px;
  line-height: 1.25;
  font-weight: 650;
  color: var(--ink);
}
.totals svg {
  width: 24px;
  height: 22px;
  opacity: 0.87;
}
.totals small {
  font-size: 12px;
}
.totals button.picked,
.totals button:hover {
  border-color: color-mix(in srgb, var(--brand) 65%, var(--line));
  background: var(--brand-bg);
  color: var(--brand);
}
.totals button.picked b {
  color: var(--brand);
}
.extra-picks {
  margin-inline: -6px;
  gap: 4px;
}
.extra-picks button {
  font-size: 12px;
  line-height: 1.4;
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 7px 9px;
  border-radius: 5px;
  color: var(--sub);
}
.extra-picks span {
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}
.extra-picks button.picked,
.extra-picks button:hover {
  color: var(--brand);
  background: var(--brand-bg);
}
.extra-picks button.picked span {
  color: inherit;
}
.rules {
  font-size: 12px;
  line-height: 1.6;
  margin-top: 5px;
}
.rules summary {
  color: var(--brand);
  list-style: none;
  display: inline-flex;
  gap: 6px;
  align-items: center;
  cursor: pointer;
}
.rules summary::-webkit-details-marker {
  display: none;
}
.rules summary svg {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
}
.rules p {
  color: var(--sub);
  margin: 7px 0 0;
}
.warn {
  font-size: 12px;
  margin: 6px 0 0;
}
.subbar {
  padding: 10px 20px;
  font-size: 12px;
  gap: 6px;
}
.subbar .rows {
  gap: 8px;
  color: var(--sub);
}
.subbar .rows b {
  color: var(--ink);
  font-size: 13px;
}
.subbar .link {
  font-size: 12px;
}
.subbar .icon {
  height: 20px;
  width: 20px;
}

.move-scroll {
  max-height: clamp(296px, calc(100vh - 670px), 695px);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.move-scroll table {
  font-size: 13px;
  table-layout: fixed;
  width: 100%;
  min-width: 0;
  border-collapse: separate;
  border-spacing: 0;
}
.move-scroll th,
.move-scroll td {
  padding: 0 10px;
  text-align: right;
  white-space: nowrap;
}
.move-scroll .r-before,
.move-scroll .r-after {
  width: 10%;
}
.move-scroll .r-rank,
.move-scroll .r-score {
  width: 10%;
}
.move-scroll .r-change {
  width: 12%;
}
.move-scroll .r-move {
  width: 20%;
}
.move-scroll th {
  font-size: 12px;
  height: 36px;
  position: sticky;
  top: 0;
  background: var(--flat);
  z-index: 2;
}
.move-scroll th:first-child,
.move-scroll td:first-child {
  text-align: left;
  padding-left: 15px;
}
.move-scroll th button {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  font-size: inherit;
}
.move-scroll th button svg {
  width: 12px;
  height: 12px;
}
.move-scroll td {
  height: 54px;
}
.move-scroll td.v-gap span {
  display: inline-block;
  margin-right: 6px;
  font-size: 11px;
  font-weight: 600;
}
.name-row {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 2px;
}
.name-row input {
  width: 13px;
  height: 13px;
  accent-color: var(--brand);
  flex-shrink: 0;
}
.stock-name {
  min-width: 0;
  text-align: left;
  display: grid;
  gap: 3px;
  line-height: 1.3;
  color: var(--ink);
}
.stock-name:hover,
.short-tag {
  color: var(--brand);
}
.stock-name small {
  font-size: 11px;
  color: var(--sub);
}
.long-tag {
  color: var(--long-key);
}
.member {
  margin-left: auto;
  flex-shrink: 0;
  font-size: 10px;
  padding: 3px 4px;
  background: var(--brand-bg);
  border-radius: 4px;
  color: var(--brand);
}
.r-after button {
  color: inherit;
  font-weight: 650;
  padding: 7px 0 7px 7px;
}
.single-rank {
  display: inline-grid;
  color: var(--sub);
  font-weight: 500;
  line-height: 1.4;
}
.single-rank small {
  font-size: 10.5px;
  font-weight: 400;
}
.r-after button:hover {
  text-decoration: underline;
}
.r-before {
  color: var(--sub);
}
.move-strip {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: flex-end;
}
.move-strip b {
  min-width: 46px;
  color: inherit;
}
.rail {
  width: min(100px, 60%);
  height: 5px;
  position: relative;
  border-radius: 4px;
  background: color-mix(in srgb, var(--line) 65%, var(--surface));
}
.rail:after {
  content: '';
  background: var(--muted);
  position: absolute;
  left: 50%;
  width: 1px;
  height: 11px;
  top: -3px;
}
.rail span {
  display: block;
  background: currentColor;
  position: absolute;
  left: 50%;
  top: 0;
  bottom: 0;
  min-width: 1px;
  border-radius: 0 4px 4px 0;
}
.rail .negative {
  left: auto;
  right: 50%;
  border-radius: 4px 0 0 4px;
}
.empty p {
  line-height: 1.6;
  max-width: 470px;
  white-space: normal;
}
@container (max-width:960px) {
  .topbar .options {
    gap: 8px;
  }
  .status .rows > span {
    padding-left: 1px;
  }
  .move-scroll .r-rank {
    display: none;
  }
  .move-scroll .r-before,
  .move-scroll .r-after {
    width: 11%;
  }
  .move-scroll .r-score {
    width: 11%;
  }
  .move-scroll .r-change {
    width: 14%;
  }
  .move-scroll .r-move {
    width: 21%;
  }
  .totals small {
    display: none;
  }
}
@container (max-width:720px) {
  .topbar,
  .overview,
  .subbar {
    padding-inline: 13px;
  }
  .status > .rows {
    font-size: 12px;
    gap: 4px 8px;
  }
  .topbar .tools {
    gap: 6px;
  }
  .totals {
    gap: 6px;
  }
  .totals button {
    padding: 8px 9px;
  }
  .totals button b {
    font-size: 18px;
  }
  .totals svg {
    width: 18px;
    height: 16px;
  }
  .extra-picks button {
    padding: 6px 8px 6px 6px;
  }
  .move-scroll .r-score {
    display: none;
  }
  .move-scroll .r-change {
    width: 17%;
  }
  .move-scroll .r-before,
  .move-scroll .r-after {
    width: 13%;
  }
  .move-scroll th,
  .move-scroll td {
    padding-inline: 6px;
  }
  .move-strip {
    gap: 3px;
  }
  .member {
    display: none;
  }
  .move-scroll {
    max-height: 62vh;
  }
}
@container (max-width:560px) {
  .totals button {
    display: flex;
    flex-direction: column-reverse;
    padding: 7px 2px;
    gap: 2px;
  }
  .totals button span {
    font-size: 11px;
  }
  .totals svg,
  .name-row input,
  .rail,
  .move-scroll .r-change {
    display: none;
  }
  .topbar .options {
    width: 100%;
  }
  .topbar,
  .overview,
  .subbar {
    padding-block: 8px;
  }
  .topbar {
    gap: 6px;
  }
  .status .rows > span {
    display: none;
  }
  .status > .rows {
    gap: 5px;
  }
  .status select {
    padding-inline: 6px;
  }
  .status .time-control select {
    width: 113px;
  }
  .status {
    gap: 6px;
  }
  .extra-picks button {
    padding: 6px;
    gap: 4px;
  }
  .totals {
    margin-bottom: 4px;
  }
  .rules {
    margin-top: 2px;
  }
  .move-scroll .r-before,
  .move-scroll .r-after {
    width: 17%;
  }
  .move-scroll .r-move {
    width: 24%;
  }
  .move-scroll th,
  .move-scroll td {
    font-size: 12px;
    padding-inline: 4px;
  }
  .move-scroll th button {
    font-size: 11px;
    gap: 2px;
  }
  .move-scroll td:first-child,
  .move-scroll th:first-child {
    padding-left: 6px;
  }
  .move-scroll .r-move small {
    font-size: 11px;
  }
  .stock-name small {
    font-size: 10.5px;
  }
  .topbar .btn {
    font-size: 12px;
    padding: 6px 8px;
  }
}
@container (max-width:380px) {
  .topbar,
  .overview,
  .subbar {
    padding-inline: 9px;
  }
  .topbar .btn {
    font-size: 11px;
    padding: 6px;
  }
  .topbar .mode button {
    padding-inline: 5px;
    font-size: 11px;
  }
  .totals {
    gap: 4px;
  }
  .totals button b {
    font-size: 16px;
  }
  .totals button span {
    font-size: 10.5px;
  }
  .move-scroll th button svg {
    width: 10px;
    height: 10px;
  }
  .move-scroll th,
  .move-scroll td {
    padding-inline: 2px;
  }
  .move-scroll .r-move small {
    font-size: 10px;
  }
  .move-scroll th button {
    font-size: 10.5px;
    gap: 1px;
  }
  .rules summary {
    font-size: 11px;
    gap: 3px;
  }
  .move-scroll .r-move {
    width: 25%;
  }
}
@container (max-width:335px) {
  .topbar .options {
    gap: 6px;
    justify-content: space-between;
  }
  .options :deep(.period button) {
    padding-inline: 5px;
    font-size: 12px;
  }
  .options :deep(.period span) {
    display: none;
  }
  .topbar .mode button {
    font-size: 12px;
    padding-inline: 6px;
  }
  .status .time-control select {
    width: 103px;
    font-size: 11px;
  }
  .status select {
    padding-inline: 3px;
    font-size: 11px;
  }
  .status > .rows {
    gap: 3px;
    font-size: 11px;
  }
  .extra-picks button {
    font-size: 11px;
    padding: 5px;
  }
  .extra-picks {
    gap: 3px;
  }
}
</style>
