<script setup lang="ts">
import { computed, ref, shallowRef, watch, nextTick } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChartNoAxesColumn,
  ChevronRight,
  Download,
  LoaderCircle,
  Search,
} from '@lucide/vue'
import { api } from '../api'
import { active, market, version, message, openStock, viewQuote, horizon } from '../state'
import { csv, sortValue } from '../data'
import { num, pct, code, tone } from '../format'
import {
  sectors,
  measures,
  type ReturnMatrix,
  type Measure,
  type PeriodCell,
  type SectorChange,
} from '../rotation'
import type { Stock, Num, Market } from '../types'
import WatchButton from './WatchButton.vue'
const props = defineProps<{ book?: { id: number; market: Market; items: Stock[] } }>()
const emit = defineEmits<{ focus: [name: string] }>()
const span = ref(Number(horizon.value)),
  minimum = ref(3),
  rated = ref(false)
const data = shallowRef<ReturnMatrix>()
const measure = ref<Measure>('median')
const loading = ref(false),
  error = ref(''),
  attempt = ref(0),
  query = ref('')
const order = ref(0),
  desc = ref(true),
  which = ref(0),
  name = ref(''),
  best = ref(true)
const viewport = ref<HTMLElement>()
watch(viewport, (node, _, onCleanup) => {
  if (!node) return
  const observer = new ResizeObserver(() => {
    const chosen = node.querySelector<HTMLElement>('td [aria-pressed=true]')
    if (!chosen) return
    const head = node.querySelector('th')?.clientWidth || 0
    const visible = node.getBoundingClientRect()
    const cell = chosen.getBoundingClientRect()
    if (cell.left < visible.left + head || cell.right > visible.right - 8) {
      node.scrollLeft += cell.left - visible.left - (node.clientWidth + head - cell.width) / 2
    }
  })
  observer.observe(node)
  onCleanup(() => observer.disconnect())
})
const groups = computed(() =>
  data.value && props.book ? sectors(data.value, props.book.items, rated.value) : [],
)
function field(cell: PeriodCell) {
  return cell.count >= minimum.value ? cell[measure.value] : null
}
const ranking = computed(() =>
  groups.value
    .filter(
      (g) =>
        g.sector.toLowerCase().includes(query.value.trim().toLowerCase()) &&
        g.periods.some((p) => field(p) != null),
    )
    .sort(
      (a, b) =>
        sortValue(field(a.periods[order.value]), field(b.periods[order.value]), desc.value) ||
        b.periods[order.value].count - a.periods[order.value].count ||
        a.sector.localeCompare(b.sector),
    ),
)
const current = computed(() => ranking.value.find((g) => g.sector === name.value) || ranking.value[0])
const point = computed(() => current.value?.periods[which.value])
const stats = computed(() => {
  const cell = groups.value.map((g) => g.periods[which.value]).filter((c) => field(c) != null)
  return {
    sectors: cell.length,
    number: cell.reduce((s, c) => s + c.count, 0),
    up: cell.filter((c) => c.median! > 0).length,
    ahead: cell.filter((c) => c.relative! > 0).length,
  }
})
const movers = computed(() => {
  const matrix = data.value
  if (!current.value || !matrix) return []
  return current.value.stocks
    .map((s) => ({ s, r: matrix.changes[s.symbol][which.value] }))
    .filter((x) => x.r != null)
    .sort((a, b) => sortValue(a.r, b.r, best.value) || a.s.symbol.localeCompare(b.s.symbol))
})
const title = computed(() =>
  data.value ? data.value.dates[which.value] + ' 至 ' + data.value.dates[which.value + 1] : '',
)
const breaks: Record<number, number> = { 1: 0.04, 5: 0.08, 20: 0.16, 63: 0.32 }
const limit = computed(() => (measure.value === 'breadth' ? 0.45 : breaks[span.value]))
function label(value: Num, full = false) {
  if (value == null) return '—'
  const places = full ? 2 : 1
  if (measure.value === 'relative') return num(value * 100, places, true) + (full ? ' 个百分点' : '')
  return full
    ? pct(value, places, false, measure.value !== 'breadth')
    : num(value * 100, places, measure.value !== 'breadth')
}
function paint(value: Num) {
  if (value == null) return {}
  const d = value - (measure.value === 'breadth' ? 0.5 : 0)
  if (Math.abs(d) < 0.0005) return {}
  const weight = Math.min(1, Math.abs(d) / limit.value)
  const fill = (6 + weight * 46).toFixed(1)
  return {
    backgroundColor: 'color-mix(in srgb,var(--' + (d > 0 ? 'up' : 'down') + ') ' + fill + '%,var(--surface))',
  }
}
function choose(g: SectorChange, i: number) {
  name.value = g.sector
  which.value = i
}
function sort(i: number) {
  desc.value = order.value !== i || !desc.value
  order.value = which.value = i
  name.value = ''
  if (viewport.value) viewport.value.scrollTop = 0
}
function dateLabel(d: string) {
  return span.value === 63 ? d.slice(0, 7).replace('-', '.') : d.slice(5).replace('-', '/')
}
function clearFilters() {
  query.value = ''
  minimum.value = 1
  rated.value = false
}
function exportMap() {
  const a = data.value
  if (!a) return
  csv(
    active.value.name + '-行业轮动-' + span.value + '日-' + active.value.asOf,
    [
      '行业',
      '当前样本范围',
      '起点',
      '终点',
      '周期交易日',
      '有效样本数',
      '样本门槛',
      '涨跌幅中位',
      '指数涨跌幅',
      '相对指数',
      '上涨家数',
      '上涨占比',
    ],
    ranking.value.flatMap((group) =>
      group.periods.map((v, i) => [
        group.sector,
        rated.value ? '已评分' : '可用行情',
        a.dates[i],
        a.dates[i + 1],
        a.span,
        v.count,
        minimum.value,
        field(v) != null ? v.median : null,
        a.benchmark[i],
        field(v) != null ? v.relative : null,
        v.up,
        field(v) != null ? v.breadth : null,
      ]),
    ),
  )
}
function exportSector() {
  const a = data.value
  if (!a || !current.value) return
  csv(
    active.value.name + '-行业成分-' + a.dates[which.value + 1],
    [
      '行业',
      '代码',
      '名称',
      '起点',
      '终点',
      '个股涨跌幅',
      '指数涨跌幅',
      '相对指数',
      '当前短期分',
      '当前长期分',
    ],
    movers.value.map(({ s, r }) => [
      s.sector,
      s.symbol,
      s.name,
      a.dates[which.value],
      a.dates[which.value + 1],
      r,
      a.benchmark[which.value],
      r! - a.benchmark[which.value],
      s.short,
      s.long,
    ]),
  )
}
watch(
  [market, span, version, attempt, () => props.book?.id],
  async ([m, n], _, onCleanup) => {
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    loading.value = true
    data.value = undefined
    error.value = ''
    if (!props.book || props.book.market !== m) return
    try {
      const response = await api.rotation(m, n, ac.signal)
      if (ac.signal.aborted) return
      if (response.id !== props.book.id || response.id !== active.value.id)
        throw Error('行情已经改变，请刷新市场资料')
      if (response.data) {
        which.value = order.value = response.data.benchmark.length - 1
        desc.value = true
        data.value = response.data
      }
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) {
        loading.value = false
        await nextTick()
        if (viewport.value) viewport.value.scrollLeft = viewport.value.scrollWidth
      }
    }
  },
  { immediate: true },
)
watch(market, () => {
  query.value = name.value = ''
})
</script>
<template>
  <section class="card rotation" aria-label="板块轮动图">
    <header class="between wrap">
      <div>
        <h2 class="title-icon">
          <ChartNoAxesColumn />
          行业轮动
          <small>{{ active.index.name }} · {{ active.asOf }} 收盘</small>
        </h2>
      </div>
      <div class="rows wrap">
        <div class="segment compact" role="group" aria-label="轮动周期">
          <button
            v-for="n in [1, 5, 20, 63]"
            :key="n"
            @click="span = n"
            :aria-pressed="span === n"
            :class="{ on: span === n }"
          >
            {{ n }} 日
          </button>
        </div>
        <button class="btn sm" :disabled="!ranking.length" @click="exportMap">
          <Download />
          导出轮动
        </button>
      </div>
    </header>
    <div v-if="loading" class="empty">
      <LoaderCircle class="spin" />
      读取历史区间…
    </div>
    <div v-else-if="error" class="empty">
      {{ error }}
      <button class="link" @click="attempt++">重试</button>
    </div>
    <div v-else-if="!data" class="empty">
      <ChartNoAxesColumn />
      当前版本的行情还没有轮动数据，请先在数据中心用本机资料重算。
    </div>
    <template v-else>
      <div class="controls between wrap">
        <div class="rows wrap">
          <div class="segment compact" role="group" aria-label="轮动指标">
            <button
              v-for="(v, k) in measures"
              :key="k"
              @click="measure = k"
              :class="{ on: measure === k }"
              :aria-pressed="measure === k"
            >
              {{ v }}
            </button>
          </div>
          <select v-model="rated" aria-label="轮动样本">
            <option :value="false">所有可用行情</option>
            <option :value="true">当前已评分</option>
          </select>
          <select v-model.number="minimum" aria-label="单元格样本下限">
            <option v-for="n in [1, 3, 5, 10, 20]" :key="n" :value="n">至少 {{ n }} 只</option>
          </select>
        </div>
        <label class="search-box">
          <Search />
          <input v-model="query" type="search" placeholder="查找行业" aria-label="查找轮动行业" />
        </label>
      </div>
      <div class="summary rows wrap">
        <b>{{ title }}</b>
        <span>
          指数
          <b :class="tone(data.benchmark[which])">{{ pct(data.benchmark[which]) }}</b>
        </span>
        <span>
          达标行业
          <b>{{ stats.sectors }}</b>
        </span>
        <span>
          上涨
          <b class="up">{{ stats.up }}</b>
        </span>
        <span>
          强于指数
          <b>{{ stats.ahead }}</b>
        </span>
        <span>
          有效样本
          <b>{{ num(stats.number, 0) }}</b>
        </span>
      </div>
      <div v-if="!ranking.length" class="empty">
        没有匹配的行业
        <button class="link" @click="clearFilters">重置筛选</button>
      </div>
      <div v-else class="rotation-grid">
        <div class="table-scroll matrix" ref="viewport">
          <table aria-label="行业分期涨跌">
            <thead>
              <tr>
                <th>
                  行业
                  <small>{{ measure === 'relative' ? '百分点' : '%' }}</small>
                </th>
                <th
                  v-for="(d, i) in data.dates.slice(1)"
                  :key="d"
                  :class="{ focus: order === i }"
                  :aria-sort="i !== order ? 'none' : desc ? 'descending' : 'ascending'"
                >
                  <button
                    @click="sort(i)"
                    :aria-label="'按 ' + d + ' 期末排序'"
                    :title="data.dates[i] + ' 至 ' + d + ' · 点击排序'"
                  >
                    {{ dateLabel(d) }}
                    <component v-if="order === i" :is="desc ? ArrowDown : ArrowUp" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="group in ranking"
                :key="group.sector"
                :class="{ focus: current?.sector === group.sector }"
              >
                <td>
                  <button :title="group.sector" @click="choose(group, order)">{{ group.sector }}</button>
                </td>
                <td v-for="(cell, i) in group.periods" :key="i" :style="paint(field(cell))">
                  <button
                    :aria-label="group.sector + ' ' + data.dates[i + 1] + ' ' + label(field(cell), true)"
                    :aria-pressed="group.sector === current?.sector && i === which"
                    :title="
                      group.sector +
                      ' · ' +
                      data.dates[i] +
                      ' 至 ' +
                      data.dates[i + 1] +
                      ' · ' +
                      cell.count +
                      ' 只 · ' +
                      label(field(cell), true)
                    "
                    @click="choose(group, i)"
                  >
                    {{ label(field(cell)) }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <aside v-if="current && point" class="details">
          <div class="r-caption between wrap">
            <button class="sector-link" @click="emit('focus', current.sector)">
              {{ current.sector }}
              <ChevronRight />
            </button>
            <button
              class="icon sm"
              :disabled="!movers.length"
              title="导出所选行业的区间涨跌"
              aria-label="导出行业区间"
              @click="exportSector"
            >
              <Download />
            </button>
          </div>
          <small>{{ title }}</small>
          <div class="detail-numbers">
            <span>
              涨跌中位
              <b :class="tone(field(point) != null ? point.median : null)">
                {{ field(point) != null ? pct(point.median) : '—' }}
              </b>
            </span>
            <span>
              上涨家数
              <b>{{ point.up }} / {{ point.count }}</b>
            </span>
          </div>
          <div class="breadth"><i :style="{ width: (point.breadth || 0) * 100 + '%' }" /></div>
          <div class="between period-note">
            <span>有效 {{ point.count }} / {{ current.stocks.length }} 只</span>
            <span v-if="field(point) == null" class="warn">不足样本下限</span>
            <span v-else>上涨占比 {{ pct(point.breadth, 1, false, false) }}</span>
          </div>
          <div class="between leaders">
            <b>区间个股</b>
            <div class="segment compact" role="group" aria-label="个股排序">
              <button :class="{ on: best }" :aria-pressed="best" @click="best = true">领涨</button>
              <button :class="{ on: !best }" :aria-pressed="!best" @click="best = false">领跌</button>
            </div>
          </div>
          <div class="rotation-list" :key="current.sector + '-' + which + '-' + best">
            <div class="stock" v-for="{ s, r } in movers" :key="s.symbol">
              <WatchButton :m="market" :symbol="s.symbol" />
              <button @click="openStock(market, s.symbol)" :title="s.name + ' · 查看个股'">
                <span>{{ s.name }}</span>
                <small>{{ code(s.symbol) }}</small>
              </button>
              <b :class="tone(r)">{{ pct(r) }}</b>
              <button
                class="icon sm"
                @click="viewQuote(market, s.symbol)"
                :aria-label="'查看行情 ' + s.symbol"
                title="查看行情"
              >
                <ArrowUpRight />
              </button>
            </div>
            <p class="sub" v-if="!movers.length">本区间没有可核对的收盘价</p>
          </div>
        </aside>
      </div>
      <div class="legend rows wrap">
        <span>{{ measure === 'breadth' ? '少数上涨' : measure === 'relative' ? '跑输' : '下跌' }}</span>
        <i />
        <span>{{ measure === 'breadth' ? '多数上涨' : measure === 'relative' ? '跑赢' : '上涨' }}</span>
        <span>
          颜色越深，离{{ measure === 'breadth' ? ' 50% ' : '零' }}越远 · 点击日期排序，点击色块查看个股
        </span>
      </div>
      <p>
        每列为截至表头日期的
        {{ data.span }} 个交易日，区间不重叠。行业涨跌取个股复权收益中位数，相对表现为中位数与{{
          active.index.name
        }}涨跌幅之差。使用当前行业分类与可用股票，未分类个股不参与。需有首尾收盘且区间有效交易日达到
        {{ pct(data.minimum, 0, false, false) }}。样本随区间变化，历史结果可能受幸存者偏差影响。
      </p>
    </template>
  </section>
</template>
<style scoped>
.rotation {
  container: rotation / inline-size;
  min-width: 0;
  padding: 18px 0 16px;
  overflow: hidden;
}
.rotation header,
.summary,
.controls,
.legend,
.rotation > p {
  padding: 0 20px;
}
.rotation header,
.controls {
  gap: 12px;
}
.rotation h2 {
  flex-wrap: wrap;
}
.controls {
  margin: 16px 0 14px;
}
.controls :is(select, input) {
  min-width: 0;
  font-size: 12px;
}
.controls .search-box {
  width: 190px;
  position: relative;
  display: flex;
  align-items: center;
}
.controls .search-box svg {
  position: absolute;
  left: 10px;
  color: var(--sub);
  width: 15px;
  pointer-events: none;
}
.controls .search-box input {
  width: 100%;
  padding-left: 32px;
}
.summary {
  background: var(--flat);
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  gap: 6px 18px;
  padding-block: 10px;
  color: var(--sub);
  font-size: 12px;
}
.summary > b {
  color: var(--ink);
}
.rotation-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(264px, 23cqw, 330px);
  --room: clamp(365px, calc(100vh - 489px), 650px);
}
.matrix {
  height: var(--room);
  overscroll-behavior: contain;
}
.matrix table {
  table-layout: fixed;
  min-width: 882px;
  border-spacing: 2px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.matrix :is(th, td) {
  border: none;
  padding: 0;
  line-height: 1.2;
  text-align: center;
}
.matrix th {
  font-weight: 550;
  height: 35px;
  z-index: 3;
  color: var(--sub);
  font-size: 11.5px;
}
.matrix :is(th, td):first-child {
  position: sticky;
  left: 0;
  background: var(--surface);
  width: 120px;
  z-index: 2;
  text-align: left;
}
.matrix th:first-child {
  z-index: 4;
  background: var(--soft);
  padding-left: 14px;
}
.matrix th:first-child small {
  font-size: 11px;
  margin-left: 5px;
}
.matrix button {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  width: 100%;
  padding: 0;
  border-radius: 3px;
}
.matrix th svg {
  width: 12px;
  height: 12px;
}
.matrix td:first-child button {
  display: block;
  text-align: left;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  padding-inline: 12px 6px;
  font-weight: 550;
}
.matrix tr:hover td:first-child,
.matrix tr.focus td:first-child,
.matrix th.focus {
  color: var(--brand);
  background: var(--brand-bg);
}
.matrix td {
  border-radius: 3px;
  color: var(--ink);
}
.matrix td button:is(:hover, :focus-visible) {
  box-shadow: inset 0 0 0 1px var(--sub);
}
.matrix td button[aria-pressed='true'] {
  box-shadow: inset 0 0 0 2px var(--ink);
  font-weight: 720;
}
.details {
  min-width: 0;
  height: var(--room);
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--edge);
  padding: 11px 16px 0;
}
.details small,
.period-note,
.legend {
  color: var(--sub);
  font-size: 11.5px;
}
.r-caption {
  margin-bottom: 2px;
}
.sector-link {
  display: flex;
  align-items: center;
  gap: 4px;
  font-weight: 680;
  font-size: 15px;
  color: var(--ink);
  text-align: left;
}
.sector-link:hover,
.stock button:hover {
  color: var(--brand);
}
.sector-link svg {
  color: var(--muted);
  width: 15px;
}
.detail-numbers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  font-size: 12px;
  color: var(--sub);
  margin: 12px 0 8px;
}
.detail-numbers span:last-child {
  text-align: right;
}
.detail-numbers b {
  display: block;
  font-size: 19px;
  font-weight: 640;
}
.breadth {
  height: 5px;
  border-radius: 3px;
  background: var(--soft);
  margin-bottom: 6px;
}
.breadth i {
  display: block;
  height: 100%;
  background: var(--up);
  border-radius: 3px;
}
.leaders {
  margin: 12px 0 4px;
  font-size: 12px;
}
.leaders .segment button {
  font-size: 11.5px;
  padding: 3px 8px;
}
.rotation-list {
  overflow: auto;
  scrollbar-gutter: stable;
  flex: 1;
}
.stock {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto 23px;
  gap: 4px;
  align-items: center;
  padding: 6px 0;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}
