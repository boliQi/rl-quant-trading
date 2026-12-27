<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, CalendarDays, CircleHelp, Download, LoaderCircle, Search } from '@lucide/vue'
import { api } from '../api'
import { csv, paginate } from '../data'
import { labels, labelKey, newsNames, dt, num, safeLink } from '../format'
import { openStock } from '../state'
import { issuerResource, elsewhere, marked, later, type Listing, type Reference } from '../issuers'
import type { Market } from '../types'
import Pager from './Pager.vue'
const props = defineProps<{ market: Market; symbol: string; compact?: boolean }>()
const choice = ref('')
const hours = ref(false)
const other = ref(false)
const kind = ref('all')
const search = ref('')
const days = ref(30)
const top = ref<HTMLElement>()
const anchor = computed(() => labelKey(props.market, props.symbol))
const { data, loading, issue, retry } = issuerResource(anchor, (signal) =>
  api.issuer(props.market, props.symbol, signal),
)
const listings = computed(() => data.value?.members.filter((v) => !v.secondary) ?? [])
const skipped = computed(() => data.value?.members.filter((v) => v.secondary) ?? [])
const reference = computed(
  () =>
    listings.value.find((s) => labelKey(s.market, s.symbol) === (choice.value || anchor.value)) ??
    listings.value.find((s) => s.market === props.market) ??
    listings.value[0],
)
const base = computed(() => reference.value?.market ?? props.market)
const ticker = computed(() => reference.value?.symbol ?? props.symbol)
const close = computed(() => reference.value?.close ?? data.value?.close)
const recent = computed(() => {
  const v = data.value
  if (!v) return []
  const earliest = new Date(Date.parse(v.today + 'T00:00:00Z') - (days.value - 1) * 86400000)
    .toISOString()
    .slice(0, 10)
  return v.items.filter((g) => g[0].day >= earliest)
})
const isOther = (group: Reference[]) => elsewhere(group, base.value)
const post = (g: Reference[]) => !!close.value && later(g, close.value)
const types = computed(() => [
  { key: 'all', name: '全部', count: recent.value.length },
  { key: 'filing', name: '公告', count: recent.value.filter((g) => g[0].kind === 'filing').length },
  { key: 'news', name: '新闻', count: recent.value.filter((g) => g[0].kind === 'news').length },
  { key: 'risk', name: '待核', count: recent.value.filter(marked).length },
])
const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  return recent.value.filter((g) => {
    if (kind.value === 'risk' ? !marked(g) : kind.value !== 'all' && g[0].kind !== kind.value) return false
    if (other.value && !isOther(g)) return false
    if (hours.value && !post(g)) return false
    return (
      !q || g.some((e) => [e.title, e.symbol, e.source, e.subject].some((s) => s.toLowerCase().includes(q)))
    )
  })
})
const { page, count, size, subset } = paginate(() => filtered.value, 15)
watch(page, (n, prev) => {
  if (n !== prev && (top.value?.getBoundingClientRect().top ?? 1) < 0)
    top.value?.scrollIntoView({ block: 'start' })
})
const badges = (g: Reference[]) => [...new Set(g.map((i) => labels[i.market]))].join(' / ')
function matching(g: Reference[], s: Listing) {
  return g.some((x) => x.market === s.market && x.symbol === s.symbol)
}
function coverage(s: Listing) {
  const c = s.coverage
  const filing = c.fallback
    ? '公告回退缓存'
    : c.filings
      ? '公告已查'
      : c.indexOnly
        ? '仅公告索引'
        : '公告未查'
  const news = c.newsPartial ? '新闻来源不全' : c.news ? '新闻已查' : '新闻未查'
  return filing + ' · ' + news
}
function archive(m: Market) {
  const a = data.value?.archive[m]
  if (!a?.days) return '无本地公告索引'
  return (
    '公告索引 ' +
    a.from +
    ' 至 ' +
    a.to +
    '，' +
    a.days +
    ' 天' +
    (a.partial ? '，未完整 ' + a.partial + ' 天' : '')
  )
}
function clear() {
  kind.value = 'all'
  search.value = ''
  hours.value = other.value = false
  days.value = 365
}
function download() {
  const current = data.value
  if (!current || !filtered.value.length) return
  csv(
    ticker.value + '-多地信息-' + current.today,
    [
      '参照市场',
      '参照代码',
      '参照收盘时刻_北京',
      '分组序号',
      '记录市场',
      '证券代码',
      '类别',
      '主题',
      '标题',
      '来源日期或北京时间',
      '本机采集UTC',
      '来源',
      '获取渠道',
      '标题待核',
      '仅其他市场',
      '参照收盘后',
      '链接',
    ],
    filtered.value.flatMap((g, i) =>
      g.map((r) => [
        labels[base.value],
        ticker.value,
        close.value,
        i + 1,
        labels[r.market],
        r.symbol,
        newsNames[r.kind],
        r.subject,
        r.title,
        r.published ?? r.day,
        r.observed,
        r.source,
        r.origin === 'archive' ? '公告索引' : '研究快照',
        r.level === 'info' ? '' : '待核',
        isOther(g) ? '是' : '否',
        post(g) ? '是' : g.some((x) => !x.published) ? '时间不详' : '否',
        safeLink(r.url),
      ]),
    ),
  )
}
</script>

