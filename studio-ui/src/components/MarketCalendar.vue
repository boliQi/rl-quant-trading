<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowLeft,
  ArrowUpRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  LoaderCircle,
  Search,
} from '@lucide/vue'
import { api } from '../api'
import { resource, paginate, csv } from '../data'
import { labels, num, safeLink } from '../format'
import { active, market, openStock, isWatched, version } from '../state'
import type { Upcoming } from '../types'
import Pager from './Pager.vue'

defineEmits<{ back: [] }>()
const { value, loading, error, retry } = resource(api.calendar)
const records = computed(() => (value.value?.id === version.value ? value.value.items : []))
const today = computed(() => active.value.clock.local.slice(0, 10))
const first = ref(today.value.slice(0, 7))
const selected = ref('')
const interval = ref(0)
const timeRanges = [
  [0, '全部日期'],
  [7, '未来 7 天'],
  [30, '30 天'],
  [90, '90 天'],
] as const
const kind = ref('')
const query = ref('')
const sector = ref('')
const scope = ref('')
const kinds = { macro: '宏观', earnings: '财报与会议', exDate: '除权除息', unlock: '限售股解禁' } as const
type Kind = keyof typeof kinds
const eventKind = (e: Upcoming): Kind =>
  !e.symbol ? 'macro' : e.kind === 'unlock' || e.kind === 'exDate' ? e.kind : 'earnings'
const zone = (e: Upcoming) =>
  e.timezone === 'America/New_York'
    ? '美东'
    : e.timezone === 'Asia/Hong_Kong'
      ? '香港'
      : e.timezone === 'Asia/Shanghai'
        ? '北京'
        : e.timezone
