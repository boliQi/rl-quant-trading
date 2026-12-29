<script setup lang="ts">
import ResearchBrief from './ResearchBrief.vue'
import FinancialSeries from './FinancialSeries.vue'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onMounted,
  onBeforeUnmount,
  ref,
  shallowRef,
  watch,
} from 'vue'
import {
  Columns3,
  ChartCandlestick,
  ArrowUpRight,
  Bookmark,
  BookOpenText,
  ChevronRight,
  Download,
  FileText,
  Layers,
  LoaderCircle,
  RefreshCw,
  X,
  MinusCircle,
  ExternalLink,
  CircleHelp,
  Check,
  StickyNote,
} from '@lucide/vue'
import { choices, compareStock } from '../compare'
import { api } from '../api'
import {
  home,
  drawer,
  go,
  job,
  message,
  refresh,
  save,
  savedPlan,
  toggleWatch,
  watches,
  openStock,
  viewQuote,
  openReplay,
} from '../state'
import { dt, labels, labelKey, num, price, pct, tone, amount, safeLink, currencies } from '../format'
import type { Detail, Horizon } from '../types'
import NewsList from './NewsList.vue'
import PlanDetail from './PlanDetail.vue'
import PriceChart from './PriceChart.vue'
import MoveReview from './MoveReview.vue'
import HoldingWindows from './HoldingWindows.vue'
import WatchButton from './WatchButton.vue'
import CloseBell from './CloseBell.vue'

const options = computed(() => drawer.value!)
const m = computed(() => options.value.m)
const data = computed(() => home.value!.markets[m.value])
const detail = shallowRef<Detail>(),
  issue = ref('')
const tab = ref('plan'),
  h = ref<Horizon>('5'),
  note = ref('')
const card = ref<HTMLElement>(),
  body = ref<HTMLElement>()