<template>
  <section class="issuer" :class="{ compact }" aria-label="多地信息时间线">
    <div v-if="loading" class="empty">
      <LoaderCircle class="spin" />
      正在匹配各市场的本地记录…
    </div>
    <div v-else-if="issue" class="empty">
      {{ issue }}
      <button class="btn" @click="retry">重试</button>
    </div>
    <template v-else-if="data">
      <div class="between wrap">
        <div>
          <h2>
            {{ reference?.name || symbol }}
            <small>· {{ labels[base] }}收盘 {{ dt(close, true) }}（北京）</small>
          </h2>
          <p>同一机构在不同市场的资料，仅供核对。价格、证券类别和成交时段可能不同。</p>
        </div>
        <button class="btn sm" :disabled="!filtered.length" @click="download">
          <Download />
          导出多地信息
        </button>
      </div>
      <div class="listings" aria-label="对应证券">
        <div
          v-for="s in listings"
          :key="s.market + s.symbol"
          class="listing"
          :class="{ current: s === reference }"
        >
          <div class="between wrap">
            <span class="pill" :class="s.market === base ? 'positive' : 'blue'">
              {{ labels[s.market] }} · {{ s.symbol }}
            </span>
            <small>{{ s.quoteDay === s.asOf ? s.quoteDay : '缺同日行情' }}</small>
          </div>
          <button class="link company" @click="openStock(s.market, s.symbol, 'news')">
            {{ s.name }}
            <ArrowUpRight />
          </button>
          <div class="meta">
            <span>
              公告
              <b>{{ num(recent.filter((g) => g[0].kind === 'filing' && matching(g, s)).length, 0) }}</b>
            </span>
            <span>
              新闻
              <b>{{ num(recent.filter((g) => g[0].kind === 'news' && matching(g, s)).length, 0) }}</b>
            </span>
            <button
              class="link choose-reference"
              :aria-label="'以' + s.symbol + '为参照'"
              :aria-pressed="s === reference"
              @click="choice = labelKey(s.market, s.symbol)"
            >
              {{ s === reference ? '当前参照' : '设为参照' }}
            </button>
          </div>
        </div>
      </div>
      <details class="coverage">
        <summary>
          <CircleHelp />
          来源范围、时间与缺口
        </summary>
        <div v-for="s in listings" :key="s.market + s.symbol">
          <b>{{ labels[s.market] }} {{ s.symbol }}</b>
          · 快照 {{ dt(s.created, true) }} · {{ coverage(s) }}
          <br />
          {{ archive(s.market) }}
          <span v-if="s.skipped" class="warn">，跳过 {{ s.skipped }} 条未核对标识或早于上市的记录。</span>
        </div>
        <p>
          按东方财富机构编号关联。公告取本机索引与各市场快照，新闻只含快照内的逐股匹配，不含关联快讯。首次采集可能晚于标示的发布时间。仅有日期的标题沿用来源日期，不能确定是否在收盘之后。具体时刻统一显示北京时间。
        </p>
        <p>
          卡片统计所选时段各代码关联数。列表将同日同一公告编号或同日同标题同链接的记录合并，导出时逐条保留来源。其他市场指本机只在参照市场之外检索到的记录。标题待核仅提示复查，不改变评分、风控或历史回测。
        </p>
      </details>
      <p v-if="skipped.length" class="warn">
        同市场另有码有较新行情，已排除 {{ skipped.map((s) => s.symbol).join('、') }} 的资料。
      </p>
      <p v-if="listings.some((s) => s.ambiguous)" class="warn">
        有证券的历史标识冲突，已跳过该证券的对应公告索引。
      </p>
      <details v-if="data.agenda.length" class="appointments">
        <summary>
          <CalendarDays />
          未来 120 天公司日程 · {{ data.agenda.length }}
          <small>按来源当地日期</small>
        </summary>
        <a
          v-for="a in data.agenda"
          :key="a.day + a.market + a.symbol + a.url + a.title"
          :href="safeLink(a.url)"
          target="_blank"
          rel="noopener noreferrer"
        >
          <span>{{ a.day }} · {{ labels[a.market] }} {{ a.symbol }}</span>
          {{ a.title }} {{ a.estimated ? '· 预计' : '' }}
          <small>{{ a.source }} · {{ a.timezone }}</small>
          <ArrowUpRight />
        </a>
      </details>
      <div ref="top" class="between wrap tools">
        <div class="segment compact wrap" role="group" aria-label="按多地信息类型筛选">
          <button
            v-for="t in types"
            :key="t.key"
            :class="{ on: kind === t.key }"
            :aria-pressed="kind === t.key"
            @click="kind = t.key"
          >
            {{ t.name }} {{ t.count }}
          </button>
        </div>
        <select v-model.number="days" aria-label="多地信息时段">
          <option v-for="n in [7, 30, 90, 365]" :key="n" :value="n">近 {{ n }} 天</option>
        </select>
      </div>
      <div class="filters rows wrap">
        <div class="find">
          <Search />
          <input
            type="search"
            v-model="search"
            aria-label="搜索多地标题或来源"
            placeholder="标题、主题、代码或来源"
            maxlength="100"
          />
        </div>
        <label>
          <input type="checkbox" v-model="other" />
          仅其他市场
        </label>
        <label>
          <input type="checkbox" v-model="hours" />
          收盘后
        </label>
      </div>
      <p class="tally" aria-live="polite">
        匹配 {{ num(filtered.length, 0) }} 组 · 参照 {{ labels[base] }} {{ ticker }}
        <span v-if="hours">· 仅含有明确发布时间的记录</span>
      </p>
      <div v-if="!filtered.length" class="empty">
        <span>当前范围未检索到标题。</span>
        <button class="link" @click="clear">清空筛选并查看一年</button>
      </div>
      <template v-else>
        <article v-for="(g, i) in subset" :key="g[0].url + g[0].day + i">
          <div class="meta">
            <span class="pill" :class="g[0].kind === 'filing' ? 'positive' : 'blue'">
              {{ badges(g) }} · {{ newsNames[g[0].kind] }}
            </span>
            <time>{{ g[0].published ? dt(g[0].published, true) : g[0].day + ' · 仅日期' }}</time>
            <span>{{ g[0].source }}</span>
            <span v-if="marked(g)" class="pill caution">标题待核</span>
            <strong v-if="post(g)">收盘后</strong>
          </div>
          <a class="headline" :href="safeLink(g[0].url)" target="_blank" rel="noopener noreferrer">
            {{ g[0].title }}
            <ArrowUpRight />
          </a>
          <details v-if="g.length > 1" class="merged">
            <summary>同一记录在 {{ g.length }} 个代码下出现 · 展开来源</summary>
            <a
              v-for="v in g"
              :key="labelKey(v.market, v.symbol)"
              :href="safeLink(v.url)"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ v.symbol }} · {{ v.source }} · 采集 {{ dt(v.observed, true) }} · {{ v.title }}
              <ArrowUpRight />
            </a>
          </details>
          <small v-else>{{ g[0].symbol }} · {{ g[0].subject }} · 采集 {{ dt(g[0].observed, true) }}</small>
        </article>
        <Pager
          v-if="count > 1 || size > 15"
          v-model:page="page"
          v-model:size="size"
          :count="count"
          :total="filtered.length"
        />
      </template>
    </template>
  </section>
