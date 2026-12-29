<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ArrowUpDown, Columns3, Download, Star, X, Info, ChevronDown } from '@lucide/vue'
import { active, market, version, openStock, go } from '../state'
import { choices, compareStock } from '../compare'
import { num, price, tone, pct } from '../format'
import { csv, paginate } from '../data'
import {
  arrange,
  captions,
  checkPool,
  modes,
  options,
  rangeLabel,
  sortDual,
  subsetFor,
  type RankingBasis,
  type RankingPick,
  type DualRow,
  type RankKey,
} from '../horizonMap'
import type { Market, Stock } from '../types'
import Pager from './Pager.vue'
import WatchButton from './WatchButton.vue'
import WatchImport from './WatchImport.vue'

const props = defineProps<{
  book: { id: number; market: Market; asOf: string; items: Stock[] }
  rows: Stock[]
  plansOnly?: boolean
}>()
const emit = defineEmits<{ reset: []; choose: [value: RankingPick] }>()
const collapsed = ref(!!props.plansOnly)
const pointed = ref<number | null>(null)
const basis = ref<RankingBasis>('composite')
const pick = ref<RankingPick>(props.plansOnly ? 'plans' : 'all')
const field = ref<RankKey>('sum')
const ascending = ref(true)
const table = ref<HTMLElement>()
const importer = ref<InstanceType<typeof WatchImport>>()
const directions = {
  short: '5 日名次',
  long: '63 日名次',
  gap: '名次差',
  change: '当日涨跌',
  price: '收盘价',
} as const
const pool = computed(() => {
  const b = props.book
  if (
    b.id !== version.value ||
    b.market !== market.value ||
    active.value.asOf !== b.asOf ||
    active.value.coverage.provisional
  )
    return null
  return checkPool(b.items, b.market, b.asOf, active.value.coverage.rated)
})
const n = computed(() => pool.value?.size ?? 0)
const canUse = computed(() => !!pool.value && (basis.value === 'composite' || pool.value.blend))
const baskets = computed(() => [
  new Set(active.value.plans['5'].items.map((q) => q.symbol)),
  new Set(active.value.plans['63'].items.map((q) => q.symbol)),
])
const chart = computed(() => {
  const [short, long] = baskets.value
  return arrange(canUse.value ? props.rows : [], n.value, basis.value, short, long)
})
const counts = computed(() =>
  Object.fromEntries(
    (Object.keys(options) as (keyof typeof options)[]).map((k) => [
      k,
      chart.value.rows.filter((r) => subsetFor(k, r)).length,
    ]),
  ),
)
const peak = computed(() => Math.max(...chart.value.cells, 1))
const selectedCells = computed(() => new Set(filtered.value.map((r) => r.cell)))
const showCell = computed(() => pointed.value ?? (typeof pick.value === 'number' ? pick.value : null))
watch(pick, (value) => emit('choose', value))
watch(chart, () => {
  pointed.value = null
})
const picked = computed(() =>
  typeof pick.value === 'number'
    ? '5 日 ' + captions[pick.value % 5] + ' · 63 日 ' + captions[Math.floor(pick.value / 5)]
    : options[pick.value],
)
const filtered = computed(() =>
  sortDual(
    chart.value.rows.filter((r) => subsetFor(pick.value, r)),
    field.value,
    ascending.value,
  ),
)
const { page, size, count, subset } = paginate(() => filtered.value, 15)
const lost = computed(() => props.rows.length - chart.value.rows.length)
const modesHelp = computed(() =>
  basis.value === 'composite'
    ? '综合排名沿用本次评分的完整次序。可能受风险、财报与资料覆盖影响。'
    : '量价融合只看量价模型。为在同一组股票里比较，先去掉未评分的股票再按原顺序重编号。',
)
watch([page, filtered], () => table.value?.scrollTo(0, 0))
watch(
  () => props.book,
  () => {
    pick.value = 'all'
    basis.value = 'composite'
  },
)
function choose(value: RankingPick) {
  pick.value = pick.value === value ? 'all' : value
}
function order(key: RankKey) {
  ascending.value =
    field.value === key ? !ascending.value : key === 'short' || key === 'long' || key === 'sum'
  field.value = key
}
function label(i: number) {
  return (
    '短期 ' +
    rangeLabel(i % 5, n.value) +
    '，长期 ' +
    rangeLabel(Math.floor(i / 5), n.value) +
    '，' +
    chart.value.cells[i] +
    ' 只'
  )
}
function color(i: number) {
  const k = Math.sqrt(i / peak.value)
  return { '--depth': i ? Math.round(5 + k * 81) + '%' : '0%' }
}
function note(row: DualRow) {
  const s = row.stock
  return [
    s.name,
    s.sector,
    s.shortBlock ? '短期 · ' + s.shortBlock : '',
    s.longBlock ? '长期 · ' + s.longBlock : '',
  ]
    .filter(Boolean)
    .join(' / ')
}
function direction(row: DualRow) {
  return row.short === row.long ? '相同' : row.short < row.long ? '短期靠前' : '长期靠前'
}
function openWatch() {
  if (!canUse.value) return
  importer.value?.open(
    subset.value.map(({ stock: s }) => ({
      name: s.name,
      symbol: s.symbol,
      market: s.market,
      snapshot: props.book.id,
    })),
  )
}
function save() {
  if (!canUse.value || !filtered.value.length) return
  csv(
    '周期对照-' + props.book.market + '-' + props.book.asOf + '-' + modes[basis.value],
    [
      '市场',
      '收盘日',
      '排名口径',
      '当前分组',
      '全市场已评分数',
      '代码',
      '名称',
      '行业',
      '5日名次',
      '63日名次',
      '绝对名次差',
      '名次较前的周期',
      '收盘价',
      '当日涨跌（%）',
      '入选计划周期',
      '短期限制',
      '长期限制',
    ],
    filtered.value.map((r) => [
      props.book.market,
      props.book.asOf,
      modes[basis.value],
      picked.value,
      n.value,
      r.stock.symbol,
      r.stock.name,
      r.stock.sector,
      r.short,
      r.long,
      r.gap,
      direction(r),
      r.stock.price,
      r.stock.change,
      r.planned,
      r.stock.shortBlock,
      r.stock.longBlock,
    ]),
  )
}
</script>
<template>
  <section class="horizon-board" aria-label="短期与长期排名">
    <div class="empty" v-if="!canUse">
      <p>同日的双周期名次尚未齐备。请在完整收盘数据更新后查看。</p>
    </div>
    <template v-else>
      <div class="map-tools between wrap">
        <div class="rows wrap">
          <div class="segment compact">
            <button
              v-for="(title, k) in modes"
              :key="k"
              :class="{ on: basis === k }"
              :aria-pressed="basis === k"
              :disabled="k === 'blend' && !pool?.blend"
              @click="basis = k"
            >
              {{ title }}
            </button>
          </div>
          <span class="sub summary-count">
            可比
            <b>{{ num(chart.rows.length, 0) }}</b>
            / {{ num(n, 0) }} 只
            <span v-if="lost">· 另有 {{ num(lost, 0) }} 只未评分</span>
          </span>
        </div>
        <div class="rows wrap tools">
          <button class="btn sm" :disabled="!subset.length" @click="openWatch">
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
      <div class="agreement-layout">
        <div class="zone" :class="{ collapsed }">
          <div class="zone-title between">
            <button class="zone-switch" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
              <b>双周期分布</b>
              <ChevronDown />
            </button>
            <b class="map-title">双周期分布</b>
            <span class="legend">
              <span v-if="pick !== 'all' && filtered.length" class="marked">含所选股票</span>
              少
              <i></i>
              多
            </span>
          </div>
          <div class="zone-grid" role="group" aria-label="按两种周期的排名分组">
            <div class="corner">
              <span>5 日 →</span>
              <span>63 日 ↓</span>
            </div>
            <span class="axis" v-for="(item, i) in captions" :key="i" :title="rangeLabel(i, n)">
              {{ item }}
            </span>
            <template v-for="(row, y) in captions" :key="row">
              <span class="axis left-axis" :title="rangeLabel(y, n)">{{ row }}</span>
              <button
                v-for="(v, x) in chart.cells.slice(5 * y, 5 * y + 5)"
                :key="x"
                class="zone-cell"
                :style="color(v)"
                :class="{
                  selected: pick === 5 * y + x || (pick !== 'all' && selectedCells.has(5 * y + x)),
                  deep: v > peak * 0.6,
                  pointed: pointed === 5 * y + x,
                }"
                @mouseenter="pointed = 5 * y + x"
                @mouseleave="pointed = null"
                @focus="pointed = 5 * y + x"
                @blur="pointed = null"
                :aria-pressed="pick === 5 * y + x"
                :aria-label="label(5 * y + x)"
                :title="label(5 * y + x)"
                :disabled="!v && pick !== 5 * y + x"
                @click="choose(5 * y + x)"
              >
                {{ v ? num(v, 0) : '·' }}
              </button>
            </template>
          </div>
          <div class="guide">
            <p class="help" v-if="showCell == null">
              按已评分股票的名次分五档，筛选不改变名次。点格子查看名单。
            </p>
            <p class="help" v-else>
              <b>5 日</b>
              {{ rangeLabel(showCell % 5, n) }}　
              <b>63 日</b>
              {{ rangeLabel(Math.floor(showCell / 5), n) }}
              <br />
              {{ num(chart.cells[showCell], 0) }} 只，占当前可比股票的
              {{ pct(chart.cells[showCell] / Math.max(chart.rows.length, 1), 1, false, false) }}
            </p>
            <details class="about-ranks">
              <summary>
                <Info />
                排名与分组口径
              </summary>
              <p>{{ modesHelp }}</p>
              <p>
                “短期靠前”指短期位于前 20% 且长期位于后
                60%，长期靠前同理。名次差取两者之差的绝对值。默认按两期名次之和升序排列，同和时短期靠前者优先。
              </p>
              <p>计划候选来自本期两份计划，包含仅观察项。两个周期同时靠前不保证收益。切换视角不改变计划。</p>
            </details>
          </div>
        </div>
        <div class="dual-list">
          <div class="picks rows wrap" role="group" aria-label="周期排名筛选">
            <button
              v-for="(title, k) in options"
              :key="k"
              :class="{ on: pick === k }"
              :aria-pressed="pick === k"
              @click="choose(k)"
            >
              {{ title }}
              <span>{{ num(counts[k], 0) }}</span>
            </button>
          </div>
          <div class="pair-status between wrap">
            <span>
              <b>{{ picked }}</b>
              · {{ num(filtered.length, 0) }} 只
              <button v-if="pick !== 'all'" class="icon sm" aria-label="清除周期分组" @click="pick = 'all'">
                <X />
              </button>
            </span>
            <button class="link" :class="{ sub: field !== 'sum' }" @click="order('sum')">
              按名次和
              <component :is="field !== 'sum' ? ArrowUpDown : ascending ? ArrowUp : ArrowDown" />
            </button>
          </div>
          <div v-if="!filtered.length" class="empty">
            <p>当前条件下没有可比较的股票</p>
            <button class="btn" v-if="chart.rows.length" @click="pick = 'all'">清除周期分组</button>
            <button class="btn" v-else @click="emit('reset')">查看已评分股票</button>
          </div>
          <div class="pair-scroll" ref="table" v-else>
            <table>
              <thead>
                <tr>
                  <th>股票 / 行业</th>
                  <th
                    v-for="(title, k) in directions"
                    :key="k"
                    :class="'v-' + k"
                    :aria-sort="field !== k ? 'none' : ascending ? 'ascending' : 'descending'"
                  >
                    <button @click="order(k)" :class="{ brand: field === k }">
                      {{ title }}
                      <component :is="field !== k ? ArrowUpDown : ascending ? ArrowUp : ArrowDown" />
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="r in subset"
                  :key="r.stock.symbol"
                  class="clickable"
                  @mouseenter="pointed = r.cell"
                  @mouseleave="pointed = null"
                  @focusin="pointed = r.cell"
                  @focusout="pointed = null"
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
                        :title="note(r)"
                        @click.stop="openStock(market, r.stock.symbol)"
                      >
                        <b class="ellipsis">{{ r.stock.name }}</b>
                        <small class="ellipsis">{{ r.stock.symbol }} · {{ r.stock.sector }}</small>
                      </button>
                      <span class="member" v-if="r.planned" :title="'计划候选 · ' + r.planned">
                        {{ r.planned }}
                      </span>
                    </div>
                  </td>
                  <td v-for="h in ['short', 'long'] as const" :key="h" :class="'v-' + h">
                    <button
                      class="rank-button"
                      :aria-label="r.stock.symbol + (h === 'short' ? ' 短期计划' : ' 长期计划')"
                      :title="(h === 'short' ? r.stock.shortBlock : r.stock.longBlock) || '查看本周期计划'"
                      @click.stop="openStock(market, r.stock.symbol, 'plan', h === 'short' ? '5' : '63')"
                    >
                      <b>{{ num(r[h], 0) }}</b>
                      <i><em :style="{ width: ((n - r[h] + 1) * 100) / n + '%' }" /></i>
                    </button>
                  </td>
                  <td class="v-gap" :title="direction(r)">
                    <span :class="r.short < r.long ? 'short-tag' : r.short > r.long ? 'long-tag' : ''">
                      {{ r.short === r.long ? '同' : r.short < r.long ? '短' : '长' }}
                    </span>
                    {{ num(r.gap, 0) }}
                  </td>
                  <td class="v-change" :class="tone(r.stock.change)">
                    {{ pct(r.stock.change, 2, true, true) }}
                  </td>
                  <td class="v-price">
                    {{ price(r.stock.price, market) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <Pager v-model:page="page" v-model:size="size" :count="count" :total="filtered.length" />
        </div>
      </div>
      <div class="pair-note">
        点名次查看对应周期计划。条形越长，名次越靠前。“短 /
        长”标出名次较前的周期。常用方案只保存上方筛选条件和当前页签。
      </div>
      <WatchImport ref="importer" />
    </template>
  </section>
</template>
<style scoped>
.horizon-board {
  border-top: 1px solid var(--line);
  container-type: inline-size;
  font-variant-numeric: tabular-nums;
  --long-key: light-dark(#4265ab, #9dbaff);
}
.map-tools {
  gap: 10px;
  padding: 12px 20px;
}
.summary-count {
  font-size: 12px;
}
.summary-count b {
  color: var(--ink);
}
.agreement-layout {
  display: grid;
  grid-template-columns: minmax(320px, 33%) minmax(0, 1fr);
  border-block: 1px solid var(--line);
}
.zone {
  padding: 19px 20px 16px;
  background: linear-gradient(115deg, var(--surface) 25%, var(--flat));
  border-right: 1px solid var(--line);
}
.zone-switch {
  display: none;
}
.guide {
  align-self: start;
}
.guide .help {
  min-height: 42px;
}
.guide .help b {
  color: var(--ink);
}
.zone-title {
  font-size: 14px;
  color: var(--ink);
  margin-bottom: 10px;
}
.legend {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 11px;
  color: var(--sub);
}
.marked {
  padding: 2px 5px;
  border: 1px solid var(--brand);
  border-radius: 4px;
  color: var(--brand);
  margin-right: 4px;
}
.legend i {
  display: block;
  width: 52px;
  background: linear-gradient(90deg, var(--brand-bg), #087b74);
  height: 7px;
  border-radius: 4px;
}
.zone-grid {
  display: grid;
  grid-template-columns: 1.15fr repeat(5, minmax(0, 1fr));
  grid-template-rows: 34px repeat(5, clamp(32px, 3.3cqw, 54px));
  gap: 4px;
  align-items: stretch;
}
.corner {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 1px;
  color: var(--sub);
  line-height: 1.36;
  font-size: 11px;
}
.corner span:first-child {
  align-self: flex-end;
  color: var(--brand);
}
.corner span + span {
  color: var(--long-key);
}
.axis {
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 500;
  font-size: clamp(10px, 0.97cqw, 12px);
  color: var(--sub);
  white-space: nowrap;
}
.left-axis {
  justify-content: flex-start;
}
.zone-cell {
  font-size: clamp(12px, 1.08cqw, 15px);
  font-weight: 600;
  color: var(--ink);
  border-radius: 5px;
  background: color-mix(in srgb, #167b78 var(--depth), var(--flat));
  transition: background-color 0.12s;
  min-width: 0;
  padding: 0;
}
.zone-cell.deep {
  color: white;
}
.zone-cell.selected {
  box-shadow:
    0 0 0 1px var(--surface) inset,
    0 0 0 2px var(--brand) inset;
}
.zone-cell:hover:not(:disabled),
.zone-cell.pointed {
  outline: 2px solid var(--brand);
  outline-offset: 0;
  box-shadow: 0 0 0 2px var(--surface) inset;
}
.zone-cell:focus-visible {
  outline: 2px solid var(--gold);
  outline-offset: 1px;
}
.zone-cell:disabled {
  color: var(--muted);
  opacity: 1;
}
.help,
.about-ranks p,
.pair-note {
  line-height: 1.7;
  font-size: 12px;
  color: var(--sub);
}
.help {
  margin: 14px 0 8px;
}
.pair-note {
  padding: 10px 20px;
}
.about-ranks p {
  margin: 9px 0;
}
.about-ranks summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: 500;
  color: var(--brand);
  font-size: 12px;
  cursor: pointer;
}
.about-ranks svg,
.pair-status svg {
  width: 14px;
  height: 14px;
}
.dual-list {
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--surface);
}
.picks {
  padding: 14px 16px 0;
  gap: 6px;
}
.picks button {
  border-radius: 5px;
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 6px 9px;
  font-size: 12px;
  color: var(--sub);
  white-space: nowrap;
}
.picks button span {
  font-variant-numeric: tabular-nums;
  font-size: 11px;
  color: var(--muted);
}
.picks button:hover,
.picks button.on {
  background: var(--brand-bg);
  color: var(--brand);
  font-weight: 600;
}
.picks button.on span {
  color: inherit;
}
.pair-status {
  font-size: 12px;
  color: var(--sub);
  padding: 0 20px;
  min-height: 42px;
}
.pair-status button {
  font-size: 12px;
}
.pair-status b {
  color: var(--ink);
}
.pair-status .icon {
  margin-left: 3px;
}
.pair-scroll {
  max-height: clamp(296px, calc(100vh - 598px), 695px);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.pair-scroll table {
  font-size: 13px;
  table-layout: fixed;
  width: 100%;
  min-width: 0;
  border-collapse: separate;
  border-spacing: 0;
}
.pair-scroll th,
.pair-scroll td {
  padding: 0 10px;
  text-align: right;
  white-space: nowrap;
}
.pair-scroll .v-short,
.pair-scroll .v-long {
  width: 15.5%;
}
.pair-scroll .v-gap {
  width: 13%;
}
.pair-scroll .v-change,
.pair-scroll .v-price {
  width: 14%;
}
.pair-scroll th {
  font-size: 12px;
  height: 36px;
  position: sticky;
  top: 0;
  background: var(--flat);
  z-index: 2;
}
.pair-scroll th:first-child,
.pair-scroll td:first-child {
  text-align: left;
  padding-left: 15px;
}
.pair-scroll th button {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  font-size: inherit;
}
.pair-scroll th button svg {
  width: 12px;
  height: 12px;
}
.pair-scroll td {
  height: 54px;
}
.pair-scroll td.v-gap span {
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
.rank-button {
  display: inline-grid;
  gap: 5px;
  text-align: right;
  width: 100%;
  max-width: 82px;
  font-size: 13px;
  line-height: 1.1;
  padding: 5px 0;
}
.rank-button:hover b {
  text-decoration: underline;
}
.rank-button i {
  display: block;
  height: 4px;
  border-radius: 4px;
  background: var(--line);
}
.rank-button em {
  display: block;
  border-radius: 4px;
  height: 100%;
  min-width: 1px;
  background: var(--brand);
}
.v-long .rank-button em {
  background: var(--long-key);
}
.dual-list :deep(.pager) {
  font-size: 12px;
  margin-top: auto;
}
.tools svg {
  height: 14px;
  width: 14px;
}
@container (max-width:1065px) {
  .pair-scroll .v-price {
    display: none;
  }
  .pair-scroll .v-change {
    width: 17%;
  }
  .pair-scroll .v-gap {
    width: 16%;
  }
  .pair-scroll .v-short,
  .pair-scroll .v-long {
    width: 16%;
  }
  .pair-scroll td,
  .pair-scroll th {
    padding-inline: 6px;
  }
  .zone {
    padding-inline: 14px;
  }
  .picks {
    gap: 4px;
    padding-inline: 8px;
  }
  .picks button {
    padding-inline: 6px;
  }
}
@container (max-width:860px) {
  .agreement-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .zone {
    border: 0;
    border-bottom: 1px solid var(--line);
    display: grid;
    grid-template-columns: minmax(280px, 52%) 1fr;
    column-gap: 20px;
    align-items: start;
  }
  .zone-title {
    grid-column: 1 / -1;
  }
  .map-title {
    display: none;
  }
  .zone-switch {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: inherit;
  }
  .zone-switch svg {
    width: 15px;
    height: 15px;
    color: var(--brand);
    transform: rotate(180deg);
  }
  .collapsed .zone-switch svg {
    transform: none;
  }
  .zone.collapsed .legend,
  .zone.collapsed .zone-grid,
  .zone.collapsed .guide {
    display: none;
  }
  .zone.collapsed {
    padding-block: 12px;
  }
  .zone.collapsed .zone-title {
    margin-bottom: 0;
  }
  .zone-grid {
    grid-row: 2;
    grid-template-rows: 34px repeat(5, 32px);
  }
  .help {
    margin: 6px 0 10px;
  }
  .guide {
    align-self: center;
  }
  .pair-scroll {
    max-height: 65vh;
  }
  .axis {
    font-size: 11px;
  }
  .picks {
    padding-inline: 14px;
  }
}
@container (max-width:560px) {
  .map-tools {
    padding: 12px;
    gap: 8px;
  }
  .map-tools .rows {
    gap: 6px;
  }
  .summary-count {
    font-size: 11px;
  }
  .zone {
    display: block;
    padding: 14px;
  }
  .zone-grid {
    gap: 3px;
    grid-template-rows: 33px repeat(5, clamp(31px, 9cqw, 40px));
  }
  .axis {
    font-size: clamp(9px, 2.8cqw, 11px);
  }
  .pair-note,
  .pair-status {
    padding-inline: 12px;
  }
  .picks {
    padding: 9px 7px 0;
  }
  .picks button {
    padding: 6px;
    gap: 3px;
  }
  .name-row input {
    display: none;
  }
  .pair-scroll .v-change {
    display: none;
  }
  .pair-scroll .v-short,
  .pair-scroll .v-long,
  .pair-scroll .v-gap {
    width: 20%;
  }
  .pair-scroll th,
  .pair-scroll td {
    padding-inline: 6px;
    font-size: 12px;
  }
  .pair-scroll th:first-child,
  .pair-scroll td:first-child {
    padding-left: 7px;
  }
  .pair-scroll th button {
    font-size: 11px;
    gap: 1px;
  }
  .member {
    display: none;
  }
}
@container (max-width:360px) {
  .map-tools .btn {
    font-size: 11px;
    padding: 5px;
  }
  .pair-scroll td,
  .pair-scroll th {
    padding-inline: 3px;
  }
  .pair-scroll th button svg {
    width: 10px;
  }
  .rank-button {
    font-size: 12px;
  }
  .pair-scroll td.v-gap span {
    margin-right: 2px;
  }
  .pair-scroll th button {
    font-size: 10.5px;
  }
}
</style>