const sectors = computed(() =>
  [...new Set(records.value.flatMap((r) => (r.sector ? [r.sector] : [])))].sort((a, b) =>
    a.localeCompare(b, 'zh-CN'),
  ),
)
const candidates = computed(
  () => new Set([...active.value.plans['5'].items, ...active.value.plans['63'].items].map((p) => p.symbol)),
)
const held = computed(() => new Set(active.value.holdings.items.map((p) => p.symbol)))
const context = computed(() => {
  const term = query.value.trim().toLowerCase()
  return records.value.filter((e) => {
    if (scope.value === 'star' && !isWatched(market.value, e.symbol)) return false
    if (scope.value === 'held' && !held.value.has(e.symbol)) return false
    if (scope.value === 'plan' && !candidates.value.has(e.symbol)) return false
    if (sector.value && sector.value !== e.sector) return false
    return (
      !term || [e.symbol, e.name, e.title, e.sector, e.source].some((v) => v?.toLowerCase().includes(term))
    )
  })
})
const byType = computed(() =>
  kind.value ? context.value.filter((e) => eventKind(e) === kind.value) : context.value,
)
const days = computed(() => {
  const map = new Map<string, number>()
  for (const e of byType.value) map.set(e.day, (map.get(e.day) || 0) + 1)
  return map
})
const dates = computed(() => [...days.value.keys()])
const stats = computed(() => {
  const counts: Record<Kind, number> = { macro: 0, earnings: 0, exDate: 0, unlock: 0 }
  for (const e of context.value) counts[eventKind(e)]++
  return (Object.keys(kinds) as Kind[])
    .filter((k) => k !== 'unlock' || market.value === 'cn')
    .map((k) => ({ k, title: kinds[k], count: counts[k] }))
})
// Work in calendar dates only. Converting midnight to the browser's local zone shifts some US dates.
const iso = (stamp: number) => new Date(stamp).toISOString().slice(0, 10)
const midnight = (day: string) => Date.parse(day + 'T00:00:00Z')
const oneDay = 86400000
const week = ['一', '二', '三', '四', '五', '六', '日']
const weekday = (day: string) => (new Date(midnight(day)).getUTCDay() + 6) % 7
const monthStart = computed(() => midnight(first.value + '-01'))
function monthShift(n: number) {
  const d = new Date(monthStart.value)
  return iso(d.setUTCMonth(d.getUTCMonth() + n)).slice(0, 7)
}
const initialMonth = computed(() => [today.value, records.value[0]?.day || today.value].sort()[0].slice(0, 7))
const lastMonth = computed(() =>
  [today.value, records.value.at(-1)?.day || today.value].sort()[1].slice(0, 7),
)
const grid = computed(() => {
  const begin = monthStart.value
  const offset = weekday(first.value + '-01')
  const stop = (midnight(monthShift(1) + '-01') - begin) / oneDay
  const max = Math.max(1, ...days.value.values())
  return Array.from({ length: Math.ceil((offset + stop) / 7) * 7 }, (_, i) => {
    const day = iso(begin + (i - offset) * oneDay)
    const count = days.value.get(day) || 0
    return {
      day,
      label: Number(day.slice(-2)),
      outside: i < offset || i >= offset + stop,
      count,
      weight: count ? Math.round(7 + 23 * Math.sqrt(count / max)) + '%' : '0%',
    }
  })
})
const inMonth = computed(() => grid.value.reduce((n, d) => n + (d.outside ? 0 : d.count), 0))
const until = computed(() => iso(midnight(today.value) + (interval.value - 1) * oneDay))
const items = computed(() => {
  if (selected.value) return byType.value.filter((e) => e.day === selected.value)
  if (interval.value) return byType.value.filter((e) => e.day >= today.value && e.day <= until.value)
  return byType.value
})
const symbols = computed(() => new Set(items.value.filter((e) => e.symbol).map((e) => e.symbol)).size)
const { page, size, count, subset } = paginate(() => items.value, 15)
const panel = ref<HTMLElement>()
watch(page, (n) => {
  if (n > 1) panel.value?.scrollIntoView({ block: 'start' })
})
function pick(day: string) {
  interval.value = 0
  selected.value = selected.value === day ? '' : day
  if (day) first.value = day.slice(0, 7)
}
function windowOf(n: number) {
  interval.value = n
  selected.value = ''
  first.value = (n ? today.value : dates.value[0] || today.value).slice(0, 7)
}
function reset() {
  scope.value = query.value = sector.value = kind.value = ''
  windowOf(0)
  first.value = today.value.slice(0, 7)
}
watch([market, version], reset)
watch([kind, scope, query, sector], () => windowOf(0))
function download() {
  csv(
    labels[market.value] + '事件日历-' + today.value,
    [
      '日期',
      '时区',
      '类别',
      '代码',
      '名称',
      '行业',
      '事件',
      '预估标记',
      '预计解禁股数',
      '预计解禁占总股本(%)',
      '来源',
      '链接',
      '采集时间',
    ],
    items.value.map((e) => [
      e.day,
      e.timezone,
      kinds[eventKind(e)],
      e.symbol,
      e.name,
      e.sector,
      e.title,
      e.estimated ? '预估' : '',
      e.shares,
      e.fraction == null ? '' : Number((e.fraction * 100).toFixed(6)),
      e.source,
      safeLink(e.url),
      e.observed,
    ]),
  )
}
</script>
<template>
  <section class="agenda card">
    <div class="between wrap head">
      <div class="rows wrap">
        <button class="btn sm" @click="$emit('back')">
          <ArrowLeft />
          信息追踪
        </button>
        <h2 class="title-icon">
          <CalendarDays />
          {{ labels[market] }}事件日历
        </h2>
        <small>市场当地日期 {{ today }}</small>
      </div>
      <button class="btn sm" :disabled="!items.length" @click="download">
        <Download />
        导出日程
      </button>
    </div>
    <div class="rows wrap tools">
      <label class="query">
        <Search />
        <input v-model="query" type="search" placeholder="代码、公司、事件或来源" aria-label="搜索日程" />
      </label>
      <select v-model="scope" aria-label="日程股票范围">
        <option value="">全部范围</option>
        <option value="star">我的自选</option>
        <option value="plan">首页候选</option>
        <option value="held">我的持仓</option>
      </select>
      <select v-model="sector" aria-label="日程行业">
        <option value="">所有行业</option>
        <option v-for="v in sectors" :key="v" :value="v">{{ v }}</option>
      </select>
      <button class="link" @click="reset">重置</button>
    </div>
    <div class="topics" role="group" aria-label="日程类别">
      <button :aria-pressed="!kind" @click="kind = ''">
        全部事件
        <b>{{ num(context.length, 0) }}</b>
      </button>
      <button
        v-for="t in stats"
        :key="t.k"
        :class="t.k"
        :aria-pressed="kind === t.k"
        @click="kind = kind === t.k ? '' : t.k"
      >
        <i />
        {{ t.title }}
        <b>{{ num(t.count, 0) }}</b>
      </button>
    </div>
  </section>
  <section v-if="loading" class="card empty">
    <LoaderCircle class="spin" />
    正在读取市场日历
  </section>
  <section v-else-if="error || (value && value.id !== version)" class="card empty">
    {{ error || '研究已更新，请重新读取日历' }}
    <button class="btn" @click="retry">重试</button>
  </section>
  <section v-else class="calendar">
    <aside>
      <div class="card month">
        <div class="between">
          <div class="rows">
            <button
              class="icon sm"
              :disabled="first <= initialMonth"
              @click="first = monthShift(-1)"
              aria-label="上个月"
            >
              <ChevronLeft />
            </button>
            <h3>{{ first.slice(0, 4) }} 年 {{ Number(first.slice(5)) }} 月</h3>
            <button
              class="icon sm"
              :disabled="first >= lastMonth"
              @click="first = monthShift(1)"
              aria-label="下个月"
            >
              <ChevronRight />
            </button>
          </div>
          <button class="link" @click="first = today.slice(0, 7)">回到本月</button>
        </div>
        <div class="grid">
          <span v-for="day in week" :key="day">{{ day }}</span>
          <button
            v-for="d in grid"
            :key="d.day"
            :aria-label="d.day + '，' + d.count + ' 条日程'"
            :aria-pressed="d.day === selected"
            :disabled="!d.count"
            :class="{
              other: d.outside,
              today: d.day === today,
              range: !selected && interval > 0 && d.day >= today && d.day <= until,
            }"
            :style="{ '--strength': d.weight }"
            @click="pick(d.day)"
          >
            <b>{{ d.label }}</b>
            <small>{{ d.count || '' }}</small>
          </button>
        </div>
        <div class="between foot">
          <small>本月 {{ num(inMonth, 0) }} 条</small>
          <small>底色越深，日程越多</small>
        </div>
        <button v-if="!inMonth && dates.length" class="link jump" @click="pick(dates[0])">
          前往首个有日程的日期 {{ dates[0] }}
          <ArrowUpRight />
        </button>
      </div>
      <div class="card notes">
        <h3>日程口径</h3>
        <p>预告按来源当地日期排列，日期可能调整。这里只列出已获取的项目，点击标题可查看来源。</p>
        <p v-if="market === 'cn'">
          解禁预告不代表股东实际减持。预计规模仅在与行情股本核对后列出，上市流通日以正式公告为准。
        </p>
        <p v-else-if="market === 'us'">美股财报与除息日含第三方预估，跨时区查看请核实美东日期和具体时刻。</p>
        <p v-else>港股董事会通知与权益安排仅覆盖部分公司，请查阅发行人原文确认。</p>
      </div>
    </aside>
    <article ref="panel" class="card sheet">
      <div class="between wrap bar">
        <div class="segment compact" role="group" aria-label="日程时间范围">
          <button
            v-for="[n, title] in timeRanges"
            :key="n"
            :aria-pressed="!selected && interval === n"
            :class="{ on: !selected && interval === n }"
            @click="windowOf(n)"
          >
            {{ title }}
          </button>
        </div>
        <small>共 {{ num(items.length, 0) }} 条 · {{ num(symbols, 0) }} 只股票</small>
      </div>
      <div v-if="selected || interval" class="between rangehead">
        <b>{{ selected || today + ' 至 ' + until }}</b>
        <button class="link" @click="windowOf(0)">清除日期</button>
      </div>
      <div class="empty" v-if="!items.length">
        {{ records.length ? '当前筛选没有匹配的日程' : '当前市场暂无已获取的预告' }}
        <button class="btn sm" v-if="records.length" @click="reset">清除筛选</button>
      </div>
      <template v-for="(e, i) in subset" :key="[e.day, e.title, e.symbol, e.source, i].join('|')">
        <div class="dayhead" v-if="i === 0 || subset[i - 1].day !== e.day">
          <b>{{ e.day }}</b>
          周{{ week[weekday(e.day)] }}
          <span v-if="e.day === today">今天</span>
          <small>{{ days.get(e.day) }} 条</small>
        </div>
        <div class="entry">
          <span :class="['tag', eventKind(e)]">
            <i />
            {{ kinds[eventKind(e)] }}
          </span>
          <button
            v-if="e.symbol"
            class="issuer"
            @click="openStock(market, e.symbol, 'news')"
            :title="e.name + ' · ' + e.symbol"
          >
            <b class="ellipsis">{{ e.name || e.symbol }}</b>
            <small>{{ e.symbol }}</small>
          </button>
          <div v-else class="issuer macro-name">市场动态</div>
          <div class="story">
            <a :href="safeLink(e.url)" rel="noopener noreferrer" target="_blank">
              {{ e.title }}
              <ArrowUpRight />
            </a>
            <small>
              {{ e.source }} · {{ zone(e) }}
              <template v-if="e.estimated">· 预估</template>
              <template v-if="e.shares">· 约 {{ num(e.shares, 0) }} 股</template>
              <template v-if="e.sector">· {{ e.sector }}</template>
            </small>
          </div>
        </div>
      </template>
      <Pager
        v-if="items.length"
        v-model:page="page"
        v-model:size="size"
        :count="count"
        :total="items.length"
      />
    </article>
  </section>