</template>
<style scoped>
.issuer {
  min-width: 0;
  max-width: 100%;
  container-type: inline-size;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.issuer h2 {
  font-size: 17px;
  line-height: 1.5;
}
.issuer h2 small {
  font-weight: 400;
  font-size: 12px;
}
.issuer p {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.7;
  margin: 5px 0;
}
.issuer .warn {
  color: var(--gold);
}
.issuer .between {
  gap: 8px;
}
.issuer .rows {
  gap: 9px;
}
.listings {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(205px, 100%), 1fr));
  gap: 10px;
  margin: 12px 0;
}
.listing {
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 9px;
  min-width: 0;
  padding: 11px 13px;
}
.listing.current {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
}
.company {
  font-size: 15px;
  line-height: 1.45;
  margin: 8px 0;
  white-space: normal;
  text-align: left;
  overflow-wrap: anywhere;
  max-width: 100%;
}
.listing small,
.listing span {
  font-size: 11px;
}
.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  font-size: 12px;
  color: var(--sub);
}
.meta b {
  margin-left: 2px;
  font-size: 13px;
  color: var(--ink);
  font-weight: 550;
}
.meta strong {
  color: var(--brand);
  font-weight: 550;
}
.choose-reference {
  margin-left: auto;
  font-size: 11px;
}
.choose-reference[aria-pressed='true'] {
  color: var(--sub);
  cursor: default;
}
details {
  line-height: 1.75;
  color: var(--sub);
  font-size: 12px;
}
details summary {
  color: var(--brand);
  cursor: pointer;
  padding: 4px 0;
  width: fit-content;
}
details summary .lucide {
  display: inline-block;
  vertical-align: middle;
  width: 15px;
  height: 15px;
  margin: 0 6px 2px 0;
}
.appointments summary small {
  margin-left: 6px;
}
details > div {
  padding: 5px 0;
}
details a {
  display: block;
  margin: 5px 0;
}
details a:hover {
  color: var(--brand);
}
.appointments {
  margin-top: 6px;
  padding: 6px 11px;
  border-radius: 7px;
  background: var(--blue-bg);
}
.appointments summary {
  color: var(--blue);
}
.appointments span {
  font-weight: 550;
  color: var(--ink);
  margin-right: 6px;
}
a .lucide {
  display: inline-block;
  vertical-align: middle;
  width: 13px;
}
.tools {
  margin-top: 16px;
  scroll-margin-top: 110px;
}
.tools select {
  font-size: 13px;
  padding-block: 4px;
  min-height: 31px;
}
.filters {
  margin: 12px 0;
}
.filters label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  white-space: nowrap;
  font-size: 12px;
}
.filters input[type='checkbox'] {
  accent-color: var(--brand);
  margin: 0;
}
.find {
  position: relative;
  flex: 1 1 225px;
  max-width: 100%;
}
.find input {
  padding-left: 31px;
  font-size: 13px;
  width: 100%;
  min-width: 0;
}
.find .lucide {
  position: absolute;
  left: 9px;
  top: 50%;
  transform: translateY(-50%);
  width: 15px;
  color: var(--sub);
}
article {
  border-top: 1px solid var(--line);
  padding: 14px 0;
}
article small {
  font-size: 11px;
}
.headline {
  display: block;
  padding: 7px 0 5px;
  font-size: 14px;
  font-weight: 540;
  color: var(--ink);
  line-height: 1.55;
}
.headline:hover {
  text-decoration: underline;
  color: var(--brand);
}
@container (max-width:430px) {
  .listing {
    padding: 10px;
  }
  .company {
    font-size: 14px;
    margin: 7px 0 0;
  }
  .listing .meta {
    margin-top: 4px;
  }
  .issuer .tools select {
    flex-grow: 1;
  }
  .issuer :deep(.pager) {
    flex-wrap: wrap;
    justify-content: flex-start;
    gap: 8px;
  }
  .issuer :deep(.pager .rows) {
    flex-wrap: wrap;
    gap: 6px;
  }
}
</style>
