<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Plus,
  Star,
  StickyNote,
  Search,
  ArrowRight,
  ShieldAlert,
  RefreshCw,
  ChevronRight,
  ClipboardPlus,
  FolderInput,
  SlidersHorizontal,
  Download,
  PanelsTopLeft,
  TableProperties,
  ChartColumn,
  LayoutGrid,
} from '@lucide/vue'
import {
  home,
  go,
  openStock,
  showSearch,
  watches,
  job,
  refresh,
  inGroup,
  watchGroups,
  compareWall,
  change,
} from '../state'
import { markets, labels, labelKey, num, pct, price, tone, dt } from '../format'
import { csv, sortValue, paginate } from '../data'
import { selectGroup } from '../compare'
import { quoteKeys, quoteLabels, type QuoteSort, type QuoteKey } from '../watchQuotes'
import WatchQuotes from '../components/WatchQuotes.vue'
import Pager from '../components/Pager.vue'
import WatchImport from '../components/WatchImport.vue'
import type { Market, Stock } from '../types'
import WatchButton from '../components/WatchButton.vue'
import CloseBell from '../components/CloseBell.vue'
import CloseInbox from '../components/CloseInbox.vue'
const filter = ref<Market | 'all'>('all')
const order = ref<QuoteSort>('recent')
const desc = ref(true)
const stored = localStorage.getItem('watch-layout')
const layout = ref<'card' | 'table' | 'finance'>(stored === 'table' || stored === 'finance' ? stored : 'card')
watch(layout, (v) => localStorage.setItem('watch-layout', v))
function sortBy(k: QuoteKey) {
  desc.value = order.value === k ? !desc.value : true
  order.value = k
}
const search = ref('')
const importer = ref<InstanceType<typeof WatchImport>>()
const folder = ref('')
const current = computed(() => watchGroups.value.find((x) => x.id === folder.value))
const groupLabel = computed(() => new Map(watchGroups.value.map((g) => [g.id, g.name])))
const chosen = ref<string[]>([])
const code = (r: Stock) => labelKey(r.market, r.symbol)
const counts = computed(() => {
  const seen = new Map<string, number>()
  for (const s of watches.value.values()) {
    if (filter.value !== 'all' && s.market !== filter.value) continue
    for (const key of ['', ...(s.groups?.length ? s.groups : ['loose'])])
      seen.set(key, (seen.get(key) || 0) + 1)
  }
  return seen
})
watch(watchGroups, () => {
  if (folder.value && folder.value !== 'loose' && !current.value) folder.value = ''
})
watch([folder, filter, search], () => {
  chosen.value = []
})
const watchNote = (r: Stock) => watches.value.get(labelKey(r.market, r.symbol))
const rows = computed(() => {
  const field = order.value
  const query = search.value.trim().toLowerCase()
  return markets
    .flatMap((m) => home.value?.markets[m].watch || [])
    .filter(
      (r) =>
        (filter.value === 'all' || r.market === filter.value) &&
        inGroup(r.market, r.symbol, folder.value) &&
        (!query ||
          [r.name, r.symbol, r.sector, watchNote(r)?.note, r.search].some((v) =>
            v?.toLowerCase().includes(query),
          )),
    )
    .sort((a, b) =>
      field === 'recent'
        ? (watchNote(b)?.updated || '').localeCompare(watchNote(a)?.updated || '')
        : sortValue(a[field], b[field], desc.value),
    )
})
const { page, size, count, subset } = paginate(() => rows.value)
const pending = computed(() => rows.value.filter((r) => !r.checked || r.alert).length)
const selected = computed(() =>
  rows.value
    .filter((r) => chosen.value.includes(code(r)))
    .map(({ market, symbol, name }) => ({
      market,
      symbol,
      name,
      snapshot: home.value?.markets[market].id || 0,
    })),
)
const all = computed(() => rows.value.length > 0 && selected.value.length === rows.value.length)
const comparison = computed(() => {
  const [first, ...rest] = selected.value
  if (!first || rest.length < 1 || rest.length > 3 || !rest.every((v) => v.market === first.market))
    return null
  return first.market
})
function wall() {
  const m = comparison.value
  if (!m) return
  selectGroup(
    m,
    selected.value.map((v) => v.symbol),
  )
  compareWall.value = true
  go('compare', m)
}
const diff = computed(() => {
  const priced = rows.value.filter(
    (r) => r.date === home.value?.markets[r.market].asOf && r.amount && r.change != null,
  )
  return {
    up: priced.filter((r) => r.change! > 0).length,
    down: priced.filter((r) => r.change! < 0).length,
    flat: priced.filter((r) => r.change === 0).length,
  }
})
function done(id: string) {
  folder.value = id
  chosen.value = []
  search.value = ''
  filter.value = 'all'
}
async function remove() {
  const group = current.value
  if (
    !group ||
    !selected.value.length ||
    !confirm('从「' + group.name + '」移出 ' + selected.value.length + ' 只股票？仍保留在自选。')
  )
    return
  if (
    await change(
      'watch_group',
      { op: 'detach', id: group.id, version: group.version, items: selected.value },
      '股票已从当前分组移出',
    )
  )
    chosen.value = []
}
function exportGroup() {
  csv(
    '知衡-自选-' + new Date().toISOString().slice(0, 10),
    [
      '代码',
      '名称',
      '市场',
      '分组',
      '收盘日期',
      '当地收盘价',
      '日涨跌(%)',
      '短期分',
      '长期分',
      '5 日涨跌(%)',
      '20 日涨跌(%)',
      '63 日涨跌(%)',
      '成交额（本币）',
      '总市值（本币）',
      '市盈率',
      '近一年回撤(%)',
      '行业',
      '财报期',
      'ROE(%)',
      '营收同比(%)',
      '净利同比(%)',
    ],
    rows.value.map((r) => [
      r.symbol,
      r.name,
      labels[r.market],
      watchNote(r)
        ?.groups?.map((id) => groupLabel.value.get(id))
        .join('、') || '',
      r.date,
      r.price,
      r.change,
      r.short,
      r.long,
      ...[r.r5, r.r20, r.r63].map((v) => (v == null ? null : v * 100)),
      r.amount,
      r.cap,
      r.pe,
      r.dd1y == null ? null : r.dd1y * 100,
      r.sector,
      r.period,
      r.roe,
      r.salesYoY,
      r.profitYoY,
    ]),
  )
}
function inspect(r: Stock) {
  refresh(r.market, 'inspect', r.symbol)
}
</script>
<template>
  <div class="between wrap">
    <div class="segment">
      <button :class="{ on: filter === 'all' }" @click="filter = 'all'">
        全部 {{ home?.watching.length }}
      </button>
      <button v-for="m in markets" :key="m" :class="{ on: filter === m }" @click="filter = m">
        {{ labels[m] }} {{ home?.markets[m].watch?.length || 0 }}
      </button>
    </div>
    <div class="rows wrap">
      <button class="btn" @click="importer?.open(null, folder)">
        <ClipboardPlus />
        批量添加
      </button>
      <button class="btn primary" @click="showSearch = true">
        <Plus />
        添加自选
      </button>
    </div>
    <WatchImport ref="importer" @finished="done" />
  </div>
  <CloseInbox :filter="filter" />
  <div v-if="!home?.watching.length" class="card empty empty-watch">
    <div class="marker"><Star /></div>
    <h2>把关心的股票放在一起</h2>
    <p>
      在个股详情或筛选列表点击星标，就能跟踪三地股票的涨跌、双周期评分和公告变化。每只股票都能记下自己的研究假设。
    </p>
    <div class="rows wrap">
      <button class="btn primary" @click="showSearch = true">
        <Search />
        搜索股票
      </button>
      <button class="btn" @click="go('screener')">
        浏览股票池
        <ArrowRight />
      </button>
    </div>
  </div>
  <template v-else>
    <div class="card card-pad">
      <div class="between wrap">
        <h2 class="title-icon">
          <Star />
          自选跟踪
        </h2>
        <div class="segment compact presentation" role="group" aria-label="自选显示方式">
          <button
            :class="{ on: layout === 'card' }"
            :aria-pressed="layout === 'card'"
            @click="layout = 'card'"
          >
            <PanelsTopLeft />
            跟踪卡片
          </button>
          <button
            :class="{ on: layout === 'table' }"
            :aria-pressed="layout === 'table'"
            @click="layout = 'table'"
          >
            <TableProperties />
            行情表
          </button>
          <button
            :class="{ on: layout === 'finance' }"
            :aria-pressed="layout === 'finance'"
            @click="layout = 'finance'"
          >
            <ChartColumn />
            估值财务
          </button>
        </div>
        <div class="rows tools">
          <input type="search" v-model="search" aria-label="搜索自选" placeholder="搜索自选或笔记" />
          <select v-model="order" aria-label="自选排序" @change="desc = true">
            <option value="recent">最近更新</option>
            <option v-for="k in quoteKeys" :key="k" :value="k">
              {{ quoteLabels[k] }}{{ order === k && !desc ? ' ↑' : '' }}
            </option>
          </select>
        </div>
      </div>
      <div class="folders rows wrap">
        <select v-model="folder" aria-label="自选分组">
          <option value="">全部分组 · {{ counts.get('') || 0 }}</option>
          <option v-for="g in watchGroups" :key="g.id" :value="g.id">
            {{ g.name }} · {{ counts.get(g.id) || 0 }}
          </option>
          <option value="loose">未分组 · {{ counts.get('loose') || 0 }}</option>
        </select>
        <button v-if="current" class="btn sm" @click="importer?.open(null, current.id, true)">
          <SlidersHorizontal />
          管理分组
        </button>
        <div class="rows small">
          <span>当前 {{ rows.length }} 只</span>
          <span class="up">涨 {{ diff.up }}</span>
          <span>平 {{ diff.flat }}</span>
          <span class="down">跌 {{ diff.down }}</span>
        </div>
        <button
          class="btn sm push"
          :disabled="!rows.length"
          @click="exportGroup"
          title="导出当前自选，省略笔记"
        >
          <Download />
          导出 CSV
        </button>
      </div>
      <div class="rows wrap multi" v-if="rows.length">
        <label class="rows">
          <input
            type="checkbox"
            aria-label="勾选当前自选"
            :indeterminate="selected.length > 0 && !all"
            :checked="all"
            @change="chosen = all || selected.length ? [] : rows.slice(0, 200).map(code)"
          />
          {{
            selected.length ? '已选 ' + selected.length + ' 只' : rows.length > 200 ? '选前 200 只' : '全选'
          }}
        </label>
        <button class="btn sm" :disabled="!selected.length" @click="importer?.open(selected)">
          <FolderInput />
          加入分组
        </button>
        <button v-if="current" class="btn sm" :disabled="!selected.length" @click="remove">移出本组</button>
        <small v-else-if="!selected.length">勾选股票后可新建分组，一只股票可加入多个组。</small>
        <template v-if="selected.length">
          <button
            class="btn sm push"
            :disabled="!comparison"
            @click="wall"
            title="用所选股票替换本市场的对比名单"
          >
            <LayoutGrid />
            多股同列
          </button>
          <small v-if="!comparison">需勾选同一市场的 2 至 4 只</small>
        </template>
      </div>
      <p class="small sub">
        各市场价格按本币计。评分仅在同一市场内比较。{{
          pending ? '当前有 ' + pending + ' 只存在复核提示或待查公告。' : ''
        }}
      </p>
      <div class="empty" v-if="!rows.length">当前条件下暂无自选股票</div>
      <WatchQuotes
        v-else-if="layout !== 'card'"
        :mode="layout"
        v-model="chosen"
        :rows="subset"
        :sort="order"
        :desc="desc"
        @sort-by="sortBy"
      />
      <template v-else>
        <section class="watch-entry" v-for="r in subset" :key="r.market + r.symbol">
          <div class="main-line">
            <div class="rows asset-row">
              <input
                v-model="chosen"
                type="checkbox"
                :aria-label="'勾选 ' + r.symbol"
                :value="code(r)"
                :disabled="selected.length >= 200 && !chosen.includes(code(r))"
              />
              <WatchButton :m="r.market" :symbol="r.symbol" />
              <CloseBell :stock="r" small />
              <button class="left asset" @click="openStock(r.market, r.symbol)">
                <h3 class="ellipsis">{{ r.name }}</h3>
                <small class="ellipsis">{{ labels[r.market] }} · {{ r.symbol }} · {{ r.sector }}</small>
                <small
                  v-if="watchNote(r)?.groups?.length"
                  class="ellipsis brand"
                  :title="
                    watchNote(r)
                      ?.groups?.map((id) => groupLabel.get(id))
                      .join(' · ')
                  "
                >
                  {{
                    watchNote(r)
                      ?.groups?.map((id) => groupLabel.get(id))
                      .join(' · ')
                  }}
                </small>
              </button>
            </div>
            <div>
              <small>{{ r.date || '暂无行情' }}</small>
              <b>
                {{ price(r.price, r.market) }}
                <em :class="tone(r.change)">{{ pct(r.change, 2, true) }}</em>
              </b>
            </div>
            <div>
              <small>短期 / 长期分</small>
              <b>{{ num(r.short, 1) }} / {{ num(r.long, 1) }}</b>
            </div>
            <button
              class="link"
              :class="{ warn: r.alert || !r.checked }"
              @click="openStock(r.market, r.symbol, 'news')"
            >
              <ShieldAlert v-if="r.alert" />
              {{ r.alert ? '有待复核标题' : r.checked ? '查看资讯' : '待查公告' }}
              <ChevronRight />
            </button>
            <button class="btn sm" @click="inspect(r)" :disabled="job?.running">
              <RefreshCw />
              补充资料
            </button>
            <button class="btn sm tint" @click="openStock(r.market, r.symbol)">查看详情</button>
          </div>
          <button class="note-line rows" @click="openStock(r.market, r.symbol, 'note')">
            <StickyNote />
            <span class="ellipsis">{{ watchNote(r)?.note || '添加自选笔记' }}</span>
            <small class="push">{{ dt(watchNote(r)?.updated) }}</small>
          </button>
          <small v-if="r.reason" class="warn">{{ r.reason }}</small>
        </section>
      </template>
      <Pager
        v-if="rows.length > 15"
        v-model:page="page"
        v-model:size="size"
        :count="count"
        :total="rows.length"
      />
    </div>
  </template>
