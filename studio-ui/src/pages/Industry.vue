<script setup lang="ts">
import { computed, ref, watch, defineAsyncComponent } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChartNoAxesColumn,
  CircleHelp,
  Download,
  Filter,
  LoaderCircle,
  Search,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { csv, resource, sortValue } from '../data'
import {
  active,
  market,
  horizon,
  industryFocus,
  openSector,
  openStock,
  sectorView as section,
} from '../state'
import { dt, num, pct, price, safeLink, tone } from '../format'
import type { Driver, Indicator, Num, Stock } from '../types'
import IndustryNotes from '../components/IndustryNotes.vue'
import PeriodToggle from '../components/PeriodToggle.vue'
import WatchButton from '../components/WatchButton.vue'
import Sparkline from '../components/Sparkline.vue'

const { value: book, loading, error, retry } = resource(api.stocks)
const Rotation = defineAsyncComponent(() => import('../components/SectorRotation.vue'))
const selected = ref(''),
  query = ref(''),
  minSize = ref(3),
  group = ref(''),
  source = ref(''),
  search = ref('')
const sort = ref<'count' | 'r5' | 'r20' | 'r63' | 'up'>('r20')
const desc = ref(true)
const periods = ['r5', 'r20', 'r63'] as const
const headers = { count: '样本', r5: '5 日', r20: '20 日', r63: '63 日', up: '今日上涨' }
type Field = keyof typeof headers
const updateOrder = (k: Field) => {
  desc.value = sort.value === k ? !desc.value : true
  sort.value = k
}
const signal = ref<Driver>()
function median(rows: Stock[], k: 'r5' | 'r20' | 'r63') {
  const v = rows
    .map((x) => x[k])
    .filter((n): n is number => n != null)
    .sort((a, b) => a - b)
  const mid = Math.floor(v.length / 2)
  return !v.length ? null : v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2
}
const sectors = computed(() => {
  const groups = new Map<string, Stock[]>()
  for (const stock of book.value?.items || []) {
    if (stock.short == null || stock.sector === '未分类') continue
    if (!groups.has(stock.sector)) groups.set(stock.sector, [])
    groups.get(stock.sector)!.push(stock)
  }
  return Array.from(groups, ([name, items]) => {
    const available = items.filter((x) => x.change != null)
    return {
      name,
      items,
      count: items.length,
      r5: median(items, 'r5'),
      r20: median(items, 'r20'),
      r63: median(items, 'r63'),
      up: available.length ? available.filter((x) => (x.change ?? 0) > 0).length / available.length : null,
      flagged: items.filter((x) => x.alert).length,
      checked: items.filter((x) => x.checked).length,
    }
  })
})
const ordered = computed(() =>
  sectors.value
    .filter((s) => s.count >= minSize.value && s.name.includes(query.value.trim()))
    .sort(
      (a, b) =>
        sortValue(a[sort.value], b[sort.value], desc.value) ||
        b.count - a.count ||
        a.name.localeCompare(b.name),
    ),
)
const current = computed(() => ordered.value.find((s) => s.name === selected.value) || ordered.value[0])
const featured = computed(() => {
  const field = horizon.value === '5' ? 'short' : 'long'
  return [...(current.value?.items || [])]
    .sort((a, b) => sortValue(a[field], b[field]) || a.symbol.localeCompare(b.symbol))
    .slice(0, 6)
})
const companies = computed(() => sectors.value.reduce((n, s) => n + s.count, 0))
const drivers = computed(() => active.value.context.drivers || [])
const industries = computed(() => active.value.industry || {})
const indicators = computed(() => {
  const values = new Map<string, Indicator>(drivers.value.map((v) => [v.key, v]))
  for (const v of active.value.context.macro) {
    values.set(v.key, {
      ...v,
      period: v.monthly ? v.day.slice(0, 7) : v.day,
      frequency: v.monthly ? '月' : '日',
      delta: v.change,
      change: null,
    })
  }
  return values
})
const link = computed(() => industries.value[current.value?.name] || { question: '', keys: [] })
const linked = computed(() =>
  link.value.keys
    .map((k) => indicators.value.get(k))
    .filter((v): v is Indicator => !!v && !v.stale)
    .slice(0, 6),
)
const groups = computed(() => [...new Set(drivers.value.map((v) => v.group))])
const sources = computed(() => [...new Set(drivers.value.map((v) => v.source))])
const visible = computed(() =>
  drivers.value.filter(
    (v) =>
      (!source.value || v.source === source.value) &&
      (!group.value || v.group === group.value) &&
      [v.name, v.caption, v.group].some((s) => s?.toLowerCase().includes(search.value.toLowerCase().trim())),
  ),
)
const matches = computed(() =>
  sectors.value
    .filter((s) => industries.value[s.name]?.keys.includes(signal.value?.key || ''))
    .sort((a, b) => b.count - a.count),
)
function focus(s: string) {
  selected.value = s
  query.value = ''
  minSize.value = 1
  section.value = 'sectors'
}
function openItem(v: Driver) {
  signal.value = signal.value?.key === v.key ? undefined : v
}
function delta(v: Driver) {
  return v.change != null ? pct(v.change, 1) : num(v.delta, 3, true)
}
function heat(n: Num, k: string) {
  if (n == null || !n) return {}
  const strength = Math.min(21, 4 + Math.abs(n) * (k === 'r5' ? 250 : k === 'r20' ? 134 : 76))
  return { background: 'color-mix(in srgb,currentColor ' + strength + '%,transparent)' }
}
function download() {
  if (section.value === 'sectors') {
    csv(
      active.value.name + '-同行比较-' + active.value.asOf,
      ['行业', '评分样本', '5日中位数', '20日中位数', '63日中位数', '当日上涨比例', '公告已查', '有风险线索'],
      ordered.value.map((s) => [s.name, s.count, s.r5, s.r20, s.r63, s.up, s.checked, s.flagged]),
    )
  } else {
    csv(
      active.value.name + '-产业读数-' + active.value.asOf,
      [
        '指标',
        '类别',
        '来源',
        '统计期',
        '频率',
        '最新值',
        '单位',
        '上期差额',
        '上期变化率',
        '已过期',
        '采集时间',
        '原文',
      ],
      visible.value.map((v) => [
        v.name,
        v.group,
        v.source,
        v.period,
        v.frequency,
        v.value,
        v.unit,
        v.delta,
        v.change,
        v.stale ? '是' : '否',
        v.observed,
        v.url,
      ]),
    )
  }
}
function reset() {
  search.value = source.value = group.value = ''
  signal.value = undefined
}
watch(market, () => {
  selected.value = query.value = ''
  reset()
})
watch([visible, () => active.value.id], () => {
  if (signal.value) signal.value = visible.value.find((v) => v.key === signal.value?.key)
})
watch(
  industryFocus,
  (name) => {
    if (name) {
      focus(name)
      industryFocus.value = ''
    }
  },
  { immediate: true },
)
function showAllSectors() {
  minSize.value = 1
  query.value = ''
}
</script>
<template>
  <div class="between wrap">
    <div class="segment">
      <button :class="{ on: section === 'sectors' }" @click="section = 'sectors'">同行比较</button>
      <button
        :class="{ on: section === 'rotation' }"
        :aria-pressed="section === 'rotation'"
        @click="section = 'rotation'"
      >
        板块轮动
      </button>
      <button :class="{ on: section === 'materials' }" @click="section = 'materials'">
        产业指标
        <span>{{ drivers.length }}</span>
      </button>
    </div>
    <button
      v-if="section !== 'rotation'"
      class="btn"
      @click="download"
      :disabled="section === 'sectors' ? !ordered.length : !visible.length"
    >
      <Download />
      导出当前表
    </button>
  </div>
  <div v-if="section !== 'materials' && loading" class="empty card">
    <LoaderCircle class="spin" />
    正在汇总同行数据
  </div>
  <div v-else-if="section !== 'materials' && error" class="empty card">
    {{ error }}
    <button class="btn" @click="retry">重试</button>
  </div>
  <Rotation v-else-if="section === 'rotation'" :book="book" @focus="focus" />
  <template v-else-if="section === 'sectors'">
    <div class="sector-wrap">
      <section class="card sectors">
        <div class="between wrap card-heading">
          <h2 class="title-icon">
            <ChartNoAxesColumn />
            行业表现
          </h2>
          <small>{{ sectors.length }} 个行业 · {{ num(companies, 0) }} 只已评分</small>
        </div>
        <div class="rows wrap sector-filters">
          <label class="search-box">
            <Search />
            <input type="search" placeholder="搜索行业" v-model="query" aria-label="搜索行业" />
          </label>
          <select v-model.number="minSize" aria-label="行业样本量">
            <option :value="1">全部样本</option>
            <option v-for="v in [3, 5, 10, 20]" :key="v" :value="v">至少 {{ v }} 只</option>
          </select>
        </div>
        <div class="sectors-grid">
          <div class="sector-row heading">
            <span>行业</span>
            <button
              v-for="(label, k) in headers"
              :key="k"
              :class="{ current: sort === k }"
              @click="updateOrder(k)"
            >
              {{ label }}
              <component v-if="sort === k" :is="desc ? ArrowDown : ArrowUp" />
            </button>
          </div>
          <button
            v-for="s in ordered"
            :key="s.name"
            class="sector-row sector-line"
            :aria-pressed="current?.name === s.name"
            @click="selected = s.name"
          >
            <span class="ellipsis" :title="s.name">{{ s.name }}</span>
            <small>{{ s.count }}</small>
            <span v-for="k in periods" :key="k" :class="tone(s[k])" :style="heat(s[k], k)">
              {{ pct(s[k], 1) }}
            </span>
            <span>{{ pct(s.up, 0, false, false) }}</span>
          </button>
          <div v-if="!ordered.length" class="empty">
            <Filter />
            当前筛选下没有行业
            <button class="btn" @click="showAllSectors">显示所有行业</button>
          </div>
        </div>
        <div class="grid-foot">
          按行业内已评分股票的复权区间涨跌中位数比较，今日上涨为当日涨幅大于零的占比。样本取自当前股票池，缺失项不参与计算。
        </div>
      </section>
      <div class="stack side" v-if="current">
        <section class="card">
          <div class="card-heading wrap between">
            <h2>
              {{ current.name }}
              <small>· {{ current.count }} 只</small>
            </h2>
            <PeriodToggle />
          </div>
          <div class="facts">
            <div v-for="k in periods" :key="k">
              <small>{{ headers[k] }}中位数</small>
              <b :class="tone(current[k])">{{ pct(current[k]) }}</b>
            </div>
            <div>
              <small title="专项核对过公告的公司数，以及全部来源中出现风险线索的公司数，两者范围不同">
                公告核对 · 风险提示
              </small>
              <b>{{ current.checked }} / {{ current.flagged }}</b>
            </div>
          </div>
          <div class="table-scroll">
            <table class="peer-table">
              <thead>
                <tr>
                  <th>公司 / 代码</th>
                  <th>收盘价</th>
                  <th>5 日</th>
                  <th>63 日</th>
                  <th>短期分</th>
                  <th>长期分</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in featured" :key="r.symbol" @click="openStock(market, r.symbol)">
                  <td>
                    <button class="peer-name">
                      <span class="ellipsis" :title="r.name">{{ r.name }}</span>
                      <TriangleAlert v-if="r.alert" class="warn" />
                      <small>{{ r.symbol }}</small>
                    </button>
                  </td>
                  <td>{{ price(r.price, market) }}</td>
                  <td :class="tone(r.r5)">{{ pct(r.r5, 1) }}</td>
                  <td :class="tone(r.r63)">{{ pct(r.r63, 1) }}</td>
                  <td :class="{ keycol: horizon === '5' }">{{ num(r.short, 1) }}</td>
                  <td :class="{ keycol: horizon === '63' }">{{ num(r.long, 1) }}</td>
                  <td><WatchButton :m="market" :symbol="r.symbol" /></td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="grid-foot between wrap">
            <span>按所选周期综合分展示至多 6 只，含观察股。</span>
            <button class="link" @click="openSector(current.name)">
              筛选同行
              <ArrowUpRight />
            </button>
          </div>
        </section>
        <section class="card card-pad">
          <IndustryNotes
            v-if="link.question"
            inline
            :question="link.question"
            :sector="current.name"
            :records="linked"
            :market="market"
          />
          <div v-else class="between wrap">
            暂无适配该行业的经营指标。
            <button class="link" @click="section = 'materials'">
              查看产业指标
              <ArrowUpRight />
            </button>
          </div>
        </section>
      </div>
    </div>
  </template>
  <template v-else>
    <section class="card card-pad">
      <div class="between wrap">
        <h2>大宗商品与供应链</h2>
        <small>共 {{ visible.length }} 项 · 点击一行查看历史和相关行业</small>
      </div>
      <div class="rows wrap material-filters">
        <label class="search-box">
          <Search />
          <input v-model="search" aria-label="搜索产业指标" type="search" placeholder="名称或品种" />
        </label>
        <select v-model="source" aria-label="指标来源">
          <option value="">全部来源</option>
          <option v-for="v in sources" :key="v">{{ v }}</option>
        </select>
        <select v-model="group" aria-label="指标分类">
          <option value="">所有类别</option>
          <option v-for="v in groups" :key="v">{{ v }}</option>
        </select>
        <button class="link" @click="reset">重置</button>
      </div>
      <div class="hint">
        <CircleHelp />
        <span>
          旬度和月度数据按各自的统计期排列，折线从左至右为最近可用记录，缺期不补。变化为相对上期的涨跌幅，供应链压力显示指数差值。价格单位和合约口径可能不同。
        </span>
      </div>
      <div class="table-scroll" v-if="visible.length">
        <table class="materials">
          <thead>
            <tr>
              <th>指标</th>
              <th>分类</th>
              <th>统计期</th>
              <th>数值</th>
              <th>单位</th>
              <th>较上期</th>
              <th>趋势</th>
              <th>数据来源</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="v in visible" :key="v.key">
              <tr class="indicator" :class="{ picked: v.key === signal?.key }" @click="openItem(v)">
                <td>
                  <button :aria-expanded="signal?.key === v.key">{{ v.name }}</button>
                  <small class="warn" v-if="v.stale">· 过期</small>
                </td>
                <td>{{ v.group }}</td>
                <td>{{ v.period }}</td>
                <td>
                  <b>{{ num(v.value, v.value < 10 ? 3 : 2) }}</b>
                </td>
                <td>{{ v.unit }}</td>
                <td :class="tone(v.change ?? v.delta)">{{ delta(v) }}</td>
                <td>
                  <Sparkline
                    v-if="v.history.length > 1"
                    :label="v.name + '最近 ' + v.history.length + ' 期趋势'"
                    :values="v.history.map((x) => x[1])"
                    :class="tone(v.change ?? v.delta)"
                  />
                </td>
                <td>
                  <a
                    :href="safeLink(v.url)"
                    class="link"
                    target="_blank"
                    rel="noopener noreferrer"
                    @click.stop
                  >
                    {{ v.source }}
                    <ArrowUpRight />
                  </a>
                </td>
              </tr>
              <tr class="history" v-if="signal?.key === v.key">
                <td colspan="8">
                  <p>
                    {{ v.caption }} · {{ v.unit }} ·
                    <span v-if="v.published">发布于 {{ dt(v.published, true) }} ·</span>
                    采集于 {{ dt(v.observed, true) }}（北京时间）
                  </p>
                  <div class="points">
                    <div v-for="[d, value] in v.history" :key="d">
                      <small>{{ v.frequency === '月' ? d.slice(0, 7) : d }}</small>
                      <b>{{ num(value, Math.abs(value) < 10 ? 3 : 2) }}</b>
                    </div>
                  </div>
                  <div class="rows wrap">
                    <span>相关行业</span>
                    <button v-for="s in matches" :key="s.name" class="pill positive" @click="focus(s.name)">
                      {{ s.name }} · {{ s.count }}
                      <ArrowUpRight />
                    </button>
                    <small v-if="!matches.length">当前样本没有直接匹配的行业。</small>
                  </div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <div class="empty" v-else>
        {{ drivers.length ? '没有匹配的指标' : '暂无产业读数，可在数据中心更新公开资料。' }}
      </div>
    </section>
  </template>