const plan = computed(() => detail.value?.plans[h.value])
const report = computed(() => detail.value?.row.report)
const company = computed(() => detail.value?.row.company)
const storyType = ref('all')
const stories = computed(() =>
  storyType.value === 'archive'
    ? detail.value?.newsArchive || []
    : [...(detail.value?.evidence.items || []), ...(detail.value?.policy || [])]
        .filter((x) => storyType.value === 'all' || x.kind === storyType.value)
        .sort((a, b) => Date.parse(b.published) - Date.parse(a.published)),
)
const savedNote = computed(() => watches.value.get(labelKey(m.value, options.value.symbol)))
const ActivityTable = defineAsyncComponent(() => import('./ActivityTable.vue'))
const FilingSearch = defineAsyncComponent(() => import('./FilingSearch.vue'))
const IssuerTimeline = defineAsyncComponent(() => import('./IssuerTimeline.vue'))
const otherMarkets = computed(() => detail.value?.related?.some((s) => s.market !== m.value))
function showIssuer() {
  storyType.value = 'issuer'
  switchTab('news')
}
const tabs = computed(() => [
  ['plan', '研究计划'],
  ['chart', '行情走势'],
  ['facts', '基本面'],
  ['activity', m.value === 'cn' ? '融资融券' : m.value === 'hk' ? '申报淡仓' : '场外成交'],
  ['news', '公告与新闻'],
  ['brief', '研究简报'],
  ['note', '我的笔记'],
])
const before = document.activeElement as HTMLElement
function switchTab(t: string) {
  tab.value = t
  nextTick(() => body.value?.scrollTo({ top: 0 }))
}
function focusLoop(e: KeyboardEvent) {
  if (e.key !== 'Tab') return
  const focusable = card.value?.querySelectorAll<HTMLElement>(
    'button:not([disabled]),a[href],input,textarea,select:not([disabled])',
  )
  if (!focusable?.length) return
  const first = focusable[0],
    last = focusable[focusable.length - 1]
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault()
    last.focus()
  }
  if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault()
    first.focus()
  }
}
function close() {
  drawer.value = undefined
}
function inspect() {
  refresh(m.value, 'inspect', options.value.symbol)
}
watch(
  drawer,
  (v) => {
    if (!v) return
    tab.value = v.tab || 'plan'
    h.value = v.h
    note.value = savedNote.value?.note || ''
    storyType.value = 'all'
    if (body.value) body.value.scrollTop = 0
  },
  { immediate: true },
)
watch(
  () => [drawer.value, drawer.value ? data.value?.id : null, home.value?.revision],
  async (_, __, onCleanup) => {
    if (!drawer.value) return
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    if (detail.value?.facts.symbol !== options.value.symbol || detail.value?.id !== data.value?.id)
      detail.value = undefined
    issue.value = ''
    try {
      const r = await api.stock(m.value, options.value.symbol, ac.signal)
      if (!ac.signal.aborted) detail.value = r
    } catch (e) {
      if (!ac.signal.aborted) issue.value = message(e)
    }
  },
  { immediate: true },
)
onMounted(() => card.value?.focus())
onBeforeUnmount(() => before?.focus({ preventScroll: true }))
const statCards = computed(() => {
  const f = detail.value?.facts,
    q = detail.value?.row.quote,
    s = detail.value?.stat
  const pp = (v: number | null | undefined) => price(v, m.value)
  return [
    ['开盘', pp(q?.open)],
    ['最高', pp(q?.high)],
    ['最低', pp(q?.low)],
    ['参考前收', pp(q?.prev)],
    ['市值', amount(f?.cap)],
    ['成交额', amount(q?.amount)],
    ['20 日成交中位', amount(s?.amount20)],
    ['量比 3 / 20', num(s?.volumePulse)],
    ['5 日涨跌', pct(f?.r5)],
    ['20 日涨跌', pct(f?.r20)],
    ['63 日涨跌', pct(f?.r63)],
    ['63 日距高点', pct(f?.dd)],
    ['20 日年化波动', pct(f?.vol, 1, false, false)],
    ['ATR / 价格', pct(s?.atr, 2, false, false)],
    ['20 日均线', pp(s?.ma20)],
    ['60 日均线', pp(s?.ma60)],
  ]
})
const facts = computed(() => {
  const f = detail.value?.facts,
    r = report.value
  return [
    ['市盈率', num(f?.pe)],
    ['市净率', num(detail.value?.row.quote.pb)],
    ['总市值', amount(f?.cap)],
    ['净资产收益率', pct(r?.roe, 2, true, false)],
    ['营业收入', amount(r?.sales)],
    ['营收同比', pct(r?.salesYoY, 2, true)],
    ['净利润', amount(r?.profit)],
    ['净利润同比', pct(r?.profitYoY, 2, true)],
    ['毛利率', pct(r?.grossMargin, 2, true, false)],
    ['净利率', pct(r?.netMargin, 2, true, false)],
    ['资产负债率', pct(r?.debt, 2, true, false)],
    ['每股收益', num(r?.eps, 3)],
  ]
})
</script>
<template>
  <div class="overlay drawer-layer" @click.self="close">
    <div
      class="drawer"
      ref="card"
      role="dialog"
      aria-modal="true"
      :aria-label="'证券研究 ' + options.symbol"
      tabindex="-1"
      @keydown="focusLoop"
    >
      <header class="drawer-title between">
        <div class="rows">
          <span class="pill positive">{{ labels[m] }}</span>
          <span class="ellipsis">{{ options.symbol }}</span>
          <span v-if="detail" class="sector-label ellipsis">{{ detail.facts.sector }}</span>
        </div>
        <div class="rows">
          <button
            class="icon"
            :class="{ brand: choices[m].includes(options.symbol) }"
            :aria-pressed="choices[m].includes(options.symbol)"
            :title="choices[m].includes(options.symbol) ? '移出个股对比' : '加入个股对比'"
            @click="compareStock(m, options.symbol)"
          >
            <Columns3 />
          </button>
          <button class="icon" title="在行情中心查看" @click="viewQuote(m, options.symbol)">
            <ChartCandlestick />
          </button>
          <WatchButton large :m="m" :symbol="options.symbol" />
          <CloseBell v-if="detail" :stock="detail.facts" :plans="detail.plans" :prefer="h" />
          <button class="icon" title="更新此股日线与资讯" @click="inspect()" :disabled="job?.running">
            <RefreshCw :class="{ spin: job?.running && job.focus === options.symbol }" />
          </button>
          <i class="split-line"></i>
          <button class="icon" @click="close" aria-label="关闭个股详情"><X /></button>
        </div>
      </header>
      <template v-if="detail">
        <div class="stock-head between">
          <div class="grow">
            <h2 :title="detail.facts.name" class="ellipsis">{{ detail.facts.name }}</h2>
            <small class="ellipsis" :title="detail.row.english">
              {{ detail.facts.group }} · {{ detail.facts.date || '无报价' }} · {{ data.currency }}
            </small>
          </div>
          <div class="right quote-now">
            <strong>{{ price(detail.facts.price, m) }}</strong>
            <div :class="tone(detail.facts.change)">{{ pct(detail.facts.change, 2, true) }}</div>
          </div>
        </div>
        <nav class="tabs">
          <button
            v-for="[key, label] in tabs"
            :key="key"
            :class="{ on: tab === key }"
            @click="switchTab(key)"
          >
            {{ label }}
          </button>
        </nav>
        <div class="drawer-body" ref="body">
          <div v-if="issue" class="hint caution">{{ issue }}</div>
          <div v-if="data.stale || detail.facts.date !== data.asOf" class="hint caution">
            缺少最新收盘报价，请核对日期后再使用。
          </div>
          <div v-if="detail.related?.length && ['plan', 'facts', 'chart'].includes(tab)" class="sibling">
            <div class="rows wrap">
              <span>同一公司</span>
              <button
                class="link"
                v-for="s in detail.related"
                :key="s.market + s.symbol"
                :title="
                  s.name +
                  ' · ' +
                  (s.date || '无同日收盘') +
                  ' · ' +
                  price(s.price, s.market) +
                  ' ' +
                  currencies[s.market]
                "
                @click="openStock(s.market, s.symbol, tab, h)"
              >
                {{ labels[s.market] }} {{ s.symbol }} · {{ s.name }}
                <ArrowUpRight />
              </button>
              <button v-if="otherMarkets" class="link" @click="showIssuer">
                核对多地信息
                <ChevronRight />
              </button>
            </div>
            <small v-if="tab === 'facts'">
              依据东方财富机构编号匹配。币种、交易日、股权类别和存托比例可能不同，不能直接比较每股价格。
            </small>
          </div>
          <template v-if="tab === 'plan'">
            <div class="between period-line" v-if="plan">
              <div class="segment">
                <button @click="h = '5'" :class="{ on: h === '5' }">短期 5 日</button>
                <button @click="h = '63'" :class="{ on: h === '63' }">长期 63 日</button>
              </div>
              <div class="rows">
                <span class="sub small">综合分</span>
                <strong class="big-score">{{ num(plan.score, 1) }}</strong>
                <small>/ 100</small>
              </div>
            </div>
            <PlanDetail v-if="plan" :plan="plan" />
            <div v-else class="empty">
              <MinusCircle />
              <h3>暂未纳入研究计划</h3>
              <p>{{ detail.facts.reason || '信号数据不足' }}。可浏览其他资料，或补充最新日线和公司信息。</p>
              <button class="btn tint" @click="inspect" :disabled="job?.running">
                <Download />
                补充个股资料
              </button>
            </div>
          </template>
          <template v-if="tab === 'chart'">
            <div class="between wrap replay-link">
              <MoveReview
                v-if="detail.chart.length > 1"
                :m="m"
                :h="h"
                :symbols="[options.symbol]"
                :selected="options.symbol"
                :version="detail.id"
                :as-of="data.asOf"
              />
              <small v-else>按观察日期查看当时的 K 线和后续表现</small>
              <button class="link" @click="openReplay(m, detail.row.symbol)">
                历史回放
                <ChevronRight />
              </button>
            </div>
            <div v-if="detail.inactiveHistory" class="hint caution">
              <CircleHelp />
              截至 {{ detail.chart.at(-1)?.[0] }} 的历史成交 ·
              {{ detail.source }}。本期缺少有效成交，不参与当日评分或计划。
            </div>
            <PriceChart v-if="detail.chart.length > 1" :detail="detail" :plan="plan" />
            <div v-else class="empty">
              <Layers />
              没有足够的同日日线
              <button class="btn" @click="inspect" :disabled="job?.running">载入历史</button>
            </div>
            <HoldingWindows
              v-if="detail.chart.length > 1"
              :key="m + detail.row.symbol"
              :market="m"
              :symbol="detail.row.symbol"
              :id="detail.id"
              :horizon="Number(h)"
            />
            <div class="figures">
              <div v-for="[t, v] in statCards" :key="t">
                <small>{{ t }}</small>
                <b>{{ v }}</b>
              </div>
            </div>
            <div class="hint" v-if="detail.history">
              <CircleHelp />
              <span>
                日线来自{{ detail.source
                }}{{ detail.history.source.includes('+') ? '及腾讯证券增量' : '' }}，已缓存
                {{ detail.history.count }} 个交易日。最近收盘报价来自腾讯证券。
              </span>
            </div>
          </template>
          <template v-if="tab === 'facts'">
            <div class="section-heading between wrap">
              <h3 class="title-icon">
                <FileText />
                财务摘要
              </h3>
              <small>{{ report?.period ? report.period + ' · ' + report.kind : '缺少可用财报' }}</small>
            </div>
            <div class="company-detail">
              <h4>{{ company?.fullName || detail.row.english || detail.facts.name }}</h4>
              <small>
                {{ detail.facts.group }} · {{ detail.facts.sector }} · 最小股数 {{ num(detail.row.lot, 0)
                }}{{ detail.row.lotConfirmed ? '' : '（待核对）' }}
              </small>
              <details v-if="company?.business || company?.industry || detail.row.listed">
                <summary>公司资料与主营业务</summary>
                <div class="company-meta">
                  <span v-if="company?.exchange">{{ company.exchange }}</span>
                  <span v-if="company?.region">地区 {{ company.region }}</span>
                  <span v-if="company?.founded">成立 {{ company.founded }}</span>
                  <span v-if="detail.row.listed">
                    {{ detail.facts.symbol.endsWith('.BJ') ? '挂牌 / 上市' : '上市' }} {{ detail.row.listed }}
                  </span>
                </div>
                <p v-if="company?.business">{{ company.business }}</p>
                <small>东方财富 · 公司资料{{ company?.industry ? ' · ' + company.industry : '' }}</small>
              </details>
            </div>
            <div class="figures">
              <div v-for="[k, v] in facts" :key="k">
                <small>{{ k }}</small>
                <b>{{ v }}</b>
              </div>
            </div>
            <div class="hint" :class="{ caution: !report?.published }">
              <CircleHelp />
              <div v-if="report?.period">
                报告期末 {{ report.period }}，{{
                  report.published ? '来源标注日期 ' + report.published : '指标来源未提供披露日期'
                }}，采集于 {{ dt(report.observed, true) }}。市值以 {{ data.currency }} 计，财务数据{{
                  report.ccy ? '以 ' + report.ccy + ' 计' : '币种待核对，不能直接与市值相除'
                }}。不同累计口径的 ROE 不宜直接比较。
                <p v-if="report.resultsNotice">
                  <a
                    class="link"
                    :href="safeLink(report.resultsNotice.url)"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ report.resultsNotice.day }} 业绩公告 · {{ report.resultsNotice.title }}
                    <ArrowUpRight />
                  </a>
                  公告由{{ report.resultsNotice.source }}提供。请核对原文，指标可能经过后续修订。
                </p>
              </div>
              <div v-else>财报覆盖不足，基本面缺值不代表公司经营情况为零。</div>
            </div>
            <FinancialSeries :detail="detail" />
            <div class="section-heading between">
              <h3>资料来源</h3>
              <small>{{ report?.source }}</small>
            </div>
            <div class="rows wrap">
              <a
                v-for="v in detail.links"
                :key="v.name"
                class="btn sm"
                :href="safeLink(v.url)"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ v.name }}
                <ExternalLink />
              </a>
            </div>
          </template>
          <ActivityTable
            :as-of="options.activityDay"
            :frozen="options.frozenActivity"
            v-if="tab === 'activity'"
            :detail="detail"
            :key="detail.market + detail.facts.symbol + (options.activityDay || '')"
          />
          <template v-if="tab === 'news'">
            <div class="section-heading between wrap">
              <div class="segment compact wrap">
                <button
                  v-for="[k, label] in [
                    ['all', '全部'],
                    ...(otherMarkets ? [['issuer', '多地上市']] : []),
                    ['filing', '公司公告'],
                    ['past', '历史公告'],
                    ['news', '个股新闻'],
                    ['wire', '关联快讯'],
                    ['policy', '政策与数据'],
                    [
                      'archive',
                      '本地存档' + (detail.newsArchive?.length ? ' ' + detail.newsArchive.length : ''),
                    ],
                  ]"
                  :key="k"
                  :class="{ on: k === storyType }"
                  @click="storyType = k"
                >
                  {{ label }}
                </button>
              </div>
              <button class="link" :disabled="job?.running" @click="inspect">
                <RefreshCw />
                检查更新
              </button>
            </div>
            <IssuerTimeline
              v-if="storyType === 'issuer' && otherMarkets"
              :key="m + options.symbol"
              :market="m"
              :symbol="options.symbol"
              compact
            />
            <FilingSearch
              v-else-if="storyType === 'past'"
              :key="m + options.symbol"
              :market="m"
              :symbol="options.symbol"
            />
            <template v-else>
              <div class="hint" v-if="storyType === 'archive'">
                <CircleHelp />
                近 90 天采集、未列在当前清单里的新闻链接。仅供查阅，不参与本期评分和风控。
              </div>
              <div class="hint" v-else>
                <CircleHelp />
                <div>
                  公司公告{{ detail.evidence.filingsChecked ? '已查询' : '待查询' }}，新闻{{
                    detail.evidence.newsChecked ? '已查询' : '待查询'
                  }}。
                  <span class="warn" v-if="detail.evidence.filingsFallback">
                    公告使用回退缓存，请复核原文。
                  </span>
                  <span v-if="detail.evidence.newsIncomplete" class="warn">
                    部分新闻来源缺失或使用旧缓存。
                  </span>
                  <span v-if="detail.evidence.items?.some((x) => x.kind === 'wire')">
                    关联快讯按媒体标注展示，可能涉及同行或上下游，不计入公司风险。
                  </span>
                  标题命中风险词只提示核查，未找到记录也不能排除其他风险。
                </div>
              </div>
              <a
                v-for="e in storyType === 'archive' ? [] : detail.agenda"
                :key="e.title + e.day"
                class="hint positive"
                :href="safeLink(e.url)"
                target="_blank"
                rel="noopener noreferrer"
              >
                <ArrowUpRight />
                预告 · {{ e.day }} {{ e.title }} · {{ e.source }}
              </a>
              <NewsList :items="stories" :m="m" />
            </template>
          </template>
          <ResearchBrief v-if="tab === 'brief'" :detail="detail" :data="data" />
          <template v-if="tab === 'note'">
            <div class="section-heading between">
              <h3 class="title-icon">
                <StickyNote />
                自选笔记
              </h3>
              <small>{{ savedNote ? '本机更新于 ' + dt(savedNote.updated) : '保存时加入自选' }}</small>
            </div>
            <textarea
              v-model="note"
              rows="10"
              maxlength="2400"
              placeholder="写下关注原因、预期催化因素、需要证伪的假设，以及下次复核日期…"
              aria-label="自选笔记"
            ></textarea>
            <div class="between">
              <small>{{ note.length }} / 2400</small>
              <button class="btn primary" @click="toggleWatch(m, options.symbol, note)">
                <Check />
                保存笔记
              </button>
            </div>
          </template>
        </div>
        <footer class="drawer-footer between">
          <button class="link" @click="go('validation', m)">
            <BookOpenText />
            查看验证
            <ChevronRight />
          </button>
          <button v-if="plan" :class="['btn', savedPlan(plan) ? 'tint' : 'primary']" @click="save(plan)">
            <Bookmark :fill="savedPlan(plan) ? 'currentColor' : 'none'" />
            {{ savedPlan(plan) ? '已保存 · 查看复盘' : '保存' + (h === '5' ? '短期' : '长期') + '计划' }}
          </button>
          <button v-else class="btn" @click="go('sources', m)">
            数据覆盖
            <ArrowUpRight />
          </button>
        </footer>
      </template>
      <div v-else-if="issue" class="empty">{{ issue }}</div>
      <div v-else class="empty">
        <LoaderCircle class="spin" />
        正在读取 {{ options.symbol }}
      </div>
    </div>
  </div>