</template>
<style scoped>
.head,
.tools,
.topics {
  padding: 14px 20px;
}
.tools {
  padding-top: 0;
}
.tools select {
  max-width: 190px;
}
.query {
  display: flex;
  position: relative;
  min-width: 0;
  flex: 1 1 240px;
  max-width: 440px;
}
.query input {
  width: 100%;
  min-width: 0;
  padding-left: 36px;
}
.query .lucide {
  position: absolute;
  left: 12px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--sub);
  pointer-events: none;
}
.topics {
  padding-block: 0;
  border-top: 1px solid var(--line);
  display: flex;
  gap: clamp(14px, 2vw, 36px);
  overflow-x: auto;
  scrollbar-width: thin;
}
.topics button,
.tag {
  display: flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
  font-size: 13px;
}
.topics button {
  padding: 13px 0;
  color: var(--sub);
  border-bottom: 2px solid transparent;
}
.topics b {
  color: var(--ink);
  font-weight: 610;
}
.topics button:hover,
.topics button[aria-pressed='true'],
.topics button[aria-pressed='true'] b,
.issuer:hover b,
.story a:hover {
  color: var(--brand);
}
.topics button[aria-pressed='true'] {
  border-color: currentColor;
  font-weight: 610;
}
.earnings {
  --dot: var(--brand);
}
.unlock {
  --dot: var(--gold);
}
.macro {
  --dot: var(--blue);
}
.exDate {
  --dot: var(--muted);
}
i {
  background: var(--dot);
  height: 7px;
  width: 7px;
  display: inline-block;
  border-radius: 50%;
}
.calendar {
  display: grid;
  grid-template-columns: clamp(330px, 26vw, 408px) minmax(0, 1fr);
  gap: var(--space);
  align-items: start;
}
aside {
  display: grid;
  gap: var(--space);
  position: sticky;
  top: 10px;
}
.month,
.notes {
  padding: 18px;
}
.grid {
  margin: 18px 0 10px;
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  font-size: 12px;
}
.grid span {
  text-align: center;
  color: var(--sub);
  padding: 3px 0 7px;
}
.grid button {
  min-height: 48px;
  display: grid;
  place-content: center;
  gap: 2px;
  line-height: 16px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: color-mix(in srgb, var(--brand) var(--strength), var(--flat));
}
.grid button b {
  font-weight: 540;
  color: var(--ink);
  font-size: 13px;
}
.grid button small {
  font-weight: 630;
  min-height: 14px;
  font-size: 11px;
  color: var(--brand-strong);
}
.grid button.other {
  opacity: 0.68;
}
.grid button:disabled {
  opacity: 0.5;
}
.grid button.range {
  border-color: var(--brand-edge);
}
.grid button.today,
.grid button:hover:enabled {
  opacity: 1;
  border-color: var(--brand);
}
.grid button.today b {
  font-weight: 700;
  color: var(--brand);
}
.grid button[aria-pressed='true'] {
  background: var(--brand);
  opacity: 1;
}
.grid button[aria-pressed='true'] :is(b, small) {
  color: var(--surface);
}
.foot {
  margin-top: 12px;
}
.jump {
  margin-top: 10px;
}
.notes p {
  font-size: 12px;
  line-height: 1.8;
  margin: 7px 0 0;
  color: var(--sub);
}
.sheet {
  min-width: 0;
  overflow: hidden;
  scroll-margin-top: 16px;
}
.bar,
.rangehead {
  padding: 13px 18px;
}
.rangehead {
  background: var(--brand-faint);
  color: var(--brand);
  font-size: 13px;
}
.dayhead {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--sub);
  background: var(--soft);
  padding: 8px 18px;
}
.dayhead b {
  color: var(--ink);
  font-size: 13px;
}
.dayhead span {
  color: var(--brand);
}
.dayhead small {
  margin-left: auto;
}
.entry {
  display: grid;
  grid-template-columns: 94px minmax(98px, 19%) minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 13px 18px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.entry:hover {
  background: var(--hover);
}
.tag {
  font-size: 12px;
  color: var(--sub);
}
.issuer {
  text-align: left;
  min-width: 0;
}
.issuer b,
.story a {
  color: var(--ink);
}
.issuer b,
.entry small {
  display: block;
}
.story {
  overflow-wrap: anywhere;
}
.story .lucide {
  display: inline-block;
  width: 13px;
  height: 13px;
  color: var(--muted);
  vertical-align: middle;
}
.story small {
  margin-top: 4px;
  line-height: 1.5;
}
@media (min-width: 1180px) and (max-height: 780px) {
  aside {
    position: static;
  }
}
@media (max-width: 1179px) {
  .calendar {
    grid-template-columns: 1fr;
  }
  aside {
    position: static;
    grid-template-columns: minmax(326px, 1.15fr) 1fr;
    align-items: start;
  }
  .grid {
    gap: 2px;
    margin-top: 7px;
  }
  .grid button {
    min-height: 33px;
    display: flex;
    align-items: center;
    justify-content: space-around;
  }
  .grid button small:empty {
    display: none;
  }
}
@media (max-width: 730px) {
  .topics {
    flex-wrap: wrap;
    row-gap: 0;
  }
  .topics button {
    padding: 8px 0;
  }
  .grid button {
    display: grid;
    min-height: 40px;
    gap: 0;
  }
  .grid button small:empty {
    display: block;
  }
  .calendar,
  aside {
    grid-template-columns: minmax(0, 1fr);
  }
  .tools,
  .head,
  .topics,
  .entry,
  .dayhead,
  .month,
  .notes,
  .bar {
    padding-inline: 12px;
  }
  .entry {
    grid-template-columns: 95px minmax(0, 1fr);
    gap: 5px 9px;
  }
  .story {
    grid-column: 2;
    grid-row: 1/3;
  }
  .issuer,
  .tag {
    grid-column: 1;
  }
  .segment button {
    padding-inline: 7px;
  }
  .tools select {
    max-width: 135px;
  }
}
</style>
