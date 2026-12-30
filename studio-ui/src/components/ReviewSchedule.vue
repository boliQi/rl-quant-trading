<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import {
  ArrowRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Download,
  LoaderCircle,
  RefreshCw,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { home, message, time } from '../state'
import { csv } from '../data'
import { labels, markets, planDate } from '../format'
import type { Market, Horizon } from '../types'
import {
  calendarGrid,
  checklistRow,
  dayHeading,
  kinds,
  nextDate,
  states,
  tasks,
  weekdays,
  type FirstPlan,
  type ReviewSchedule,
  type Task,
} from '../reviewDates'

const props = defineProps<{ visible: boolean }>()
const emit = defineEmits<{ select: [batch: FirstPlan] }>()
const snapshot = shallowRef<ReviewSchedule>()
const versions = computed(() => markets.map((m) => home.value?.markets[m]?.id ?? 0).join('/'))
const loading = ref(false),
  error = ref(''),
  attempt = ref(0)
let dueAt = 0
const scope = ref<Market | 'all'>('all'),
  horizon = ref<Horizon | 'all'>('all')
const fundedOnly = ref(false)
const modes = { all: '全部节点', expiry: '只看到期', check: '待查资料' } as const
const mode = ref<keyof typeof modes>('all')
const selected = ref('')
const pick = (date: string) => {
  selected.value = date
}
const today = computed(() => snapshot.value?.created.slice(0, 10) || '')
const clock = computed(() => snapshot.value?.created.slice(11, 16) || '')
const skipped = computed(() => markets.reduce((n, m) => n + (snapshot.value?.skipped[m] ?? 0), 0))
const timeline = computed(() => (snapshot.value ? tasks(snapshot.value) : []))
const pool = computed(() =>
  timeline.value.filter(
    ({ batch: b, funded }) =>
      (scope.value === 'all' || b.market === scope.value) &&
      (horizon.value === 'all' || horizon.value === b.h) &&
      (!fundedOnly.value || funded > 0),
  ),
)
const filtered = computed(() =>
  pool.value.filter(
    (t) => mode.value === 'all' || (mode.value === 'expiry' ? t.check.kind === 'expiry' : t.needsCheck),
  ),
)
const byDate = computed(() => {
  const days = new Map<string, Task[]>()
  for (const t of filtered.value) {
    if (!days.has(t.date)) days.set(t.date, [])
    days.get(t.date)!.push(t)
  }
  return days
})
const allDates = computed(() => Array.from(byDate.value.keys()))
const months = computed(() => Array.from(new Set(allDates.value.map((d) => d.slice(0, 7)))))
const next = computed(() => nextDate(filtered.value, today.value))
const current = computed(() => (byDate.value.has(selected.value) ? selected.value : next.value))
const month = computed(() => current.value.slice(0, 7))
const monthLabel = computed(
  () => Number(month.value.slice(0, 4)) + ' 年 ' + Number(month.value.slice(5)) + ' 月',
)
const monthIndex = computed(() => months.value.indexOf(month.value))
const currentIndex = computed(() => allDates.value.indexOf(current.value))
const grid = computed(() => (month.value ? calendarGrid(month.value) : []))
const items = computed(() => byDate.value.get(current.value) || [])
const showAll = ref(false)
const pending = computed(() => items.value.filter((t) => t.needsCheck || t.check.state === 'scheduled'))
const splitDay = computed(
  () =>
    current.value === today.value && pending.value.length > 0 && pending.value.length < items.value.length,
)
const showing = computed(() => (!splitDay.value || showAll.value ? items.value : pending.value))
watch(
  [current, mode, scope, horizon, fundedOnly],
  () => {
    showAll.value = false
  },
  { flush: 'sync' },
)
const completed = computed(
  () => pool.value.filter((t) => t.check.kind === 'expiry' && t.check.state !== 'scheduled').length,
)
const count = (day: string) => byDate.value.get(day)?.length || 0
const marketDots = (day: string) =>
  markets.filter((m) => byDate.value.get(day)?.some((t) => t.batch.market === m))
const alertDay = (day: string) => byDate.value.get(day)?.some((t) => t.needsCheck)
const visibleBatches = computed(() => new Set(pool.value.map((t) => t.batch)).size)
const cautions = computed(() => pool.value.filter((t) => t.needsCheck).length)
const soon = computed(() => pool.value.find((t) => t.check.state === 'scheduled'))
const expiry = computed(() =>
  pool.value.find((t) => t.check.kind === 'expiry' && t.check.state === 'scheduled'),
)
const scheduleRoot = ref<HTMLElement>()
const focusDay = ref('')
const activeKey = ref('')
function changeMonth(inc: number) {
  const key = months.value[monthIndex.value + inc]
  const day = key && allDates.value.find((v) => v.startsWith(key))
  if (day) pick(day)
}
async function moveToDetails(target?: Task) {
  await nextTick()
  const root = scheduleRoot.value
  const anchor = target
    ? root?.querySelector<HTMLElement>('[data-task="' + target.key + '"]')?.closest('article')
    : null
  if (anchor) anchor.scrollIntoView({ block: 'nearest' })
  else if (window.innerWidth <= 875) root?.querySelector('.event-header')?.scrollIntoView({ block: 'start' })
}
function pickToday() {
  mode.value = 'all'
  selected.value = today.value
  showAll.value = true
  void moveToDetails()
}
function chooseDate(day: string) {
  pick(day)
  void moveToDetails()
}
function setMode(key: keyof typeof modes, target?: Task) {
  mode.value = key
  selected.value = target?.date || ''
  showAll.value = false
  if (target) void moveToDetails(target)
}
function openTask(t: Task) {
  activeKey.value = t.key
  focusDay.value = current.value
  emit('select', t.batch)
}
function reset() {
  mode.value = 'all'
  scope.value = 'all'
  horizon.value = 'all'
  fundedOnly.value = false
  selected.value = ''
}
function save() {
  if (!filtered.value.length) return
  csv(
    '三地首版复核日历-' + today.value,
    [
      '北京时间',
      '市场',
      '交易所当地日期',
      '周期交易日',
      '首版信号日',
      '开盘日',
      '到期日',
      '节点',
      '交易日序号',
      '资料状态',
      '候选数',
      '拟模拟数',
      '可核价数',
      '可对照指数数',
      '当时名单',
      '待核原因',
    ],
    filtered.value.map(checklistRow),
  )
}
watch([scope, horizon, fundedOnly], () => {
  selected.value = ''
})
watch(
  [versions, () => props.visible, attempt],
  async ([v, shown], _, clean) => {
    if (!shown) return
    const ac = new AbortController()
    clean(() => ac.abort())
    const present = snapshot.value
    const changed = present && markets.some((m) => present.versions[m] !== home.value?.markets[m]?.id)
    if (changed) snapshot.value = undefined
    error.value = ''
    loading.value = true
    const started = Date.now()
    try {
      const result = await api.reviewCalendar(ac.signal)
      if (ac.signal.aborted) return
      if (markets.map((m) => result.versions[m]).join('/') !== v)
        throw new Error('行情版本已变化，请稍后重新读取日历')
      dueAt = started + Math.max(1000, Date.parse(result.nextChange) - Date.parse(result.created))
      snapshot.value = result
      if (activeKey.value) {
        const key = activeKey.value
        activeKey.value = ''
        await nextTick()
        if (focusDay.value === current.value && !ac.signal.aborted) {
          const button = scheduleRoot.value?.querySelector<HTMLButtonElement>('[data-task="' + key + '"]')
          button?.focus({ preventScroll: true })
          button?.scrollIntoView({ block: 'nearest' })
        }
      }
    } catch (e) {
      if (!ac.signal.aborted) {
        snapshot.value = undefined
        error.value = message(e)
      }
    } finally {
      if (!ac.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
watch(time, () => {
  if (props.visible && snapshot.value && !loading.value && Date.now() >= dueAt) attempt.value++
})
</script>

<template>
  <section ref="scheduleRoot" class="review-dates card" aria-label="三地首版复核日历" :aria-busy="loading">
    <header class="date-top between wrap">
      <div>
        <h2 class="title-icon">
          <CalendarDays />
          复核日历
        </h2>
        <small v-if="snapshot">系统首版 · 北京时间 {{ today }} {{ clock }} 读取</small>
      </div>
      <div class="rows">
        <button class="btn sm" aria-label="重新读取日历" :disabled="loading" @click="attempt++">
          <RefreshCw :class="{ spin: loading }" />
          刷新
        </button>
        <button class="btn sm" :disabled="loading || !filtered.length" @click="save">
          <Download />
          导出日程
        </button>
      </div>
    </header>
    <div v-if="error" class="empty">
      {{ error }}
      <button class="btn" @click="attempt++">重试</button>
    </div>
    <div v-else-if="loading && !snapshot" class="empty">
      <LoaderCircle class="spin" />
      正在读取首版记录
    </div>
    <template v-else-if="snapshot">
      <p v-if="skipped" class="hint caution">
        <TriangleAlert />
        {{ skipped }} 批记录的日期、候选或行情有异常，已从日历中排除。请在「系统首版跟踪」核对。
      </p>
      <div v-if="!snapshot.batches.length" class="empty no-history">
        <CalendarDays />
        <h3>目前没有可排入日历的首版计划</h3>
        <p>计划在开盘前首次发布后，会按交易所日历列出开盘、复核和到期时间。</p>
      </div>
      <template v-else>
        <div class="date-filters">
          <div class="segment" role="group" aria-label="日历市场">
            <button :class="{ on: scope === 'all' }" :aria-pressed="scope === 'all'" @click="scope = 'all'">
              全部市场
            </button>
            <button
              v-for="m in markets"
              :key="m"
              :class="{ on: scope === m }"
              :aria-pressed="scope === m"
              @click="scope = m"
            >
              {{ labels[m] }}
            </button>
          </div>
          <div class="segment" role="group" aria-label="日历周期">
            <button
              :class="{ on: horizon === 'all' }"
              :aria-pressed="horizon === 'all'"
              @click="horizon = 'all'"
            >
              双周期
            </button>
            <button :class="{ on: horizon === '5' }" :aria-pressed="horizon === '5'" @click="horizon = '5'">
              5 日
            </button>
            <button
              :class="{ on: horizon === '63' }"
              :aria-pressed="horizon === '63'"
              @click="horizon = '63'"
            >
              63 日
            </button>
          </div>
          <label class="funded-only">
            <input type="checkbox" v-model="fundedOnly" />
            仅有模拟名额
          </label>
        </div>
        <div class="quick-dates">
          <div class="quick-count">
            <span>首版计划</span>
            <strong>
              {{ visibleBatches }}
              <small>批</small>
            </strong>
            <small>{{ completed }} 批已到期</small>
          </div>
          <button :disabled="!soon" @click="setMode('all', soon)">
            <span>
              <Clock3 />
              下一项
            </span>
            <strong v-if="soon">{{ planDate(soon.date, today) }} {{ soon.check.at.slice(11, 16) }}</strong>
            <strong v-else>—</strong>
            <small v-if="soon">{{ labels[soon.batch.market] }} · {{ kinds[soon.check.kind] }}</small>
          </button>
          <button :disabled="!expiry" @click="setMode('expiry', expiry)">
            <span>下次到期</span>
            <strong>{{ expiry ? planDate(expiry.date, today) : '—' }}</strong>
            <small v-if="expiry">{{ labels[expiry.batch.market] }} · {{ expiry.batch.h }} 日</small>
          </button>
          <button
            class="quick-issues"
            :class="{ caution: cautions }"
            :disabled="!cautions"
            @click="setMode('check')"
          >
            <span>资料待查</span>
            <strong>
              {{ cautions }}
              <small>项</small>
            </strong>
            <small v-if="cautions">
              查看缺口
              <ArrowRight />
            </small>
          </button>
        </div>
        <div class="date-tabs" role="group" aria-label="日程类型">
          <button v-for="(label, key) in modes" :key="key" :aria-pressed="mode === key" @click="setMode(key)">
            {{ label }}
          </button>
          <small>筛选后 {{ filtered.length }} 项</small>
        </div>
        <div v-if="filtered.length" class="date-grid">
          <div class="calendar-month">
            <header>
              <button aria-label="上一个有日程的月份" :disabled="monthIndex <= 0" @click="changeMonth(-1)">
                <ChevronLeft />
              </button>
              <strong>{{ monthLabel }}</strong>
              <button
                aria-label="下一个有日程的月份"
                :disabled="monthIndex === months.length - 1"
                @click="changeMonth(1)"
              >
                <ChevronRight />
              </button>
            </header>
            <div class="month-grid">
              <small v-for="w in weekdays" :key="w">{{ w }}</small>
              <template v-for="(day, i) in grid" :key="day || 'pad' + i">
                <button
                  v-if="day"
                  :disabled="!count(day)"
                  :aria-label="day + ' ' + count(day) + ' 项'"
                  :aria-pressed="day === current"
                  :class="{ now: day === today, chosen: day === current }"
                  @click="chooseDate(day)"
                >
                  {{ Number(day.slice(-2)) }}
                  <span class="market-dots"><i v-for="m in marketDots(day)" :key="m" :class="m"></i></span>
                  <i v-if="alertDay(day)" class="needs" aria-label="资料待查"></i>
                </button>
                <span v-else></span>
              </template>
            </div>
            <div class="month-legend">
              <span v-for="m in markets" :key="m">
                <i :class="m"></i>
                {{ labels[m] }}
              </span>
              <span v-if="cautions">
                <i class="notice"></i>
                待查
              </span>
            </div>
            <button class="today-jump" v-if="pool.some((t) => t.date === today)" @click="pickToday">
              查看今天 · {{ pool.filter((t) => t.date === today).length }} 项
            </button>
            <button class="today-jump" v-else-if="soon" @click="setMode('all', soon)">定位下一项</button>
          </div>
          <div class="event-pane">
            <header class="event-header">
              <div>
                <h3>
                  {{ dayHeading(current) }}
                  <small v-if="current === today">今天</small>
                </h3>
                <small>北京时间 · {{ items.length }} 项</small>
                <button v-if="splitDay" class="earlier" :aria-expanded="showAll" @click="showAll = !showAll">
                  {{ showAll ? '仅看待查和后续' : '展开其余 ' + (items.length - pending.length) + ' 项' }}
                </button>
              </div>
              <div class="date-nav">
                <button
                  :disabled="currentIndex <= 0"
                  aria-label="上一个日程日"
                  @click="pick(allDates[currentIndex - 1])"
                >
                  <ChevronLeft />
                </button>
                <button
                  :disabled="currentIndex === allDates.length - 1"
                  aria-label="下一个日程日"
                  @click="pick(allDates[currentIndex + 1])"
                >
                  <ChevronRight />
                </button>
              </div>
            </header>
            <article
              v-for="t in showing"
              :key="t.key"
              class="date-event"
              :class="{ alert: t.needsCheck, next: soon?.key === t.key }"
            >
              <div class="event-when">
                <time :datetime="t.check.at">{{ t.check.at.slice(11, 16) }}</time>
                <span :class="['venue', t.batch.market]">{{ labels[t.batch.market] }}</span>
              </div>
              <div class="event-detail">
                <div class="event-name">
                  <b>{{ t.batch.h }} 日 · {{ kinds[t.check.kind] }}</b>
                  <span class="phase" :class="{ done: t.check.state === 'ready' }">
                    {{ states[t.check.state] }}
                  </span>
                </div>
                <div class="event-meta">
                  <span>首版 {{ planDate(t.batch.day, today) }}</span>
                  <span>第 {{ t.check.step }} 个交易日</span>
                  <span>
                    {{
                      t.funded ? '拟模拟 ' + t.funded + ' 只' : t.batch.picks.length ? '全部观察' : '无候选'
                    }}
                  </span>
                </div>
                <div class="local" v-if="t.date !== t.check.day">交易所当地 {{ t.check.day }}</div>
                <div class="event-names" v-if="t.batch.picks.length">
                  {{ t.batch.picks.map((p) => p.name || p.symbol).join('、') }}
                </div>
                <div class="event-evidence" v-if="t.check.priced != null">
                  候选可核价 {{ t.check.priced }} / {{ t.batch.picks.length }} · 可比指数
                  {{ t.check.matched }} / {{ t.batch.picks.length }}
                </div>
                <div class="issue" v-for="issue in t.check.issues" :key="issue.symbol">
                  {{ issue.symbol }} · {{ issue.reason }}
                </div>
                <div v-if="t.check.state === 'waiting' || t.check.state === 'provisional'" class="issue">
                  请在电脑上更新并核定 {{ t.check.day }} 收盘行情。
                </div>
              </div>
              <button
                :data-task="t.key"
                class="inspect"
                :aria-label="
                  labels[t.batch.market] + ' ' + t.batch.h + ' 日 ' + t.batch.day + ' 首版逐日复盘'
                "
                @click="openTask(t)"
              >
                逐日复盘
                <ArrowRight />
              </button>
            </article>
          </div>
        </div>
        <div v-else class="empty no-history">
          <h3>{{ mode === 'check' && pool.length ? '当前筛选没有已到点的待查事项' : '当前筛选没有日程' }}</h3>
          <button class="btn sm" @click="reset">查看全部日程</button>
        </div>
      </template>
      <div class="date-foot">
        <p>
          仅列开盘前实际发布的系统首版。保留
          {{ snapshot.since }} 起的节点，含未来安排，按北京时间排列。首版日期和交易日按交易所当地日历。
        </p>
        <p>
          收盘后 45
          分钟复核，半日市另算。资料齐备只说明该节点的候选和指数可核价。模拟名额不代表成交，观察项不占资金。点击「逐日复盘」可查看整批记录。
        </p>
      </div>
    </template>
  </section>
</template>

<style scoped>
.review-dates {
  padding: 20px var(--pad) 16px;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
.date-top {
  gap: 12px;
}
.date-top h2 {
  margin-bottom: 5px;
}
.date-top small,
.event-header small,
.date-foot,
.date-tabs small,
.quick-dates small {
  font-size: 12px;
  color: var(--sub);
}
.date-filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 17px 0 13px;
}
.funded-only {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sub);
  font-size: 13px;
  cursor: pointer;
}
.quick-dates {
  border: 1px solid var(--edge);
  background: var(--flat);
  display: grid;
  grid-template-columns: 0.74fr 1.45fr 1.25fr 0.9fr;
  gap: 1px;
  border-radius: 11px;
  overflow: hidden;
}
.quick-dates > * {
  display: flex;
  flex-direction: column;
  text-align: left;
  gap: 3px;
  align-items: flex-start;
  padding: 13px 16px;
  min-width: 0;
  position: relative;
}
.quick-dates > :not(:first-child):before {
  content: '';
  width: 1px;
  position: absolute;
  top: 15px;
  bottom: 15px;
  left: 0;
  background: var(--edge);
}
.quick-dates button:not(:disabled):hover {
  background: var(--brand-faint);
}
.quick-dates button:disabled {
  opacity: 1;
}
.quick-dates > * > span,
.quick-dates button > small {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--sub);
}
.quick-dates .lucide {
  width: 14px;
  height: 14px;
}
.quick-dates strong {
  font-size: clamp(16px, 1.4vw, 21px);
  color: var(--ink);
  line-height: 1.45;
  white-space: nowrap;
}
.quick-dates strong small {
  font-weight: 500;
}
.quick-dates button:not(:disabled) strong {
  color: var(--brand-strong);
}
.quick-dates .quick-issues.caution,
.quick-issues.caution strong,
.quick-issues.caution small {
  color: var(--gold) !important;
}
.date-tabs {
  display: flex;
  gap: 20px;
  border-bottom: 1px solid var(--edge);
  align-items: center;
  margin: 5px 0 18px;
}
.date-tabs button {
  padding: 12px 0 10px;
  border-bottom: 2px solid transparent;
  font-size: 14px;
  color: var(--sub);
}
.date-tabs button[aria-pressed='true'] {
  color: var(--brand);
  border-bottom-color: currentColor;
  font-weight: 650;
}
.date-tabs small {
  margin-left: auto;
}
.date-grid {
  display: grid;
  grid-template-columns: minmax(272px, 33%) minmax(0, 1fr);
  gap: clamp(18px, 2.4vw, 36px);
  align-items: start;
}
.calendar-month {
  border: 1px solid var(--edge);
  border-radius: 12px;
  padding: 10px;
  position: sticky;
  top: 12px;
}
.calendar-month header,
.event-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.calendar-month header strong {
  font-size: 15px;
  color: var(--ink);
}
.calendar-month header button,
.date-nav button {
  display: grid;
  place-items: center;
  border-radius: 7px;
  width: 34px;
  height: 34px;
  color: var(--sub);
}
.date-nav {
  display: flex;
  gap: 6px;
}
.date-nav button {
  border: 1px solid var(--edge);
}
.calendar-month header button:not(:disabled):hover,
.date-nav button:not(:disabled):hover {
  color: var(--brand);
  background: var(--brand-bg);
}
.calendar-month header button:disabled,
.date-nav button:disabled {
  opacity: 0.4;
}
.month-grid {
  margin-top: 10px;
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 3px;
}
.month-grid small {
  display: grid;
  place-items: center;
  color: var(--sub);
  height: 22px;
  font-size: 12px;
}
.month-grid button {
  height: clamp(42px, 3.6vw, 54px);
  display: flex;
  justify-content: center;
  align-items: center;
  flex-direction: column;
  gap: 5px;
  position: relative;
  color: var(--ink);
  background: var(--soft);
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
}
.month-grid button:disabled {
  opacity: 1;
  background: none;
  color: var(--muted);
  font-weight: 400;
}
.month-grid button.now {
  box-shadow: inset 0 0 0 1px var(--brand);
}
.month-grid button:not(:disabled):hover {
  background: var(--brand-bg);
}
.month-grid button.chosen,
.month-grid button.chosen:hover {
  background: var(--brand);
  color: var(--surface);
}
.market-dots,
.month-legend,
.month-legend span {
  display: flex;
  align-items: center;
  justify-content: center;
}
.market-dots {
  height: 5px;
  gap: 3px;
}
.month-legend {
  margin-top: 11px;
  gap: 13px;
  flex-wrap: wrap;
  color: var(--sub);
  font-size: 12px;
}
.month-legend span {
  gap: 5px;
}
.month-legend i,
.month-grid i {
  width: 5px;
  height: 5px;
  display: inline-block;
  border-radius: 50%;
  background: currentColor;
}
.cn {
  color: var(--brand);
}
.hk {
  color: var(--blue);
}
.us {
  color: #9066cc;
}
:global(.dark) .us {
  color: #c1a0f3;
}
.chosen .market-dots i {
  color: var(--surface);
}
.month-grid i.needs,
.month-legend i.notice {
  color: var(--gold);
  width: 7px;
  height: 7px;
}
.month-grid i.needs {
  position: absolute;
  top: 4px;
  right: 4px;
}
.month-grid button.chosen i.needs {
  color: #ffd88f;
}
.today-jump {
  margin-top: 14px;
  display: block;
  width: 100%;
  height: 34px;
  color: var(--brand);
  background: var(--brand-faint);
  border-radius: 7px;
  font-size: 13px;
}
.event-header {
  min-height: 48px;
  margin-bottom: 5px;
  gap: 8px;
}
.event-header h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 17px;
  color: var(--ink);
  margin-bottom: 3px;
}
.event-header h3 small {
  font-weight: 500;
  color: var(--brand);
  background: var(--brand-bg);
  padding: 2px 6px;
  border-radius: 5px;
}
.date-event {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) auto;
  align-items: start;
  gap: 12px;
  padding: 15px 0;
  border-top: 1px solid var(--line);
}
.event-when {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: flex-start;
}
.event-when time {
  font-weight: 650;
  font-size: 16px;
  color: var(--ink);
}
.venue {
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.venue:before {
  content: '';
  height: 6px;
  width: 6px;
  border-radius: 50%;
  background: currentColor;
}
.event-detail {
  display: grid;
  gap: 5px;
  min-width: 0;
  font-size: 13px;
  color: var(--sub);
}
.event-name,
.event-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 10px;
}
.event-name b {
  font-size: 14px;
  color: var(--ink);
}
.phase {
  font-size: 12px;
  border-radius: 5px;
  padding: 2px 6px;
  background: var(--soft);
  color: var(--sub);
}
.phase.done {
  background: var(--brand-bg);
  color: var(--brand);
}
.alert .phase {
  background: var(--gold-bg);
  color: var(--gold);
}
.event-meta,
.event-evidence,
.local {
  font-size: 12px;
  line-height: 1.5;
}
.event-names {
  line-height: 1.55;
  color: var(--text);
  overflow-wrap: anywhere;
}
.local {
  color: var(--blue);
}
.issue {
  color: var(--gold);
  font-size: 12px;
}
.inspect {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--brand);
  white-space: nowrap;
  font-size: 13px;
  padding: 4px 0;
}
.inspect .lucide {
  width: 14px;
  height: 14px;
}
.inspect:hover {
  text-decoration: underline;
}
.date-foot {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--edge);
  line-height: 1.7;
}
.date-foot p {
  margin: 0;
}
.no-history {
  margin: 18px 0;
}
.no-history h3 {
  color: var(--ink);
}
.earlier {
  font-size: 12px;
  color: var(--brand);
  margin-left: 8px;
}
.date-event.next time {
  color: var(--brand-strong);
}
@media (min-width: 876px) {
  .date-top > div:first-child {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .date-top h2 {
    margin: 0;
  }
}
@media (min-width: 876px) and (max-height: 800px) {
  .review-dates {
    padding-top: 13px;
  }
  .date-filters {
    margin: 9px 0;
  }
  .quick-dates > * {
    padding-block: 8px;
    gap: 1px;
  }
  .date-tabs {
    margin: 0 0 10px;
  }
  .calendar-month {
    padding: 7px;
  }
  .month-grid {
    margin-top: 4px;
    gap: 2px;
  }
  .month-grid button {
    height: 35px;
  }
  .date-event {
    padding: 11px 0;
  }
  .month-legend {
    margin-top: 7px;
  }
}
@media (min-width: 1440px) {
  .month-grid button {
    height: 56px;
  }
  .calendar-month {
    padding: 17px;
  }
}
@media (max-width: 1120px) {
  .date-event {
    grid-template-columns: 55px minmax(0, 1fr);
    gap: 6px;
  }
  .inspect {
    grid-column: 2;
    justify-self: start;
  }
  .quick-dates > * {
    padding: 11px;
  }
  .date-grid {
    grid-template-columns: 264px minmax(0, 1fr);
    gap: 17px;
  }
}
@media (max-width: 875px) {
  .date-grid {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .calendar-month {
    position: static;
    width: 100%;
    padding: 9px;
  }
  .event-pane {
    width: 100%;
  }
  .quick-dates {
    grid-template-columns: 1fr 1fr;
  }
  .quick-dates > :nth-child(n + 3) {
    border-top: 1px solid var(--edge);
  }
  .quick-dates > :nth-child(3):before {
    display: none;
  }
  .date-top .rows {
    gap: 5px;
  }
  .funded-only {
    margin: 0;
  }
  .month-grid {
    margin-top: 2px;
  }
  .month-grid button {
    height: 38px;
  }
  .date-tabs {
    gap: 14px;
    margin-bottom: 12px;
  }
}
@media (max-width: 580px) {
  .review-dates {
    padding: 14px;
  }
  .date-top .rows {
    width: 100%;
  }
  .date-top .rows button {
    flex: 1;
    justify-content: center;
  }
  .date-filters {
    gap: 7px;
    margin: 12px 0;
  }
  .date-filters .segment {
    width: 100%;
  }
  .date-filters .segment button {
    flex: 1;
    padding: 7px 3px;
    font-size: 12px;
  }
  .funded-only {
    padding: 4px 0;
  }
  .date-tabs {
    gap: 16px;
  }
  .date-tabs button {
    font-size: 13px;
  }
  .date-tabs small {
    display: none;
  }
  .quick-dates > * {
    padding: 10px;
  }
  .quick-dates strong {
    font-size: 15px;
  }
  .month-legend {
    gap: 11px;
  }
  .date-event {
    gap: 8px;
    grid-template-columns: 51px minmax(0, 1fr);
  }
  .inspect {
    min-height: 32px;
  }
  .event-meta {
    gap: 3px 7px;
  }
  .event-name b {
    font-size: 13px;
  }
  .event-when time {
    font-size: 14px;
  }
  .event-header h3 {
    font-size: 15px;
  }
  .date-nav button {
    width: 32px;
    height: 32px;
  }
}
@media (max-width: 385px) {
  .review-dates {
    padding: 10px;
  }
  .quick-dates > * {
    padding: 9px 6px;
  }
  .quick-dates strong {
    font-size: 13px;
  }
  .calendar-month {
    padding: 5px;
  }
  .month-grid {
    gap: 2px;
  }
  .month-grid button {
    font-size: 13px;
  }
  .date-tabs {
    gap: 12px;
  }
}
</style>