.stock button:nth-child(2) {
  display: grid;
  text-align: left;
  min-width: 0;
  align-content: start;
}
.stock button span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}
.stock b {
  font-weight: 610;
}
.stock small {
  font-size: 10.5px;
}
.legend {
  padding-top: 12px;
  gap: 8px;
}
.legend i {
  display: block;
  width: 88px;
  height: 8px;
  border-radius: 4px;
  background: linear-gradient(90deg, var(--down), var(--soft), var(--up));
}
.legend span:last-child {
  margin-left: auto;
}
.rotation > p {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.75;
  color: var(--sub);
}
@container rotation (max-width:865px) {
  .rotation-grid {
    grid-template-columns: 1fr;
  }
  .matrix {
    max-height: 400px;
    border-bottom: 1px solid var(--edge);
    max-width: 100%;
    min-width: 0;
  }
  .details {
    height: 385px;
    border-left: 0;
  }
  .rotation-list {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(235px, 1fr));
    gap: 0 20px;
    align-content: start;
  }
  .legend span:last-child {
    margin-left: 0;
  }
}
@container rotation (max-width:640px) {
  .rotation header,
  .summary,
  .controls,
  .legend,
  .rotation > p {
    padding-inline: 14px;
  }
  .matrix :is(th, td):first-child {
    width: 96px;
  }
  .matrix th:first-child {
    padding-left: 5px;
  }
  .matrix table {
    min-width: 858px;
  }
  .matrix td:first-child button {
    padding-left: 6px;
  }
  .controls .search-box {
    width: 100%;
  }
  .summary {
    gap: 5px 11px;
  }
}
</style>