</template>
<style scoped>
.presentation button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  justify-content: center;
}
.presentation .lucide {
  width: 14px;
  height: 14px;
}
@media (max-width: 650px) {
  .presentation .lucide {
    display: none;
  }
}
.folders {
  margin-top: 17px;
  gap: 12px;
}
.folders select {
  max-width: min(100%, 250px);
  height: 33px;
  font-size: 13px;
}
.folders .small,
.multi {
  font-size: 12.5px;
  color: var(--sub);
}
.multi {
  padding: 9px 12px;
  background: var(--flat);
  border-radius: 8px;
  margin-top: 13px;
}
.multi small {
  font-size: 12px;
}
.multi label,
input[type='checkbox'] {
  cursor: pointer;
}
input[type='checkbox'] {
  accent-color: var(--brand);
  flex-shrink: 0;
}
.asset-row {
  gap: 4px;
  min-width: 0;
}
.asset-row input {
  margin: 0 4px 0 0;
}
.empty-watch {
  min-height: 410px;
  gap: 17px;
}
.empty-watch p {
  max-width: 385px;
}
.marker {
  height: 60px;
  width: 60px;
  background: var(--brand-bg);
  border-radius: 18px;
  color: var(--brand);
  display: grid;
  place-items: center;
}
.marker .lucide {
  width: 29px;
  height: 29px;
  stroke-width: 1.7;
}
.card-pad p {
  margin: 12px 0 16px;
}
.watch-entry {
  border-top: 1px solid var(--line);
  padding: 18px 0;
}
.watch-entry:last-child {
  padding-bottom: 0;
}
.main-line {
  display: grid;
  align-items: center;
  gap: 15px;
  grid-template-columns: minmax(164px, 1.5fr) minmax(135px, 1fr) minmax(116px, 0.8fr) 112px auto auto;
}
.main-line b {
  font-size: 14px;
  display: block;
  margin-top: 2px;
}
.main-line em {
  font-size: 12px;
  margin-left: 4px;
}
.main-line .asset {
  min-width: 0;
}
.asset small {
  display: block;
}
.asset:hover h3 {
  color: var(--brand);
}
.note-line {
  background: var(--flat);
  border-radius: 7px;
  padding: 9px 12px;
  margin-top: 13px;
  width: 100%;
  color: var(--sub);
  font-size: 12.5px;
}
.note-line:hover {
  color: var(--brand);
}
.note-line small {
  white-space: nowrap;
  font-size: 11px;
}
.note-line .lucide {
  width: 15px;
  height: 15px;
}
@media (max-width: 1160px) {
  .main-line {
    grid-template-columns: 1.7fr 1.1fr 1fr;
    gap: 14px;
    justify-items: start;
  }
  .main-line > div {
    max-width: 100%;
  }
}
@media (max-width: 720px) {
  .asset-row {
    grid-column: 1/-1;
    width: 100%;
  }
  .multi {
    gap: 6px;
  }
  .multi .btn {
    font-size: 12px;
    padding-inline: 8px;
  }
  .folders .push {
    margin-left: 0;
  }
  .folders .small {
    order: 3;
    width: 100%;
  }
  .main-line {
    grid-template-columns: 1fr 1fr;
  }
  .tools {
    width: 100%;
  }
  .tools input {
    flex: 1;
    width: 0;
  }
  .main-line > div {
    min-width: 0;
  }
  .main-line em {
    display: block;
    margin: 0;
  }
  .main-line b {
    font-size: 13px;
  }
}
</style>
