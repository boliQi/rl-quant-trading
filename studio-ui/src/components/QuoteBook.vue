<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, Search, Star, X, ListFilter } from '@lucide/vue'
import {
  active,
  drawer,
  market,
  showSearch,
  isWatched,
  watchGroups,
  inGroup,
  openStock,
  quoteLink,
  version,
  toggleWatch,
} from '../state'
import { code, price, pct, amount, num, tone } from '../format'
import { resource, sortValue } from '../data'
import { api } from '../api'
import type { Stock } from '../types'

const selected = defineModel<string>({ required: true })
const { value: listing, error, loading, retry } = resource(api.stocks)
defineExpose({ listing })
const groups = ['全部', '自选', '短期', '长期', '异动'] as const
type Group = (typeof groups)[number]
const group = ref<Group>('全部'),
  folder = ref(''),
  q = ref(''),
  sector = ref('')
const filter = ref(false),
  scroll = ref(0),
  height = ref(550)
const heightPerRow = 44
const list = ref<HTMLElement>(),
  search = ref<HTMLInputElement>()
let resize: ResizeObserver | undefined
const plans = computed(
  () => new Set(active.value.plans[group.value === '短期' ? '5' : '63'].items.map((v) => v.symbol)),
)
const orderFields = ['amount', 'change', 'price', 'r5', 'r20', 'short', 'long', 'cap', 'pe'] as const
type Order = (typeof orderFields)[number]
const labels: Record<Order, string> = {
  price: '收盘',
  change: '涨幅',
  amount: '成交额',
  r5: '5 日',
  r20: '20 日',
  cap: '总市值',
  pe: '市盈率',
  short: '短期分',
  long: '长期分',
}
const order = ref<Order>('amount'),
  extra = ref<Order>('amount'),
  desc = ref(true)
