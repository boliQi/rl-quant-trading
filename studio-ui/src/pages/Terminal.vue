<script setup lang="ts">
import { computed, defineAsyncComponent, onUnmounted, ref, shallowRef, watch } from 'vue'
import {
  Archive,
  ChartCandlestick,
  ChevronRight,
  ExternalLink,
  Keyboard,
  Maximize2,
  Minimize2,
  Newspaper,
  RefreshCw,
} from '@lucide/vue'
import {
  active,
  home,
  go,
  version,
  market,
  terminalMode,
  quoteFiling,
  message,
  openStock,
  notify,
  job,
  refresh,
  openSector,
} from '../state'
import {
  labels,
  markets,
  benchmarks,
  pct,
  price,
  shortDate,
  num,
  tone,
  amount,
  safeLink,
  newsNames,
} from '../format'
import { api } from '../api'
import { tapeNotes } from '../tape'
import type { Bar, Detail, MarketData } from '../types'
import EmptyMarket from '../components/EmptyMarket.vue'
import Sparkline from '../components/Sparkline.vue'
import WatchButton from '../components/WatchButton.vue'
import CloseBell from '../components/CloseBell.vue'
import QuoteChart from '../components/QuoteChart.vue'
import QuoteBook from '../components/QuoteBook.vue'
const MarketPulse = defineAsyncComponent(() => import('../components/MarketPulse.vue'))
const IndexBoard = defineAsyncComponent(() => import('../components/IndexBoard.vue'))
const ActivityTable = defineAsyncComponent(() => import('../components/ActivityTable.vue'))
const DisclosureTable = defineAsyncComponent(() => import('../components/DisclosureTable.vue'))

const all = computed(() => markets.map((m) => home.value!.markets[m]))
const ArchiveInspector = defineAsyncComponent(() => import('../components/ArchiveInspector.vue'))
const archiveOpen = ref(false)
const selected = ref('')
const book = ref<InstanceType<typeof QuoteBook>>()
const detail = shallowRef<Detail>(),
  error = ref(''),
  retry = ref(0)
const full = shallowRef<Bar[]>(),
  fetching = ref(false),
  source = ref('')
const chart = computed(() => full.value || detail.value?.chart || [])
const zoom = ref(false),
  info = ref(false)