</template>
<style scoped>
.drawer-layer {
  justify-content: flex-end;
  backdrop-filter: none;
}
.sibling {
  padding: 10px 12px;
  border-radius: 9px;
  background: var(--brand-faint);
  font-size: 12px;
  margin: 13px 0 2px;
}
.replay-link {
  font-size: 12px;
  color: var(--sub);
  gap: 6px;
  margin-block: 9px 12px;
}
.replay-link small {
  font-size: 12px;
}
.replay-link button {
  font-size: 12px;
}
.sibling .link {
  font-size: 12px;
}
.sibling small {
  display: block;
  margin-top: 4px;
}
.drawer {
  width: min(710px, 100%);
  height: 100%;
  background: var(--surface);
  box-shadow: -10px 0 70px #1024352b;
  display: flex;
  flex-direction: column;
  animation: slide 0.16s ease-out;
  outline: none;
  --pad-d: 26px;
}
.drawer-title {
  padding: 16px var(--pad-d) 8px;
  font-size: 13px;
  color: var(--sub);
}
.drawer-title > .rows {
  gap: 10px;
}
.sector-label {
  border-left: 1px solid var(--edge);
  padding-left: 12px;
}
.stock-head {
  padding: 4px var(--pad-d) 8px;
}
.stock-head h2 {
  font-size: 23px;
  font-weight: 660;
  margin-bottom: 2px;
}
.stock-head small {
  display: block;
}
.quote-now strong {
  font-size: 24px;
  letter-spacing: -0.6px;
}
.quote-now div {
  font-size: 13px;
  font-weight: 610;
}
.drawer .tabs {
  padding-inline: var(--pad-d);
  margin-bottom: 1px;
  flex: none;
  gap: 26px;
}
.drawer-body {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  padding: 0 var(--pad-d) 24px;
  overscroll-behavior: contain;
}
.drawer-body > .hint {
  margin-top: 14px;
}
.period-line,
.section-heading {
  padding: 19px 0 11px;
}
.big-score {
  font-size: 21px;
  letter-spacing: -0.45px;
  color: var(--brand);
}
.drawer-footer {
  padding: 14px var(--pad-d);
  box-shadow: 0 -3px 12px #10243504;
  border-top: 1px solid var(--edge);
}
.figures {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px 13px;
  padding: 21px 0 8px;
}
.figures small,
.figures b {
  display: block;
  word-break: break-word;
}
.figures b {
  font-size: 15px;
  margin-top: 4px;
  font-weight: 600;
}
.company-detail {
  padding: 16px;
  background: var(--flat);
  border-radius: 10px;
}
.company-detail h4 {
  margin-bottom: 5px;
}
.company-detail details {
  font-size: 12px;
  line-height: 1.7;
}
.company-detail summary {
  width: fit-content;
  margin-top: 9px;
  cursor: pointer;
  font-weight: 550;
  color: var(--brand);
}
.company-meta {
  margin: 8px 0;
  display: flex;
  flex-wrap: wrap;
  gap: 3px 14px;
  color: var(--sub);
}
.company-detail p {
  margin-bottom: 6px;
  overflow-wrap: anywhere;
}
textarea {
  width: 100%;
  margin: 6px 0 10px;
}
@media (max-width: 620px) {
  .drawer {
    --pad-d: 16px;
  }
  .drawer .tabs {
    gap: 18px;
  }
  .drawer .tabs > button {
    font-size: 13px;
  }
  .stock-head h2 {
    font-size: 19px;
  }
  .quote-now strong {
    font-size: 21px;
  }
  .figures {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 13px;
  }
  .sector-label {
    display: none;
  }
  .drawer-title > .rows {
    gap: 6px;
  }
}
</style>