const extraFields = orderFields.filter((v) => v !== 'price' && v !== 'change')
function sortExtra() {
  order.value = extra.value
  desc.value = true
}
function sort(field: Order) {
  desc.value = order.value === field ? !desc.value : true
  order.value = field
}
function setGroup(g: Group) {
  group.value = g
  if (g === '短期' || g === '长期') {
    extra.value = order.value = g === '短期' ? 'short' : 'long'
    desc.value = true
  }
}
const match = (s: string) => s.toLowerCase().replace(/[\s.\-_]/g, '')
const needle = computed(() => match(q.value))
const rows = computed(() => {
  const data = listing.value
  if (!data || data.id !== version.value || data.market !== market.value) return []
  const key = needle.value
  const target = active.value.asOf
  const result = data.items.filter((v) => {
    if (group.value === '自选' && !inGroup(market.value, v.symbol, folder.value)) return false
    if (group.value === '异动' && (v.date !== target || Math.abs(v.change ?? 0) < 5)) return false
    if ((group.value === '短期' || group.value === '长期') && !plans.value.has(v.symbol)) return false
    if (sector.value && v.sector !== sector.value) return false
    return (
      !key ||
      match(v.name).includes(key) ||
      match(v.symbol).includes(key) ||
      match(v.search || '').includes(key)
    )
  })
  const field = order.value
  const latest = (v: Stock) => v.date === target && !!v.amount && v.change != null
  return result.sort(
    (a, b) =>
      Number(latest(b)) - Number(latest(a)) ||
      sortValue(a[field], b[field], desc.value) ||
      a.symbol.localeCompare(b.symbol),
  )
})
const offset = computed(() => Math.max(0, Math.floor(scroll.value / heightPerRow) - 4))
const shown = computed(() =>
  rows.value.slice(offset.value, offset.value + Math.ceil(height.value / heightPerRow) + 9),
)
const index = computed(() => rows.value.findIndex((v) => v.symbol === selected.value))
function jump(i: number, focus = false) {
  const v = rows.value[i]
  if (!v) return
  selected.value = v.symbol
  void nextTick(() => {
    const box = list.value
    if (!box) return
    const top = heightPerRow * i
    if (top < box.scrollTop || top + heightPerRow > box.scrollTop + box.clientHeight) {
      box.scrollTop = Math.max(0, top - box.clientHeight / 2 + heightPerRow / 2)
      scroll.value = box.scrollTop
    }
    if (focus) box.focus({ preventScroll: true })
  })
}
function reset() {
  group.value = '全部'
  folder.value = ''
  sector.value = ''
  q.value = ''
}
watch(watchGroups, (groups) => {
  if (folder.value && folder.value !== 'loose' && !groups.some((g) => g.id === folder.value))
    folder.value = ''
})
watch([market, version], ([m], [old]) => {
  if (old !== m) reset()
})
watch(
  quoteLink,
  (v) => {
    if (v) reset()
  },
  { immediate: true },
)
watch(
  [rows, quoteLink],
  ([data, symbol]) => {
    if (!listing.value || listing.value.id !== version.value || listing.value.market !== market.value) return
    scroll.value = 0
    if (list.value) list.value.scrollTop = 0
    const target = symbol || selected.value
    if (symbol) quoteLink.value = ''
    const i = data.findIndex((v) => v.symbol === target)
    if (!data.length) selected.value = ''
    else if (symbol || i < 0) jump(Math.max(0, i))
  },
  { immediate: true },
)
// Do not steal focus while typing in a field, a native select, or an open dialog.
function keys(e: KeyboardEvent) {
  if (e.ctrlKey || e.altKey || e.metaKey || showSearch.value || drawer.value || e.isComposing) return
  const t = e.target as HTMLElement
  if (t?.matches('input,textarea,select,[contenteditable]')) return
  if (e.key === 'F6') {
    setGroup(group.value === '自选' ? '全部' : '自选')
  } else if (e.key === 'F10' && selected.value) openStock(market.value, selected.value, 'facts')
  else if (e.key === 'Insert' && selected.value) void toggleWatch(market.value, selected.value)
  else if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown'].includes(e.key)) {
    const step =
      (e.key.startsWith('Page') ? Math.floor(height.value / heightPerRow) : 1) *
      (e.key.endsWith('Up') ? -1 : 1)
    jump(Math.min(rows.value.length - 1, Math.max(0, index.value + step)), true)
  } else if (e.key === 'Enter' && selected.value && t === list.value) openStock(market.value, selected.value)
  else if (e.key === '/' || /^\d$/.test(e.key)) {
    if (e.key !== '/') q.value = e.key
    search.value?.focus()
    if (e.key === '/') search.value?.select()
  } else return
  e.preventDefault()
}
onMounted(() => {
  resize = new ResizeObserver((entries) => {
    height.value = entries[0].contentRect.height
  })
  if (list.value) resize.observe(list.value)
  document.addEventListener('keydown', keys)
})
onUnmounted(() => {
  document.removeEventListener('keydown', keys)
  resize?.disconnect()
})
function extraValue(v: Stock) {
  const x = v[extra.value]
  if (extra.value === 'r5' || extra.value === 'r20') return pct(x)
  if (extra.value === 'amount' || extra.value === 'cap') return x ? amount(x) : '—'
  return num(x, extra.value === 'pe' ? 2 : 1)
}
</script>
<template>
  <aside class="quote-list" aria-label="行情列表">
    <div class="book-head">
      <div class="book-search">
        <Search />
        <input
          ref="search"
          v-model="q"
          placeholder="代码 / 名称 / 拼音"
          aria-label="在行情中查找"
          @keydown.enter="jump(0, true)"
          @keydown.esc="q = ''"
        />
        <button v-if="q" title="清空搜索" @click="q = ''"><X /></button>
        <kbd v-else>/</kbd>
      </div>
      <button
        class="icon"
        aria-label="选择行业或排行"
        :aria-expanded="filter"
        :class="{ brand: filter || sector }"
        @click="filter = !filter"
      >
        <ListFilter />
      </button>
    </div>
    <div class="book-filters" v-if="filter || sector">
      <select v-model="sector" aria-label="板块范围">
        <option value="">全部行业</option>
        <option v-for="s in active.sectors" :key="s">{{ s }}</option>
      </select>
      <select v-model="extra" aria-label="行情指标" @change="sortExtra">
        <option v-for="f in extraFields" :key="f" :value="f">{{ labels[f] }}</option>
      </select>
    </div>
    <div class="book-groups" role="group" aria-label="行情分组">
      <button
        v-for="g in groups"
        :key="g"
        :aria-pressed="group === g"
        :title="
          g === '异动'
            ? '收盘涨跌幅绝对值 ≥ 5%'
            : g === '自选'
              ? 'F6 切换自选'
              : g === '全部'
                ? '最近成交优先'
                : g + '计划中的股票'
        "
        @click="setGroup(g)"
      >
        {{ g }}
      </button>
    </div>
    <select
      v-if="group === '自选' && watchGroups.length"
      class="folder"
      aria-label="行情自选分组"
      v-model="folder"
    >
      <option value="">全部分组</option>
      <option v-for="g in watchGroups" :key="g.id" :value="g.id">{{ g.name }}</option>
      <option value="loose">未分组</option>
    </select>
    <div class="quote-columns quote-grid">
      <span>名称 / 代码</span>
      <button
        v-for="k in ['price', 'change', extra] as Order[]"
        :key="k"
        :aria-label="'按' + labels[k] + '排序'"
        @click="sort(k)"
        :class="{ brand: order === k }"
      >
        {{ labels[k] }}
        <component v-if="order === k" :is="desc ? ArrowDown : ArrowUp" />
      </button>
    </div>
    <div
      class="quotes-scroll"
      ref="list"
      role="listbox"
      aria-label="联动股票"
      tabindex="0"
      :aria-activedescendant="selected ? 'ticker-' + selected : undefined"
      @scroll="scroll = ($event.currentTarget as HTMLElement).scrollTop"
    >
      <p v-if="loading" class="book-empty">正在载入行情…</p>
      <p v-else-if="error" class="book-empty">
        {{ error }}
        <button @click="retry" class="link">重试</button>
      </p>
      <p v-else-if="!rows.length" class="book-empty">
        {{ group === '自选' ? '暂无匹配的自选股' : '没有符合条件的股票' }}
        <button class="link" @click="reset">显示全部</button>
      </p>
      <div v-else :style="{ height: heightPerRow * rows.length + 'px' }">
        <div :style="{ transform: 'translateY(' + heightPerRow * offset + 'px)' }">
          <button
            v-for="v in shown"
            :id="'ticker-' + v.symbol"
            :key="v.symbol"
            role="option"
            :aria-selected="selected === v.symbol"
            tabindex="-1"
            class="quote-grid ticker"
            :title="v.name + ' · ' + v.symbol + ' · ' + (v.sector || '未分类') + ' · ' + (v.date || '无报价')"
            :style="{ height: heightPerRow + 'px' }"
            @click="selected = v.symbol"
            @dblclick="openStock(market, v.symbol)"
          >
            <span>
              <b class="ellipsis">{{ v.name }}</b>
              <small>
                <Star v-if="isWatched(market, v.symbol)" fill="currentColor" />
                {{ code(v.symbol) }}
                <i v-if="v.date !== active.asOf || !v.amount">旧</i>
              </small>
            </span>
            <strong :class="tone(v.change)">{{ price(v.price, market) }}</strong>
            <strong :class="tone(v.change)">{{ pct(v.change, 2, true) }}</strong>
            <span :class="extra === 'r5' || extra === 'r20' ? tone(v[extra]) : ''">{{ extraValue(v) }}</span>
          </button>
        </div>
      </div>
    </div>
    <footer>
      <span>共 {{ num(rows.length, 0) }} 只</span>
      <span>{{ group === '异动' ? '涨跌 ≥ 5%' : '收盘 · ' + active.currency }}</span>
      <button v-if="index >= 0" class="link" @click="jump(index, true)">定位当前</button>
    </footer>
  </aside>
