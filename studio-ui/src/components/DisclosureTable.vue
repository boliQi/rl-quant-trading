<script setup lang="ts">
import { ref, computed, shallowRef, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowLeft,
  ArrowUpRight,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Download,
  ExternalLink,
  History,
  LoaderCircle,
  Search,
  X,
} from '@lucide/vue'
import { api } from '../api'
import { active, version, market as m, isWatched, message, openStock } from '../state'
import {
  type Metric,
  type ReportBook,
  columns,
  headings,
  footnotes,
  sign,
  display,
  snapshotStats,
} from '../disclosures'
import { labels, dt, safeLink, tone } from '../format'
import { csv, paginate, resource, sortValue } from '../data'
import Pager from './Pager.vue'
import WatchButton from './WatchButton.vue'
import DisclosureStudy from './DisclosureStudy.vue'

const { value: directory } = resource(api.stocks)
const book = shallowRef<ReportBook>(),
  days = shallowRef<string[]>([])
const day = ref(''),
  symbol = ref(''),
  query = ref(''),
  focused = ref(false)
const loading = ref(false),
  error = ref(''),
  retry = ref(0)
const field = ref<Metric | 'day'>(columns[m.value][0].key),
  descending = ref(true)
const scope = ref('all'),
  side = ref('all')
const title = computed(() => headings[m.value])
const headers = computed(() => columns[m.value])
const area = ref<HTMLElement>()
const history = computed(() => !!symbol.value)
const session = computed(() => book.value?.day || day.value || days.value[0])
const position = computed(() => days.value.indexOf(session.value))
const years = computed(() => [...new Set(days.value.map((x) => x.slice(0, 4)))])
const year = computed(() => session.value?.slice(0, 4))
const subsetDays = computed(() => days.value.filter((x) => x.startsWith(year.value)))
function selectYear(e: Event) {
  const v = (e.target as HTMLSelectElement).value
  day.value = days.value.find((x) => x.startsWith(v)) || ''
}
function move(n: number) {
  const d = days.value[position.value + n]
  if (d) day.value = d
}
const members = computed(
  () => new Set([...active.value.plans['5'].items, ...active.value.plans['63'].items].map((p) => p.symbol)),
)
const listed = computed(() => (directory.value?.id === version.value ? directory.value.items : []))
const stock = computed(() => listed.value.find((x) => x.symbol === symbol.value))
const clean = (value: string) => value.toLowerCase().replace(/[.\s-]/g, '')
const term = computed(() => clean(query.value))
const suggestions = computed(() => {
  if (!term.value) return []
  const score = (s: string) => (clean(s) === term.value ? 0 : clean(s).startsWith(term.value) ? 1 : 2)
  return listed.value
    .filter((v) => clean(v.symbol + ' ' + v.name + ' ' + v.search).includes(term.value))
    .sort((a, b) => score(a.symbol) - score(b.symbol) || (b.cap || 0) - (a.cap || 0))
    .slice(0, 6)
})
function inspect(code: string) {
  if (!code) return
  symbol.value = code
  focused.value = false
  query.value = ''
  side.value = 'all'
  scope.value = 'all'
  field.value = 'day'
  descending.value = true
}
function back() {
  symbol.value = ''
  query.value = ''
  focused.value = false
  side.value = 'all'
  scope.value = 'all'
  field.value = headers.value[0].key
  descending.value = true
}
watch(version, () => {
  days.value = []
  day.value = ''
  back()
})
watch(
  [m, version, symbol, day, retry],
  async ([market, id, code, d], _, onCleanup) => {
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    book.value = undefined
    loading.value = true
    error.value = ''
    try {
      const result = await api.disclosures(market, d, code, ac.signal)
      if (ac.signal.aborted) return
      if (result.id !== id || result.market !== market || (d && d !== result.day))
        throw new Error('研究版本已更新，请重新读取')
      book.value = result
      if (!code) days.value = result.dates
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
function sort(key: Metric | 'day') {
  if (key === field.value) descending.value = !descending.value
  else {
    field.value = key
    descending.value = true
  }
}
const rows = computed(() =>
  (book.value?.items || [])
    .filter((row) => {
      if (scope.value === 'mine' && (!row.lookup || !isWatched(m.value, row.symbol))) return false
      if (scope.value === 'candidate' && (!row.lookup || !members.value.has(row.symbol))) return false
      if (side.value !== 'all') {
        const s = sign(m.value, row)
        if (!s || (side.value === 'positive') !== s > 0) return false
      }
      return !term.value || clean(row.name + row.symbol + (row.reason || '')).includes(term.value)
    })
    .sort((a, b) => {
      const k = field.value
      return k === 'day'
        ? (descending.value ? -1 : 1) * a.day.localeCompare(b.day)
        : sortValue(a[k], b[k], descending.value) || b.day.localeCompare(a.day)
    }),
)
const stats = computed(() => snapshotStats(m.value, rows.value, history.value))
const unchanged = computed(
  () =>
    m.value === 'hk' &&
    !history.value &&
    !!book.value?.items.length &&
    book.value.items.every((r) => r.delta === 0),
)
const { page, size, count, subset } = paginate(() => rows.value, 15)
watch([page, rows, size], () => area.value?.scrollTo(0, 0))
const label = computed(() => (m.value === 'us' ? '申报日' : m.value === 'cn' ? '榜单日期' : '持股日期'))
function download() {
  if (!book.value) return
  const link = book.value.url
  csv(
    labels[m.value] + '-' + title.value + '-' + (symbol.value || '全表') + '-' + session.value,
    [
      label.value,
      '股票代码',
      '名称',
      ...headers.value.map((c) => c.title + '（' + c.unit + '）'),
      ...(m.value === 'us' ? ['交易日', '交易方向'] : m.value === 'cn' ? ['上榜原因'] : []),
      '资料来源',
    ],
    rows.value.map((r) => [
      r.day,
      r.symbol,
      r.name,
      ...headers.value.map((c) => {
        const v = r[c.key]
        return v == null ? null : c.percent ? v * 100 : v / (c.factor || 1)
      }),
      ...(m.value === 'us' ? [r.period, r.side] : m.value === 'cn' ? [r.reason] : []),
      safeLink(r.url || link),
    ]),
  )
}
</script>
<template>
  <section class="card disclosures" :aria-label="title">
    <header class="between wrap">
      <h2 class="title-icon">
        <ClipboardList class="brand" />
        {{ title }}
      </h2>
      <div class="days rows wrap" v-if="days.length">
        <span>{{ history ? '历史截至' : label }}</span>
        <select aria-label="披露年份" :value="year" @change="selectYear">
          <option v-for="y in years" :key="y">{{ y }}</option>
        </select>
        <button
          class="icon sm"
          aria-label="前一披露日"
          :disabled="position >= days.length - 1 || loading"
          @click="move(1)"
        >
          <ChevronLeft />
        </button>
        <select
          aria-label="披露日期"
          :value="session"
          @change="day = ($event.target as HTMLSelectElement).value"
        >
          <option v-for="d in subsetDays" :key="d" :value="d">{{ d }}</option>
        </select>
        <button
          class="icon sm"
          aria-label="后一披露日"
          :disabled="position <= 0 || loading"
          @click="move(-1)"
        >
          <ChevronRight />
        </button>
        <button class="link" :disabled="position <= 0" @click="day = ''">最新</button>
      </div>
      <button class="btn" @click="download" :disabled="!rows.length">
        <Download />
        导出披露
      </button>
    </header>
    <div class="empty" v-if="error">
      {{ error }}
      <button class="btn" @click="retry++">重新读取</button>
    </div>
    <div class="empty" v-else-if="loading">
      <LoaderCircle class="spin" />
      正在读取公开资料
    </div>
    <div v-else-if="!session && !symbol" class="empty">
      {{ m === 'us' ? '尚未建立 Form 4 索引，请先导入季度档案。' : '暂无披露档案，更新行情后再试。' }}
    </div>
    <template v-else-if="book">
      <div class="source-line">
        <a :href="safeLink(book.url)" target="_blank" rel="noopener noreferrer">
          {{ book.source }}
          <ExternalLink />
        </a>
        <span v-if="days.length">
          收录 {{ days.at(-1) }} 至 {{ days[0] }} · {{ days.length.toLocaleString() }} 日
        </span>
        <span v-if="book.through !== days[0]" class="warn">
          最新记录 {{ days[0] }}，行情日 {{ book.through }}
        </span>
        <span>本机归档 {{ dt(book.fetched) }}</span>
      </div>
      <DisclosureStudy v-if="!history" />
      <div class="filters rows wrap">
        <template v-if="history">
          <button class="link" @click="back">
            <ArrowLeft />
            返回当日
          </button>
          <button class="ticker" @click="openStock(m, symbol)">
            {{ stock?.name }}
            <small>{{ symbol }}</small>
            <ArrowUpRight />
          </button>
        </template>
        <template v-else>
          <div class="chooser">
            <label class="rows">
              <Search />
              <input
                type="text"
                autocomplete="off"
                :placeholder="m === 'cn' ? '代码、名称或上榜原因' : '股票名称或代码'"
                aria-label="查找交易披露"
                v-model="query"
                @focus="focused = true"
                @input="focused = true"
                @blur="focused = false"
                @keydown.enter.prevent="inspect(suggestions[0]?.symbol || '')"
                @keydown.esc="query = ''"
              />
              <button v-if="query" class="icon sm" aria-label="清空查找" @click="query = ''"><X /></button>
            </label>
            <div v-if="focused && suggestions.length" class="chooser-list" @mousedown.prevent>
              <small>查个股历次记录 · 截至 {{ session }}</small>
              <button v-for="x in suggestions" :key="x.symbol" class="between" @click="inspect(x.symbol)">
                <span class="ellipsis">{{ x.name }}</span>
                <small>{{ x.symbol }}</small>
              </button>
            </div>
          </div>
          <select v-model="scope" aria-label="交易披露筛选">
            <option value="all">全部证券</option>
            <option value="mine">我的自选</option>
            <option value="candidate">本期候选</option>
          </select>
        </template>
        <select v-model="side" aria-label="记录方向">
          <option value="all">全部方向</option>
          <option value="positive">{{ m === 'hk' ? '增持' : m === 'cn' ? '净买入' : '买入 P' }}</option>
          <option value="negative">{{ m === 'hk' ? '减持' : m === 'cn' ? '净卖出' : '卖出 S' }}</option>
        </select>
      </div>
      <div class="metrics">
        <div v-for="(s, i) in stats" :key="s.title">
          {{ s.title }}
          <b :class="i === 2 ? 'up' : i === 3 ? 'down' : ''">{{ s.value.toLocaleString() }}</b>
        </div>
      </div>
      <p class="note">
        <span v-if="unchanged" class="warn">
          当期全部增减均为 0，无法据此判断有无交易。可切换至前一披露日核对。
        </span>
        {{ footnotes[m] }} 仅供查阅，不改变计划评分和仓位。
      </p>
      <div v-if="!rows.length" class="empty">
        当前条件下未查到记录。{{
          history ? '只展示本机已收录且能核对的记录。' : '可调整日期、方向或筛选条件。'
        }}
      </div>
      <template v-else>
        <div class="table-scroll registry" ref="area">
          <table>
            <thead>
              <tr>
                <th v-if="history">
                  <button @click="sort('day')">
                    {{ label }}
                    <component :is="field !== 'day' ? ArrowUpDown : descending ? ArrowDown : ArrowUp" />
                  </button>
                </th>
                <th v-else>证券 / 代码</th>
                <template v-if="m === 'us'">
                  <th>交易日</th>
                  <th>方向</th>
                </template>
                <th v-for="c in headers" :key="c.key">
                  <button @click="sort(c.key)" :class="{ selected: field === c.key }">
                    {{ c.title }} ({{ c.unit }})
                    <component :is="field !== c.key ? ArrowUpDown : descending ? ArrowDown : ArrowUp" />
                  </button>
                </th>
                <th v-if="m === 'cn'" class="reason">上榜原因</th>
                <th v-if="m === 'us'">文件</th>
                <th v-if="!history">回查</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in subset" :key="i">
                <td v-if="history">{{ row.day }}</td>
                <td v-else>
                  <div class="rows name">
                    <WatchButton v-if="row.lookup" :m="m" :symbol="row.symbol" />
                    <button :disabled="!row.lookup" class="left" @click="openStock(m, row.symbol)">
                      <b class="ellipsis" :title="row.name">{{ row.name || row.symbol }}</b>
                      <small>{{ row.symbol }}</small>
                    </button>
                  </div>
                </td>
                <template v-if="m === 'us'">
                  <td>{{ row.period }}</td>
                  <td>
                    <b :class="tone(sign(m, row))">{{ row.side === 'P' ? '买入 P' : '卖出 S' }}</b>
                  </td>
                </template>
                <td v-for="c in headers" :key="c.key" :class="c.signed ? tone(row[c.key]) : ''">
                  {{ display(row, c) }}
                </td>
                <td v-if="m === 'cn'" class="reason">{{ row.reason }}</td>
                <td v-if="m === 'us'">
                  <a :href="safeLink(row.url)" target="_blank" rel="noopener noreferrer">
                    Form 4
                    <ExternalLink />
                  </a>
                </td>
                <td v-if="!history">
                  <button
                    v-if="row.lookup"
                    class="link"
                    :aria-label="'查看 ' + row.symbol + ' 历次披露'"
                    @click="inspect(row.symbol)"
                  >
                    <History />
                    历次
                  </button>
                  <span v-else>—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <Pager v-model:page="page" v-model:size="size" :count="count" :total="rows.length" />
      </template>
    </template>
  </section>
</template>
<style src="./disclosure-table.css" scoped></style>