</template>
<style scoped>
.sector-wrap {
  display: grid;
  grid-template-columns: minmax(390px, 1fr) minmax(0, 1.14fr);
  gap: var(--space);
  align-items: start;
}
.sectors {
  overflow: hidden;
}
.sector-filters {
  padding: 0 20px 14px;
}
.search-box {
  position: relative;
  min-width: min(165px, 100%);
  flex: 1;
}
.search-box .lucide {
  position: absolute;
  width: 16px;
  top: 50%;
  left: 12px;
  transform: translateY(-50%);
  color: var(--muted);
}
.search-box input {
  padding-left: 35px;
  width: 100%;
}
.sectors-grid {
  max-height: clamp(430px, calc(100vh - 350px), 855px);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.sector-row {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) 0.58fr repeat(3, 1fr) 1.04fr;
  gap: 4px;
  align-items: center;
  width: 100%;
  padding: 4px 11px 4px 16px;
  font-size: 13px;
  text-align: right;
  border-left: 3px solid transparent;
  min-width: 437px;
}
.sector-row span:first-child {
  text-align: left;
}
.heading {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--flat);
  color: var(--sub);
  font-size: 12px;
  min-height: 37px;
  border-block: 1px solid var(--line);
}
.heading button {
  display: flex;
  align-items: center;
  justify-content: end;
  white-space: nowrap;
}
.heading button.current,
.heading button:hover {
  color: var(--brand);
}
.heading .lucide {
  width: 12px;
  height: 12px;
}
.sector-line {
  cursor: pointer;
  border-bottom: 1px solid var(--line);
  font-variant-numeric: tabular-nums;
}
.sector-line[aria-pressed='true'] {
  background: var(--brand-faint);
  border-left-color: var(--accent);
}
.sector-line[aria-pressed='true'] span:first-child {
  font-weight: 650;
  color: var(--brand);
}
.sector-line span {
  padding: 7px 4px;
  border-radius: 5px;
}
.sector-line:hover,
.indicator:hover,
.picked {
  background-color: var(--hover);
}
.grid-foot {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.75;
  padding: 12px 20px 16px;
  border-top: 1px solid var(--line);
}
.side {
  min-width: 0;
}
.side .card {
  overflow: hidden;
}
.facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  padding: 0 20px 18px;
}
.facts b {
  display: block;
  font-weight: 600;
  font-size: clamp(15px, 1.3vw, 21px);
}
.peer-table th,
.peer-table td {
  padding: 8px 7px;
  font-size: 12px;
}
.peer-table th:first-child,
.peer-table td:first-child {
  padding-left: 20px;
}
.peer-table td:last-child {
  padding-right: 13px;
}
.peer-name {
  font-weight: 550;
  font-size: 13px;
  text-align: left;
  vertical-align: middle;
}
.peer-name span {
  display: inline-block;
  max-width: clamp(92px, 9vw, 180px);
  vertical-align: middle;
}
.peer-name small {
  display: block;
  font-size: 11px;
  font-weight: 400;
}
.peer-name .lucide {
  width: 14px;
  height: 14px;
  vertical-align: middle;
  margin-left: 4px;
}
.peer-name:hover,
.keycol {
  color: var(--brand);
  font-weight: 650;
}
.peer-table tbody tr,
.materials .indicator {
  cursor: pointer;
}
.material-filters {
  margin: 18px 0;
}
.material-filters label {
  max-width: 330px;
}
.materials {
  margin-top: 16px;
}
.materials svg:not(.lucide) {
  width: 85px;
  height: 31px;
  vertical-align: middle;
}
.materials .history td {
  background: var(--flat);
  max-width: 1px;
  white-space: normal;
  text-align: left;
  padding: 18px;
}
.points {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(90px, 1fr));
  gap: 8px;
  margin: 13px 0 19px;
}
.points div {
  border: 1px solid var(--line);
  background: var(--surface);
  border-radius: 7px;
  padding: 7px 10px;
}
.points b {
  display: block;
}
.indicator td:first-child button {
  font-weight: 550;
  color: var(--ink);
}
.indicator td:first-child button:hover {
  color: var(--brand);
}
.indicator td {
  font-size: 13px;
  padding-block: 9px;
}
@media (max-width: 1360px) {
  .sector-row {
    font-size: 12px;
    min-width: 389px;
    padding-inline: 8px;
  }
  .heading {
    font-size: 11px;
  }
  .sector-row span {
    padding-inline: 2px;
  }
  .peer-table th,
  .peer-table td {
    padding-inline: 5px;
  }
}
@media (max-width: 1130px) {
  .sector-wrap {
    grid-template-columns: 1fr;
  }
  .sectors-grid {
    max-height: 355px;
  }
  .peer-name span {
    max-width: 250px;
  }
}
@media (max-width: 650px) {
  .facts {
    grid-template-columns: repeat(2, 1fr);
  }
  .sectors-grid {
    max-height: 304px;
  }
  .sector-filters {
    padding-inline: 13px;
  }
  .peer-name span {
    max-width: 125px;
  }
}
@media (max-width: 476px) {
  .sector-row {
    grid-template-columns: minmax(0, 1.55fr) 0.6fr 1fr 1fr 1fr;
    min-width: 0;
    gap: 3px;
    padding-inline: 4px;
  }
  .sector-row > *:last-child {
    display: none;
  }
  .sector-line span {
    font-size: clamp(10px, 3vw, 12px);
  }
  .sectors-grid {
    scrollbar-gutter: auto;
  }
}
</style>