</template>
<style scoped>
.folder {
  min-width: 0;
  flex: none;
  margin: 0 10px 6px;
  height: 30px;
  font-size: 12px;
}
.quote-list {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  min-height: 0;
  min-width: 0;
}
.book-head,
.book-filters,
.book-groups,
.book-search,
.quote-columns button,
footer,
.ticker small {
  display: flex;
  align-items: center;
}
.book-head,
.book-filters {
  padding: 10px 10px 6px;
  gap: 7px;
}
.book-search {
  flex: 1;
  min-width: 0;
  padding: 0 9px;
  gap: 7px;
  border: 1px solid var(--edge);
  background: var(--flat);
  border-radius: 5px;
  color: var(--sub);
  height: 32px;
}
.book-search:focus-within {
  border-color: var(--brand);
}
.book-search svg {
  width: 15px;
  height: 15px;
}
.book-search input {
  min-width: 0;
  flex: 1;
  height: 26px;
  background: none;
  padding: 0;
  border: 0;
  box-shadow: none;
  outline: 0;
  color: var(--ink);
  font-size: 12px;
}
.book-search kbd {
  font-size: 11px;
}
.book-filters {
  padding-top: 2px;
}
.book-filters select {
  max-width: 50%;
  flex: 1;
  font-size: 12px;
  height: 29px;
  padding: 0 6px;
}
.book-groups {
  padding-inline: 6px;
  gap: 2px;
}
.book-groups button {
  height: 34px;
  flex: 1;
  border-bottom: 2px solid transparent;
  color: var(--sub);
  font-size: 12.5px;
}
.book-groups button:hover,
.book-groups button[aria-pressed='true'] {
  color: var(--brand);
  font-weight: 650;
  border-color: var(--brand);
}
.quote-grid {
  display: grid;
  align-items: center;
  text-align: right;
  width: 100%;
  padding-inline: 11px 9px;
  gap: 3px;
  grid-template-columns: minmax(0, 1fr) 21% 21% 23%;
  line-height: 1.3;
}
.quote-grid > *:first-child {
  text-align: left;
  min-width: 0;
}
.quote-columns {
  background: var(--flat);
  border-block: 1px solid var(--edge);
  color: var(--sub);
  font-size: 11.5px;
  height: 31px;
  padding-right: 17px;
}
.quote-columns button {
  justify-content: flex-end;
  height: 100%;
}
.quote-columns button:hover {
  color: var(--brand);
}
.quote-columns svg {
  width: 12px;
  height: 12px;
}
.quotes-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: scroll;
  overscroll-behavior: contain;
  contain: strict;
  outline-offset: -2px;
}
.ticker {
  font-size: 12px;
  border-bottom: 1px solid var(--line);
  color: var(--ink);
}
.ticker b {
  display: block;
  font-size: 12px;
  font-weight: 580;
}
.ticker small {
  line-height: 1.35;
  font-size: 10px;
  gap: 4px;
  color: var(--sub);
}
.ticker small svg,
.ticker i {
  width: 11px;
  height: 11px;
  color: var(--gold);
  font-style: normal;
}
.ticker strong {
  font-weight: 600;
  letter-spacing: -0.1px;
}
.ticker > span:last-child {
  font-size: 11.5px;
  white-space: nowrap;
}
.ticker:hover {
  background: var(--hover);
}
.ticker[aria-selected='true'] {
  background: var(--brand-bg);
  box-shadow: inset 3px 0 var(--brand);
}
.ticker[aria-selected='true'] b {
  color: var(--brand-strong);
}
footer {
  justify-content: space-between;
  background: var(--flat);
  border-top: 1px solid var(--edge);
  padding: 7px 12px;
  color: var(--sub);
  font-size: 11px;
}
footer button {
  font-size: 11px;
}
.book-empty {
  text-align: center;
  padding: 32px 10px;
  color: var(--sub);
}
</style>