const facts = computed(() => detail.value?.facts)
const q = computed(() => detail.value?.row.quote)
const latest = computed(() => detail.value?.evidence.items?.slice(0, 2) || [])
const mark = computed(() =>
  quoteFiling.value?.market === market.value && quoteFiling.value?.symbol === selected.value
    ? quoteFiling.value.mark
    : undefined,
)
watch(selected, (_, previous) => {
  if (previous && !mark.value) quoteFiling.value = undefined
})
onUnmounted(() => {
  quoteFiling.value = undefined
})
const notes = computed(() => {
  const data = detail.value
  if (!data) return []
  return tapeNotes(mark.value ? { ...data, filingMarks: [mark.value, ...(data.filingMarks || [])] } : data)
})
const stats = computed(() => {
  const prev = q.value?.prev,
    high = q.value?.high,
    low = q.value?.low
  return [
    ['今开', price(q.value?.open, market.value), prev && q.value?.open ? tone(q.value.open - prev) : ''],
    ['最高', price(high, market.value), prev && high ? tone(high - prev) : ''],
    ['最低', price(low, market.value), prev && low ? tone(low - prev) : ''],
    ['昨收', price(prev, market.value), ''],
    ['成交额', amount(facts.value?.amount), ''],
    ['振幅', pct(prev && high && low ? (high - low) / prev : null, 2, false, false), ''],
    ['总市值', amount(facts.value?.cap), ''],
    ['市盈率', num(facts.value?.pe), ''],
  ]
})
function breadth(d: MarketData, n: number) {
  const b = d.breadth
  return (n / Math.max(1, b.up + b.flat + b.down)) * 100 + '%'
}
let pending: AbortController | undefined
async function history() {
  if (full.value) {
    full.value = undefined
    source.value = ''
    return
  }
  pending?.abort()
  const ac = new AbortController()
  pending = ac
  fetching.value = true
  try {
    const data = await api.history(market.value, selected.value, ac.signal)
    if (ac.signal.aborted || data.id !== version.value) return
    if (data.chart.length <= (detail.value?.chart?.length || 0)) notify('已显示本机通过核对的全部历史')
    else {
      full.value = data.chart
      source.value = data.source
    }
  } catch (e) {
    if (!ac.signal.aborted) notify(message(e), 'error')
  } finally {
    if (!ac.signal.aborted) fetching.value = false
  }
}
watch(market, () => {
  selected.value = ''
  zoom.value = false
})
watch([market, version, selected, retry], ([m, id, s], _, clean) => {
  archiveOpen.value = false
  detail.value = undefined
  error.value = ''
  full.value = undefined
  source.value = ''
  pending?.abort()
  fetching.value = false
  if (!s || !id) {
    zoom.value = false
    return
  }
  const ac = new AbortController()
  const timer = setTimeout(async () => {
    try {
      const data = await api.stock(m, s, ac.signal)
      if (ac.signal.aborted) return
      if (data.id !== id || data.market !== m || data.facts.symbol !== s)
        throw Error('行情版本已变更，请更新后重试')
      detail.value = data
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    }
  }, 65)
  clean(() => {
    ac.abort()
    clearTimeout(timer)
  })
})
onUnmounted(() => pending?.abort())
</script>
<template>
  <section class="terminal" :class="{ wide: zoom && terminalMode === 'quote' }" aria-label="收盘行情工作台">
    <div class="ticker-strip">
      <button
        v-for="(d, i) in all"
        :key="markets[i]"
        :aria-label="'行情切换至' + labels[markets[i]]"
        :aria-pressed="markets[i] === market"
        @click="go('terminal', markets[i])"
      >
        <div class="index-head">
          <b>{{ labels[markets[i]] }}</b>
          <span>{{ benchmarks[markets[i]] }}</span>
          <small v-if="d.id" :class="{ warn: d.stale }">{{ shortDate(d.asOf) }} 收盘</small>
        </div>
        <template v-if="d.id">
          <div class="index-bar">
            <strong>{{ num(d.index.price) }}</strong>
            <b :class="tone(d.index.r1)">{{ pct(d.index.r1) }}</b>
            <Sparkline :values="d.index.series.slice(-40).map((v) => v[1])" :class="tone(d.index.r1)" />
          </div>
          <div
            class="market-ratio"
            :title="'上涨 ' + d.breadth.up + ' · 平盘 ' + d.breadth.flat + ' · 下跌 ' + d.breadth.down"
          >
            <span class="up">涨 {{ num(d.breadth.up, 0) }}</span>
            <div class="bar">
              <i :style="{ width: breadth(d, d.breadth.up) }" />
              <i :style="{ width: breadth(d, d.breadth.down) }" />
            </div>
            <span class="down">跌 {{ num(d.breadth.down, 0) }}</span>
          </div>
        </template>
        <span v-else class="muted">尚未载入</span>
      </button>
    </div>
    <EmptyMarket v-if="!active.id" />
    <IndexBoard v-else-if="terminalMode === 'index'" :key="market" />
    <MarketPulse v-else-if="terminalMode === 'pulse'" />
    <ActivityTable v-else-if="terminalMode === 'activity'" :key="market" />
    <DisclosureTable v-else-if="terminalMode === 'disclosure'" :key="market" />
    <div class="terminal-body" v-else>
      <QuoteBook ref="book" v-show="!zoom" v-model="selected" />
      <article class="instrument" v-if="detail && facts">
        <header class="instrument-head">
          <div class="instrument-name">
            <button :title="facts.name" class="ellipsis" @click="openStock(market, selected)">
              {{ facts.name }}
            </button>
            <div class="ellipsis">
              {{ facts.symbol }}
              <button @click="openSector(facts.sector)" v-if="facts.sector">{{ facts.sector }}</button>
            </div>
          </div>
          <div class="last-price" :class="tone(facts.change)">
            <strong>{{ price(facts.price, market) }}</strong>
            <b>{{ pct(facts.change, 2, true) }}</b>
            <small :class="facts.date === active.asOf && !detail.inactiveHistory ? 'muted' : 'warn'">
              {{ detail.inactiveHistory ? '无当日成交 · 末次 ' + chart.at(-1)?.[0] : facts.date || '无报价' }}
              · {{ active.currency }}
            </small>
          </div>
          <div class="instrument-actions">
            <WatchButton :m="market" :symbol="selected" large />
            <CloseBell :stock="facts" :plans="detail.plans" />
            <button
              class="icon"
              title="更新此股日线与资讯"
              :disabled="job?.running"
              @click="refresh(market, 'inspect', selected)"
            >
              <RefreshCw :class="{ spin: job?.running && job.focus === selected }" />
            </button>
            <button class="icon" title="键盘快捷键" :aria-expanded="info" @click="info = !info">
              <Keyboard />
            </button>
            <button class="icon" :aria-label="zoom ? '恢复股票列表' : '放大图表区'" @click="zoom = !zoom">
              <Minimize2 v-if="zoom" />
              <Maximize2 v-else />
            </button>
            <button class="btn primary" @click="openStock(market, selected, 'plan')">
              研究计划
              <ChevronRight />
            </button>
          </div>
        </header>
        <div class="hotkeys" v-if="info">
          <span>F2 指数行情</span>
          <span>F3 市场全景</span>
          <span>F4 两融 / 卖空</span>
          <span>F5 分时 / K 线</span>
          <span>↑ ↓ 切换股票</span>
          <span>PageUp / PageDown 翻页</span>
          <span>F6 自选</span>
          <span>F7 交易披露</span>
          <span>F8 多股同屏</span>
          <span>F9 板块轮动</span>
          <span>Insert 加减自选</span>
          <span>F10 基本面</span>
          <span>双击打开个股</span>
        </div>
        <div class="stats">
          <span v-for="s in stats" :key="s[0]">
            {{ s[0] }}
            <b :class="s[2]">{{ s[1] }}</b>
          </span>
        </div>
        <QuoteChart
          v-if="chart.length"
          :key="selected + (mark?.url || '')"
          :highlight="mark?.url"
          :symbol="selected"
          :bars="chart"
          :listing="book?.listing?.id === version ? book.listing.items : []"
          :notes="notes"
          :name="facts.name"
          :source="source || detail.source"
          :full="!!full"
          :loading="fetching"
          @history="history"
        />
        <div class="chart-missing" v-else>
          <ChartCandlestick />
          <strong>暂无核对通过的日线</strong>
          <small>{{ facts.reason || '可单独更新此股，缺少报价时不绘制走势。' }}</small>
          <button class="btn" :disabled="job?.running" @click="refresh(market, 'inspect', selected)">
            更新此股
          </button>
        </div>
        <footer class="links">
          <div class="desk">
            <button @click="openStock(market, selected, 'news')">
              <Newspaper />
              资讯与公告
              <ChevronRight />
            </button>
            <small>
              {{ facts.newsChecked ? (facts.newsIncomplete ? '检索不完整' : '已查新闻') : '新闻待查' }}
            </small>
            <button aria-haspopup="dialog" class="archive-link" @click="archiveOpen = true">
              <Archive />
              日线档案
            </button>
            <button @click="openStock(market, selected, 'facts')">
              基本面
              <kbd>F10</kbd>
            </button>
            <button class="link" @click="openStock(market, selected, 'brief')">
              研究简报
              <ChevronRight />
            </button>
          </div>
          <a
            class="headline"
            v-for="item in latest"
            :key="item.title + item.day"
            :href="safeLink(item.url)"
            :title="item.title"
            target="_blank"
            rel="noreferrer noopener"
          >
            <small>{{ shortDate(item.day) }}</small>
            <span :class="{ warn: item.level !== 'info' }">{{ newsNames[item.kind] }}</span>
            <span class="ellipsis">{{ item.title }}</span>
            <ExternalLink />
          </a>
          <small v-if="!latest.length" class="none">暂无匹配条目，仍需核查官方披露。</small>
        </footer>
        <ArchiveInspector
          v-if="archiveOpen"
          :m="market"
          :symbol="selected"
          :name="facts.name"
          :version="detail.id"
          :as-of="detail.asOf"
          @close="archiveOpen = false"
        />
      </article>
      <div v-else class="instrument book-placeholder">
        <ChartCandlestick />
        <span>{{ error || (selected ? '正在读取日线…' : '在行情列表中选择股票') }}</span>
        <button v-if="error" class="link" @click="retry++">重试</button>
      </div>
    </div>
  </section>
</template>
<style scoped src="./terminal.css"></style>
