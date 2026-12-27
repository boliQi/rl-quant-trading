<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import {
  ArrowUpRight,
  ChartNoAxesCombined,
  Check,
  CircleHelp,
  Columns3,
  Download,
  LoaderCircle,
  PanelsTopLeft,
  Search,
  X,
} from '@lucide/vue'
import { active, market, version, openStock, notify, compareWall } from '../state'
import { choices, changePath, selectGroup } from '../compare'
import { api } from '../api'
import { csv, resource } from '../data'
import { amount, num, pct, price, shortDate, tone } from '../format'
import { axis, colors, themeChart } from '../charts'
import type { Detail, Horizon, Stock } from '../types'
import ChartFrame from '../components/ChartFrame.vue'
import CandleWall from '../components/CandleWall.vue'

const pick = ref<'mine' | 'watch' | Horizon>('mine')
const planHorizon = computed(() => (pick.value === '5' || pick.value === '63' ? pick.value : undefined))
const span = ref(63)
const query = ref('')
const cursor = ref(0)
const focused = ref(false)
const drawer = ref<HTMLInputElement>()
const group = ref(0)
const sections = ['双周期计划', '基本面', '波动与风险']
const details = shallowRef<Record<string, Detail>>({})
const failures = ref<string[]>([])
const loading = ref(false)
const { value: book, error, retry } = resource(api.stocks)
const attempts = ref(0)
const source = computed(() => new Map((book.value?.items || []).map((s) => [s.symbol, s])))
const codes = computed(() =>
  pick.value === 'mine'
    ? choices[market.value]
    : pick.value === 'watch'
      ? active.value.watch.slice(0, 4).map((x) => x.symbol)
      : active.value.plans[pick.value].items.slice(0, 4).map((x) => x.symbol),
)
const calc = computed(() => active.value.index.series.slice(-span.value - 1))
const base = computed(() =>
  calc.value.length === span.value + 1 ? calc.value[span.value][1] / calc.value[0][1] - 1 : null,
)
const stocks = computed(() =>
  codes.value.map((symbol, i) => {
    const detail = details.value[symbol]
    const stock = detail?.facts || source.value.get(symbol)
    const c = colors()
    return {
      symbol,
      stock,
      detail,
      name: stock?.name || symbol,
      color: [c.brand, c.blue, c.gold, c.violet][i],
      ...changePath(active.value.index.series, detail?.chart || [], span.value),
    }
  }),
)
type Column = (typeof stocks.value)[number]
const wallItems = computed(() =>
  stocks.value.map((s) => ({ name: s.name, color: s.color, symbol: s.symbol, bars: s.detail?.chart || [] })),
)
const plotted = computed(() => stocks.value.filter((x) => x.gain != null))
const omitted = computed(() => stocks.value.filter((x) => x.gain == null).map((x) => x.name))
watch(
  market,
  () => {
    query.value = ''
    focused.value = false
    pick.value = choices[market.value].length ? 'mine' : '63'
  },
  { immediate: true },
)
watch(
  [version, market, codes, attempts],
  async ([id, m, list], _, dispose) => {
    const controller = new AbortController()
    dispose(() => controller.abort())
    details.value = {}
    failures.value = []
    if (!id || !list.length) {
      loading.value = false
      return
    }
    loading.value = true
    const fetched = await Promise.allSettled(list.map((symbol) => api.stock(m, symbol, controller.signal)))
    if (controller.signal.aborted) return
    const data: Record<string, Detail> = {}
    const missing: string[] = []
    fetched.forEach((v, i) => {
      if (v.status === 'fulfilled' && v.value.id === id && v.value.market === m) data[list[i]] = v.value
      else missing.push(list[i])
    })
    details.value = data
    failures.value = missing
    loading.value = false
  },
  { immediate: true },
)
const normalize = (s: string) => s.replace(/[\s.\-_]/g, '').toLowerCase()
const options = computed(() => {
  const key = normalize(query.value)
  if (!key) return []
  const score = (x: Stock) =>
    normalize(x.symbol) === key || normalize(x.name) === key
      ? 0
      : normalize(x.symbol).startsWith(key) || normalize(x.name).startsWith(key)
        ? 1
        : 2
  return (book.value?.items || [])
    .filter((s) => normalize(s.symbol + ' ' + s.name + ' ' + s.search).includes(key))
    .sort((a, b) => score(a) - score(b) || (b.cap || 0) - (a.cap || 0))
    .slice(0, 7)
})
watch(options, () => (cursor.value = 0))
function step(i: number) {
  if (options.value.length) cursor.value = (cursor.value + i + options.value.length) % options.value.length
}
function choose(code?: string) {
  if (!code) return
  if (choices[market.value].includes(code)) {
    pick.value = 'mine'
  } else if (choices[market.value].length >= 4) {
    notify('已选满 4 只，请先移除一只', 'error')
    return
  } else {
    selectGroup(market.value, [...choices[market.value], code])
    pick.value = 'mine'
  }
  query.value = ''
  focused.value = false
  drawer.value?.blur()
}
function remove(code: string) {
  selectGroup(
    market.value,
    choices[market.value].filter((s) => s !== code),
  )
}
const chart = computed(() => {
  const x = calc.value,
    c = colors(),
    theme = themeChart()
  const line = { type: 'line', symbol: 'none', connectNulls: false, emphasis: { focus: 'series' } }
  return {
    ...theme,
    color: stocks.value.map((s) => s.color),
    tooltip: { ...theme.tooltip, valueFormatter: (v: number | null) => pct(v) },
    grid: { left: 14, right: 23, bottom: 12, top: 20, containLabel: true },
    xAxis: {
      ...axis(),
      type: 'category',
      data: x.map((p) => p[0]),
      boundaryGap: false,
      splitLine: { show: false },
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: string) => shortDate(v),
        showMinLabel: true,
        showMaxLabel: true,
        interval: Math.max(0, Math.ceil(x.length / 6) - 1),
      },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      axisLabel: { ...axis().axisLabel, formatter: (v: number) => pct(v, 1, false, false) },
    },
    series: [
      {
        ...line,
        name: active.value.index.name,
        data: x.map((p) => p[1] / x[0][1] - 1),
        itemStyle: { color: c.index },
        lineStyle: { color: c.index, type: 'dashed', width: 1.6 },
      },
      ...plotted.value.map((s) => ({
        ...line,
        name: s.name + ' ' + s.symbol,
        data: s.rates,
        itemStyle: { color: s.color },
        lineStyle: { color: s.color, width: 2 },
      })),
    ],
  }
})
const rate = (n: number | null | undefined) => pct(n, 1, true)
const band = (s: Column, h: Horizon) => {
  const p = s.detail?.plans[h]
  return p ? price(p.levels.low, market.value) + ' – ' + price(p.levels.high, market.value) : '—'
}
const status = (s: Column, h: Horizon) => {
  const p = s.detail?.plans[h]
  if (!p) return s.stock?.reason || '暂无评分'
  if (!p.member) return '未入组合'
  return p.sizing.shares ? num(p.sizing.shares, 0) + ' 股 · 模拟' : '仅观察'
}
const tables: [string, (s: Column) => string][][] = [
  [
    ['短期综合分', (s) => num(s.stock?.short, 1)],
    ['短期开盘区间', (s) => band(s, '5')],
    ['短期计划', (s) => status(s, '5')],
    ['长期综合分', (s) => num(s.stock?.long, 1)],
    ['长期开盘区间', (s) => band(s, '63')],
    ['长期计划', (s) => status(s, '63')],
    [
      '公告与核查',
      (s) =>
        s.stock?.alert === 'hold'
          ? '风险暂停'
          : s.stock?.alert
            ? '出现风险词'
            : s.detail?.evidence.filingsChecked
              ? '已查询'
              : '待核实',
    ],
    ['公司日程', (s) => s.stock?.appointment || '暂无已知日程'],
  ],
  [
    ['财报期末', (s) => s.stock?.period || '—'],
    ['财报口径', (s) => s.detail?.row.report.kind || '—'],
    ['净资产收益率', (s) => pct(s.stock?.roe, 1, true, false)],
    ['净利润同比', (s) => rate(s.stock?.profitYoY)],
    ['营业收入同比', (s) => rate(s.stock?.salesYoY)],
    ['毛利率', (s) => pct(s.detail?.row.report.grossMargin, 1, true, false)],
    ['资产负债率', (s) => pct(s.detail?.row.report.debt, 1, true, false)],
    ['市盈率', (s) => num(s.stock?.pe, 2)],
    ['市值', (s) => amount(s.stock?.cap)],
  ],
  [
    ['收盘日', (s) => s.stock?.date || '—'],
    ['5 日涨跌', (s) => pct(s.stock?.r5)],
    ['20 日涨跌', (s) => pct(s.stock?.r20)],
    ['63 日涨跌', (s) => pct(s.stock?.r63)],
    ['20 日年化波动', (s) => pct(s.stock?.vol, 1, false, false)],
    ['距 63 日高点', (s) => pct(s.stock?.dd)],
    ['当日成交额', (s) => amount(s.stock?.amount)],
    ['20 日成交中位', (s) => amount(s.detail?.stat?.amount20)],
    ['样本收盘数', (s) => (s.observations ? s.observations + ' / ' + (span.value + 1) : '—')],
  ],
]
function download() {
  const list = tables.flat()
  csv(
    '知衡-对比-' + market.value + '-' + active.value.asOf,
    [
      '市场',
      '币种',
      '日期',
      '股票',
      '名称',
      '行业',
      '窗口交易日',
      '窗口涨跌',
      '对指数差值',
      ...list.map((t) => t[0]),
    ],
    stocks.value.map((s) => [
      market.value,
      active.value.currency,
      active.value.asOf,
      s.symbol,
      s.name,
      s.stock?.sector,
      span.value,
      pct(s.gain),
      pct(s.excess),
      ...list.map((t) => t[1](s)),
    ]),
  )
}
</script>
<template>
  <section class="card compare-top" :class="{ minimal: compareWall }">
    <div class="between wrap">
      <div class="segment groups">
        <button @click="pick = 'mine'" :class="{ on: pick === 'mine' }">
          我的对比 {{ choices[market].length }}/4
        </button>
        <button @click="pick = '5'" :class="{ on: pick === '5' }">短期候选</button>
        <button @click="pick = '63'" :class="{ on: pick === '63' }">长期候选</button>
        <button
          v-if="active.watch.length || pick === 'watch'"
          @click="pick = 'watch'"
          :class="{ on: pick === 'watch' }"
        >
          自选
        </button>
      </div>
      <div class="rows search-row wrap">
        <div class="chooser">
          <label class="input-search">
            <Search />
            <input
              ref="drawer"
              v-model="query"
              type="search"
              aria-label="添加股票到我的对比"
              autocomplete="off"
              placeholder="添加股票到我的对比"
              @focus="focused = true"
              @input="focused = true"
              @blur="focused = false"
              @keydown.down.prevent="step(1)"
              @keydown.up.prevent="step(-1)"
              @keydown.enter.prevent="choose(options[cursor]?.symbol)"
              @keydown.esc="query = ''"
            />
          </label>
          <div v-if="focused && query" class="chooser-results" @mousedown.prevent>
            <button
              v-for="(v, i) in options"
              :key="v.symbol"
              class="between"
              :class="{ highlighted: cursor === i }"
              @mouseenter="cursor = i"
              @click="choose(v.symbol)"
            >
              <b class="ellipsis">{{ v.name }}</b>
              <small>{{ v.symbol }}</small>
              <Check v-if="choices[market].includes(v.symbol)" />
            </button>
            <small v-if="!options.length">{{ book ? '当前市场未找到匹配项' : '正在读取名录' }}</small>
          </div>
        </div>
        <button class="btn" @click="download" :disabled="!stocks.length || loading || !!failures.length">
          <Download />
          导出对比
        </button>
      </div>
    </div>
    <div v-if="error" class="warn">
      {{ error }}
      <button class="link" @click="retry">重试</button>
    </div>
    <div v-if="failures.length" class="warn small">
      {{ failures.join('、') }} 资料不可用或研究已更新，请确认代码。
      <button class="link" @click="attempts++">重新加载</button>
    </div>
    <p class="caption" v-if="pick === 'watch'">按本市场自选列表展示前 4 只，添加股票时将切回我的对比。</p>
    <p class="caption" v-else-if="pick !== 'mine'">
      显示本市场{{ pick === '5' ? '短期' : '长期' }}计划的前 4
      只候选，含零股观察项。点选名称查看研究，添加股票时将切回我的对比。
    </p>
    <p class="caption" v-else>同一市场最多选 4 只，名单保存在当前浏览器。也可在股票筛选页勾选。</p>
    <div v-if="compareWall && pick === 'mine' && stocks.length" class="rows wrap slim-choices">
      <button
        v-for="s in stocks"
        :key="s.symbol"
        :aria-label="'移出对比 ' + s.symbol"
        @click="remove(s.symbol)"
      >
        {{ s.name }}
        <X />
      </button>
    </div>
    <div class="tiles" v-if="stocks.length && !compareWall">
      <div class="tile" v-for="s in stocks" :key="s.symbol" :style="{ '--indicator': s.color }">
        <div class="between">
          <button
            class="ticker left"
            :disabled="!s.stock"
            @click="openStock(market, s.symbol, 'plan', planHorizon)"
          >
            <b class="ellipsis">{{ s.name }}</b>
            <ArrowUpRight />
          </button>
          <button
            class="icon sm"
            v-if="pick === 'mine'"
            :aria-label="'移出对比 ' + s.symbol"
            @click="remove(s.symbol)"
          >
            <X />
          </button>
        </div>
        <small class="ellipsis">{{ s.symbol }} · {{ s.stock?.sector || '—' }}</small>
        <div class="between tile-price">
          <strong>{{ price(s.stock?.price, market) }}</strong>
          <span :class="tone(s.stock?.change)">{{ pct(s.stock?.change, 2, true) }}</span>
        </div>
        <small v-if="s.stock?.date && s.stock.date !== active.asOf" class="warn">
          历史报价 {{ s.stock.date }}
        </small>
      </div>
      <button v-if="pick === 'mine' && stocks.length < 4" class="add" @click="drawer?.focus()">
        <Search />
        继续添加
      </button>
    </div>
  </section>
  <div v-if="!stocks.length" class="card empty">
    <Columns3 />
    <h3>
      {{ pick === 'mine' ? '选择想要研究的股票' : pick === 'watch' ? '该市场还没有自选股' : '本期没有候选' }}
    </h3>
    <p>输入代码、名称或拼音，或切换到短期和长期候选。</p>
  </div>
  <template v-else>
    <section class="card chart-panel" :class="{ minimal: compareWall }">
      <header class="between wrap">
        <div class="segment chart-kind" role="group" aria-label="对比图表">
          <button :class="{ on: !compareWall }" @click="compareWall = false" :aria-pressed="!compareWall">
            <ChartNoAxesCombined />
            同区间涨跌
          </button>
          <button
            :class="{ on: compareWall }"
            @click="compareWall = true"
            :aria-pressed="compareWall"
            title="同时查看四只股票的日线 (F8)"
          >
            <PanelsTopLeft />
            多股同屏
          </button>
        </div>
        <div class="segment windows">
          <button
            v-for="n in [5, 20, 63, 126, 252]"
            :key="n"
            @click="span = n"
            :class="{ on: span === n }"
            :aria-pressed="span === n"
          >
            {{ n }} 日
          </button>
        </div>
      </header>
      <div v-if="loading" class="empty">
        <LoaderCircle class="spin" />
        正在对齐交易日
      </div>
      <CandleWall
        v-else-if="compareWall"
        :market="market"
        :items="wallItems"
        :sessions="calc"
        :benchmark="active.index.name"
      />
      <template v-else>
        <div v-if="plotted.length" class="rows wrap plot-keys">
          <div v-for="s in plotted" :key="s.symbol" class="rows">
            <i :style="{ backgroundColor: s.color }" />
            {{ s.symbol }}
            <b :class="tone(s.gain)">{{ pct(s.gain) }}</b>
          </div>
          <div class="rows">
            <i class="benchmark" />
            {{ active.index.name }}
            <b>{{ pct(base) }}</b>
          </div>
        </div>
        <ChartFrame v-if="plotted.length" :options="chart" label="同一收盘日起算的累计涨跌与市场指数" />
        <div v-else class="empty">本期无可对齐曲线，请缩短窗口或补充日线。</div>
        <small v-if="omitted.length" class="warn">
          缺少窗口起点或终点数据，未绘制 {{ omitted.join('、') }}。
        </small>
        <div class="note">
          <CircleHelp />
          <small>
            {{ calc[0]?.[0] }} 至 {{ active.asOf }} ·
            个股按复权收盘，指数按价格指数。缺价处留空，不计成本、税费和汇率。
          </small>
        </div>
      </template>
    </section>
    <section class="card comparisons">
      <div class="between wrap card-heading">
        <nav class="tabs">
          <button v-for="(label, i) in sections" @click="group = i" :key="label" :class="{ on: i === group }">
            {{ label }}
          </button>
        </nav>
        <small>{{ active.currency }} · {{ active.asOf }}</small>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>指标</th>
              <th v-for="s in stocks" :key="s.symbol">
                <button
                  @click="openStock(market, s.symbol, 'plan', planHorizon)"
                  :disabled="!s.stock"
                  class="col-head"
                  :title="s.name"
                >
                  <i :style="{ backgroundColor: s.color }" />
                  <span class="ellipsis">{{ s.name }}</span>
                </button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{{ span }} 日涨跌</td>
              <td v-for="s in stocks" :key="s.symbol" :class="tone(s.gain)">{{ pct(s.gain) }}</td>
            </tr>
            <tr>
              <td>相对指数（百分点）</td>
              <td v-for="s in stocks" :key="s.symbol" :class="tone(s.excess)">
                {{ s.excess == null ? '—' : num(s.excess * 100, 2, true) }}
              </td>
            </tr>
            <tr v-for="[label, get] in tables[group]" :key="label">
              <td>{{ label }}</td>
              <td v-for="s in stocks" :key="s.symbol">{{ get(s) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="card-foot">
        <CircleHelp />
        按当前市场横向对比。财报口径和报告期可能不同，缺失值以 —
        表示。开盘区间和模拟股数仅在原计划有效期内可供参考。
      </footer>
    </section>
  </template>
</template>
<style scoped>
.compare-top,
.chart-panel {
  padding: 20px 22px;
}
.compare-top {
  position: relative;
  z-index: 2;
  overflow: visible;
}
.minimal {
  padding: 12px 16px;
}
.minimal .caption {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.55;
}
.chart-kind button,
.slim-choices button {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}
.chart-kind svg,
.slim-choices svg {
  width: 15px;
  height: 15px;
}
.slim-choices {
  gap: 6px;
  margin-top: 7px;
}
.slim-choices button {
  background: var(--soft);
  border-radius: 6px;
  font-size: 12px;
  padding: 4px 8px;
}
.slim-choices button:hover {
  color: var(--red);
}
.chart-panel header {
  gap: 8px;
}
.chooser {
  position: relative;
}
.input-search {
  width: 248px;
  display: block;
  position: relative;
}
.input-search .lucide {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  left: 12px;
  width: 16px;
  height: 16px;
  color: var(--muted);
  pointer-events: none;
}
.input-search input {
  padding-left: 36px;
  width: 100%;
  height: 39px;
}
.chooser-results {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  right: 0;
  z-index: 5;
  background: var(--surface);
  border: 1px solid var(--edge);
  border-radius: 12px;
  padding: 6px;
  box-shadow: 0 14px 32px #10243522;
}
.chooser-results button {
  width: 100%;
  padding: 10px 11px;
  text-align: left;
  gap: 8px;
  border-radius: 7px;
  font-size: 13px;
}
.chooser-results button small {
  margin-left: auto;
}
.chooser-results .highlighted {
  background: var(--brand-bg);
  color: var(--brand);
}
.chooser-results > small {
  display: block;
  padding: 13px;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.tile,
.add {
  padding: 12px 16px;
  background: var(--flat);
  border-radius: 10px;
  border: 1px solid var(--edge);
  min-width: 0;
  position: relative;
  overflow: hidden;
}
.tile:before {
  content: '';
  position: absolute;
  inset: 14px auto auto 0;
  width: 3px;
  height: 23px;
  background: var(--indicator);
  border-radius: 0 4px 4px 0;
}
.add {
  display: flex;
  gap: 7px;
  align-items: center;
  justify-content: center;
  border-style: dashed;
  color: var(--sub);
  font-size: 13px;
  background: transparent;
  min-height: 86px;
}
.add:hover,
.ticker:hover,
.col-head:hover {
  color: var(--brand);
}
.ticker {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 5px;
  min-height: 26px;
  font-size: 15px;
}
.ticker svg {
  color: var(--muted);
  width: 14px;
  height: 14px;
}
.tile-price {
  margin-top: 8px;
  gap: 6px;
  flex-wrap: wrap;
}
.tile-price strong {
  font-size: 21px;
  font-weight: 630;
  letter-spacing: -0.5px;
}
.tile-price span {
  font-size: 13px;
}
.caption {
  margin: 11px 0 16px;
  color: var(--sub);
  font-size: 12px;
  line-height: 1.75;
}
.plot-keys {
  margin: 16px 0 0;
  gap: 10px 23px;
  font-size: 12px;
  font-weight: 540;
}
.plot-keys .rows {
  gap: 7px;
}
i {
  width: 8px;
  height: 8px;
  background: var(--brand);
  display: inline-block;
  border-radius: 3px;
  flex: none;
}
i.benchmark {
  width: 14px;
  height: 0;
  border-top: 2px dashed var(--sub);
  background: none;
}
.chart-panel .chart-frame {
  height: 258px;
}
.chart-panel .empty {
  min-height: 230px;
}
.note {
  display: flex;
  gap: 7px;
  align-items: center;
  line-height: 1.7;
  color: var(--sub);
  margin-top: 5px;
}
.note svg {
  height: 15px;
  width: 15px;
}
.comparisons {
  overflow: hidden;
}
.comparisons td,
.comparisons th {
  white-space: nowrap;
  min-width: 160px;
  padding: 13px 20px;
}
td:first-child,
th:first-child {
  position: sticky;
  left: 0;
  background: var(--surface);
  color: var(--sub);
  z-index: 1;
}
th:first-child {
  background: var(--flat);
}
.col-head {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--ink);
  font-weight: 565;
}
.col-head .ellipsis {
  max-width: 165px;
}
@media (max-width: 1080px) {
  .tile,
  .add {
    padding: 10px 11px;
  }
  .tiles {
    gap: 8px;
  }
  .tile-price strong {
    font-size: 18px;
  }
  .ticker {
    font-size: 14px;
  }
}
@media (max-width: 860px) {
  .tiles {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .search-row,
  .chooser {
    flex: 1;
  }
  .input-search {
    width: 100%;
    min-width: 194px;
  }
}
@media (max-width: 600px) {
  .chart-kind {
    width: 100%;
  }
  .chart-kind button {
    flex: 1;
    justify-content: center;
    padding-inline: 3px;
  }
  .minimal {
    padding: 10px;
  }
  .groups {
    flex-wrap: wrap;
  }
  .groups button {
    min-width: max-content;
  }
  .compare-top,
  .chart-panel {
    padding: 14px;
  }
  .groups,
  .windows {
    width: 100%;
  }
  .groups button,
  .windows button {
    flex: 1;
    padding-inline: 5px;
    font-size: 12px;
  }
  .search-row {
    width: 100%;
    gap: 8px;
  }
  .search-row > .btn {
    padding-inline: 8px;
  }
  .search-row > .btn svg,
  .ticker svg {
    display: none;
  }
  .tile-price strong {
    font-size: 16px;
  }
  .tile-price span {
    font-size: 12px;
  }
  .chart-panel .chart-frame {
    height: 216px;
  }
  .comparisons .card-heading small {
    display: none;
  }
  .comparisons td,
  .comparisons th {
    padding: 12px;
    min-width: 133px;
    font-size: 12px;
  }
  .comparisons td:first-child,
  .comparisons th:first-child {
    min-width: 107px;
    width: 107px;
    max-width: 107px;
    white-space: normal;
  }
}
</style>
