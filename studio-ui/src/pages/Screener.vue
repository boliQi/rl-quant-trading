<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { gapKeys, gapLabels, gapHints } from '../historyChecks'
import {
  Search,
  TextSearch,
  SlidersHorizontal,
  Download,
  ArrowUpDown,
  ArrowDown,
  ArrowUp,
  RefreshCcw,
  LoaderCircle,
  ScanSearch,
  ShieldCheck,
  ChevronRight,
  BookmarkPlus,
  Trash2,
  X,
} from '@lucide/vue'
import { choices, compareStock } from '../compare'
import { Columns3, Star } from '@lucide/vue'
import WatchImport from '../components/WatchImport.vue'
import PatternFilter from '../components/PatternFilter.vue'
import EligibilityPanel from '../components/EligibilityPanel.vue'
import SentenceFilter from '../components/SentenceFilter.vue'
import { parseConditions, applyConditions } from '../conditions'
import { gateMetric } from '../eligibility'
import { applyPatterns, describePatterns } from '../patterns'
import { api } from '../api'
import { csv, paginate, resource, sortValue } from '../data'
import {
  active,
  market,
  openStock,
  sectorLink,
  catalogLink,
  isWatched,
  horizon,
  go,
  change,
  notify,
} from '../state'
import { num, amount, price, pct, tone, shortDate } from '../format'
import type { Stock, FilterCriteria, SortField as Field } from '../types'
import WatchButton from '../components/WatchButton.vue'
import Pager from '../components/Pager.vue'

const HorizonBoard = defineAsyncComponent(() => import('../components/HorizonBoard.vue'))
const RankChanges = defineAsyncComponent(() => import('../components/RankChanges.vue'))
const shifts = computed(() => view.value === '排名变化')
const periods = computed(() => view.value === '周期对照' || shifts.value)
const fromPlans = ref(false)
const filtersOpen = ref(false)
const comparisonReset = ref(0)
const compactFilters = computed(() => periods.value && !filtersOpen.value)
const fieldNames: Record<Field, string> = {
  volRatio: '量能倍数',
  amplitude: '振幅',
  streak: '连涨跌天数',
  gap5: '距 MA5',
  gap20: '距 MA20',
  gap60: '距 MA60',
  price: '收盘价',
  change: '当日涨跌',
  cap: '市值',
  amount: '成交额',
  pe: '市盈率',
  roe: 'ROE',
  profitYoY: '净利同比',
  salesYoY: '营收同比',
  short: '短期分',
  long: '长期分',
  r5: '5 日涨跌',
  r20: '20 日涨跌',
  r63: '63 日涨跌',
  vol: '年化波动',
  dd: '距 63 日高',
  historyStart: '首个交易日',
  historyEnd: '末个交易日',
  historyDays: '有效日数',
  amount20: '20日成交中位',
  r1y: '近1年',
  r3y: '3年年化',
  r5y: '5年年化',
  dd1y: '1年最大回撤',
}
const { value: book, error, loading, retry } = resource(api.stocks)
const sentence = ref('')
const showSentence = ref(false)
const conditions = computed(() => parseConditions(sentence.value, market.value))
const group = ref(''),
  industry = ref(''),
  query = ref(''),
  scope = ref('rated'),
  view = ref('总览')
const depth = ref(''),
  exclusion = ref('')
const historical = computed(() => view.value === '历史覆盖')
const technical = computed(() => view.value === '技术选股')
const chartRules = ref(''),
  anyPattern = ref(false)
const reasons = computed(() =>
  Object.entries(active.value.coverage.excluded || {}).sort((a, b) => b[1] - a[1]),
)
const depthOptions = [
  ['short', '不足 126 日'],
  ['126', '至少 126 日'],
  ['252', '至少 252 日'],
  ['756', '至少 756 日'],
  ['1260', '至少 1,260 日'],
  ['2520', '至少 2,520 日'],
  ['old', '2000 年前有记录'],
  ['empty', '暂无可核对日线'],
  ['gaps', '当期日线待补'],
  ...gapKeys.map((key) => [key, gapLabels[key]]),
]
const showReasons = computed(() => ['unrated', 'traded', 'all'].includes(scope.value))
const gate = computed(() => gateMetric(exclusion.value, active.value))
function chooseReason(value: string) {
  exclusion.value = value
  const metric = gate.value?.field
  if (!metric) return
  showView('历史覆盖')
  sort.value = metric
  direction.value = true
}
function inWindow(row: Stock) {
  const n = row.historyDays || 0
  if (depth.value === 'gaps') return !!row.historyGap
  if (depth.value.startsWith('gap')) return row.historyGap === depth.value
  if (depth.value === 'empty') return !n
  if (depth.value === 'short') return n > 0 && n < 126
  if (depth.value === 'old') return !!row.historyStart && row.historyStart < 20000101
  return n >= Number(depth.value)
}
function showView(next: string) {
  fromPlans.value = false
  if (next !== view.value) filtersOpen.value = false
  view.value = next
  if (technical.value) {
    sort.value = 'volRatio'
    direction.value = true
  } else if (historical.value) {
    sort.value = 'historyDays'
    direction.value = true
  } else if (!fields.value.includes(sort.value)) {
    sort.value = horizon.value === '5' ? 'short' : 'long'
    direction.value = true
  }
}
function chooseScope(next: string) {
  scope.value = next
  exclusion.value = ''
  if (next === 'unrated') showView('历史覆盖')
}
function historyDate(x: number | null | undefined) {
  return x ? String(x).replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3') : '—'
}
const matter = ref(''),
  upcoming = ref(''),
  wireOnly = ref(false),
  newsScope = ref(''),
  schedule = ref<'' | 'exDate' | 'reportDate' | 'unlockDate'>('')
function newsState(row: Stock) {
  if (row.newsIncomplete) return row.newsChecked ? '来源不全' : '来源不可用'
  if (row.newsCount) return '已匹配'
  return row.newsChecked ? '已查无匹配' : '尚未查询'
}
function dateHint(row: Stock) {
  if (schedule.value) return row[schedule.value]
  if (row.appointment && row.daysAhead != null) return { day: row.appointment, days: row.daysAhead }
}
const subjects = computed(() =>
  [...new Set((book.value?.items || []).flatMap((x) => x.filingTopics ?? []))].sort(),
)
const extra = ref(false),
  check = ref(false),
  watched = ref(false),
  profit = ref(false),
  clear = ref(false)
const minScore = ref<number | ''>(''),
  minCap = ref<number | ''>(''),
  maxPE = ref<number | ''>(''),
  maxVol = ref<number | ''>('')
const direction = ref(true),
  sort = ref<Field>(horizon.value === '5' ? 'short' : 'long'),
  table = ref<HTMLElement>()
const refs = {
  sentence,
  chartRules,
  anyPattern,
  depth,
  exclusion,
  group,
  industry,
  query,
  scope,
  view,
  matter,
  upcoming,
  wireOnly,
  newsScope,
  schedule,
  check,
  watched,
  profit,
  clear,
  minScore,
  minCap,
  maxPE,
  maxVol,
  direction,
  sort,
}
const snapshot = computed<FilterCriteria>(() => {
  const out = {} as FilterCriteria
  for (const [key, item] of Object.entries(refs)) Object.assign(out, { [key]: item.value })
  return out
})
const presets = computed(() => active.value.filters || [])
const saving = ref(false),
  editing = ref(false),
  presetName = ref('')
const preferredName = ref('')
const chosen = computed(() => {
  const equal = presets.value.filter((x) =>
    Object.entries(snapshot.value).every(([k, v]) => x.criteria[k as keyof FilterCriteria] === v),
  )
  return equal.find((x) => x.name === preferredName.value) || equal[0]
})
function restore(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const item = presets.value.find((x) => x.name === value)
  if (!item) return
  fromPlans.value = false
  comparisonReset.value++
  filtersOpen.value = true
  for (const [k, field] of Object.entries(refs)) field.value = item.criteria[k as keyof FilterCriteria]
  showSentence.value = !!sentence.value
  extra.value = criteria.value > 0
  editing.value = false
  presetName.value = item.name
  preferredName.value = item.name
  if (
    (group.value && !groups.value.includes(group.value)) ||
    (industry.value && !active.value.sectors.includes(industry.value)) ||
    (matter.value && matter.value !== 'any' && !subjects.value.includes(matter.value))
  )
    notify('当前名录缺少方案中的分类，请展开筛选核对', 'error')
}
async function persist(remove = false) {
  if (saving.value || (!remove && conditions.value.error)) return
  const name = remove ? chosen.value?.name : presetName.value.trim()
  if (!name) return
  const old = presets.value.find((x) => x.name === name)
  if (old && !window.confirm((remove ? '移除' : '覆盖') + '本市场的筛选方案「' + name + '」？')) return
  saving.value = true
  const m = market.value
  try {
    const ok = await change(
      'filter_preset',
      {
        market: m,
        name,
        version: old?.version || '',
        op: remove ? 'remove' : 'save',
        criteria: snapshot.value,
      },
      remove ? '已移除筛选方案' : '已在当前市场保存筛选方案',
    )
    if (ok && m === market.value) {
      editing.value = false
      presetName.value = remove ? '' : name
      preferredName.value = presetName.value
    }
  } finally {
    saving.value = false
  }
}
const fields = computed<Field[]>(() => {
  if (technical.value) return ['price', 'change', 'volRatio', 'streak', 'amplitude', 'gap5', 'gap20', 'gap60']
  if (historical.value) {
    const measure = gate.value?.field
    const section: Field[] = [
      'historyStart',
      'historyEnd',
      'historyDays',
      'r1y',
      'r3y',
      'r5y',
      'dd1y',
      'amount20',
    ]
    return measure ? [measure, ...section.filter((k) => k !== measure).slice(0, 7)] : section
  }
  const main: Field[] = ['price', 'change', 'short', 'long']
  if (view.value === '基本面') return [...main, 'pe', 'roe', 'profitYoY', 'salesYoY', 'cap']
  if (view.value === '趋势风险') return [...main, 'r5', 'r20', 'r63', 'vol', 'dd']
  return [...main, 'r5', 'r63', 'amount', 'cap']
})
watch(fields, (available) => {
  if (historical.value && !available.includes(sort.value)) {
    sort.value = 'historyDays'
    direction.value = true
  }
})
const scopes = computed(() => [
  { id: 'rated', t: '已评分', n: active.value.coverage.rated },
  { id: 'core', t: '核心范围', n: active.value.coverage.rated - (active.value.coverage.extended || 0) },
  { id: 'extended', t: '扩展观察', n: active.value.coverage.extended || 0 },
  { id: 'unrated', t: '未评分', n: active.value.coverage.listings - active.value.coverage.rated },
  { id: 'traded', t: '有效成交', n: active.value.coverage.traded },
  { id: 'all', t: '全部名录', n: active.value.coverage.listings },
])
const groups = computed(() => [...new Set((book.value?.items || []).map((x) => x.group))].sort())
const criteria = computed(
  () =>
    [
      matter.value,
      wireOnly.value,
      newsScope.value,
      upcoming.value,
      schedule.value,
      check.value,
      watched.value,
      profit.value,
      clear.value,
      minScore.value !== '',
      minCap.value !== '',
      maxPE.value !== '',
      maxVol.value !== '',
    ].filter(Boolean).length,
)
const clean = (s: string) => s.toLowerCase().replace(/[\s.\-_]/g, '')
const scopeRows = computed(() => {
  const key = clean(query.value)
  const day = active.value.asOf
  const list = (book.value?.items || []).filter((row) => {
    if (scope.value === 'rated' && row.short == null) return false
    if (scope.value === 'unrated' && row.short != null) return false
    if (depth.value && !inWindow(row)) return false
    if (scope.value === 'core' && (row.short == null || row.extended)) return false
    if (scope.value === 'extended' && !row.extended) return false
    if (scope.value === 'traded' && (row.date !== day || !row.amount || row.change === null)) return false
    if (group.value && row.group !== group.value) return false
    if (industry.value && row.sector !== industry.value) return false
    if (key && !clean(row.name + row.symbol + row.search).includes(key)) return false
    if (wireOnly.value && !row.wireCount) return false
    if (newsScope.value === 'matched' && !row.newsCount) return false
    if (newsScope.value === 'clear' && (!row.newsChecked || row.newsIncomplete || !row.newsCount))
      return false
    if (newsScope.value === 'empty' && (!row.newsChecked || row.newsIncomplete || row.newsCount)) return false
    if (newsScope.value === 'unchecked' && (row.newsChecked || row.newsIncomplete)) return false
    if (newsScope.value === 'partial' && !row.newsIncomplete) return false
    if (matter.value === 'any' && !row.lastNotice) return false
    if (matter.value && matter.value !== 'any' && !row.filingTopics?.includes(matter.value)) return false
    if (upcoming.value || schedule.value) {
      const date = dateHint(row)
      if (!date || (upcoming.value && date.days > Number(upcoming.value))) return false
    }
    if (check.value && !row.checked) return false
    if (watched.value && !isWatched(row.market, row.symbol)) return false
    if (profit.value && !(row.profitYoY != null && row.profitYoY > 0)) return false
    if (clear.value && (row.alert || row.reason || row.shortBlock || row.longBlock)) return false
    if (minScore.value !== '' && Math.max(row.short ?? -1, row.long ?? -1) < minScore.value) return false
    if (minCap.value !== '' && !(row.cap != null && row.cap >= minCap.value * 1e8)) return false
    if (maxPE.value !== '' && !(row.pe != null && row.pe > 0 && row.pe <= maxPE.value)) return false
    return !(maxVol.value !== '' && !(row.vol != null && row.vol <= maxVol.value / 100))
  })
  return list
})
const chosenRows = computed(() =>
  exclusion.value ? scopeRows.value.filter((r) => r.reason === exclusion.value) : scopeRows.value,
)
const pool = computed(() => applyConditions(chosenRows.value, conditions.value).rows)
const rules = computed(() => chartRules.value.split(',').filter(Boolean))
const prior = computed(() => applyPatterns(chosenRows.value, rules.value, anyPattern.value))
const matches = computed(() => applyConditions(prior.value, conditions.value))
const reasonRows = computed(() =>
  exclusion.value
    ? applyConditions(applyPatterns(scopeRows.value, rules.value, anyPattern.value), conditions.value).rows
    : matches.value.rows,
)
const filtered = computed(() => {
  const list = matches.value.rows
  return [...list].sort(
    (a, b) =>
      sortValue(a[sort.value], b[sort.value], direction.value) ||
      sortValue(a.cap, b.cap) ||
      a.symbol.localeCompare(b.symbol),
  )
})
const { page, count, size, subset } = paginate(() => filtered.value)
const importer = ref<InstanceType<typeof WatchImport>>()
function starPage() {
  const snapshot = book.value?.id
  if (!snapshot || book.value?.market !== market.value) return
  importer.value?.open(subset.value.map(({ name, market, symbol }) => ({ name, market, symbol, snapshot })))
}
watch([page, filtered], () => table.value?.scrollTo(0, 0))
watch(market, () => {
  const keepMap = periods.value ? view.value : ''
  const plans = fromPlans.value
  reset()
  if (keepMap) {
    showView(keepMap)
    fromPlans.value = plans
  }
})
watch(
  [sectorLink, catalogLink],
  () => {
    if (sectorLink.value) {
      industry.value = sectorLink.value
      chooseScope('traded')
      sectorLink.value = ''
    }
    if (catalogLink.value) {
      const target = catalogLink.value
      if (target.news || target.depth !== undefined) reset()
      chooseScope(target.group)
      if (target.periods || target.changes) {
        reset()
        showView(target.changes ? '排名变化' : '周期对照')
        fromPlans.value = true
      }
      if (target.news) {
        newsScope.value = target.news
        extra.value = true
      }
      if (target.depth !== undefined) {
        depth.value = target.depth
        showView('历史覆盖')
      }
      exclusion.value = target.exclusion || ''
      catalogLink.value = undefined
    }
  },
  { immediate: true },
)
function reset() {
  comparisonReset.value++
  fromPlans.value = false
  filtersOpen.value = false
  sentence.value = ''
  showSentence.value = false
  editing.value = false
  presetName.value = ''
  preferredName.value = ''
  view.value = '总览'
  chartRules.value = ''
  anyPattern.value = false
  depth.value = exclusion.value = ''
  direction.value = true
  scope.value = 'rated'
  sort.value = horizon.value === '5' ? 'short' : 'long'
  newsScope.value = ''
  wireOnly.value = false
  group.value = industry.value = query.value = matter.value = upcoming.value = schedule.value = ''
  minScore.value = minCap.value = maxPE.value = maxVol.value = ''
  check.value = profit.value = watched.value = clear.value = false
}
function resetFilters() {
  const keep = periods.value ? view.value : ''
  reset()
  if (keep) showView(keep)
}
function order(field: Field) {
  direction.value = sort.value === field ? !direction.value : true
  sort.value = field
}
function format(s: Stock, k: Field) {
  const x = s[k]
  if (k === 'historyStart' || k === 'historyEnd') return historyDate(x)
  if (k === 'historyDays') return num(x, 0)
  if (k === 'streak') return num(x, 0, true)
  if (k === 'volRatio') return num(x)
  if (k === 'price') return price(x, market.value)
  if (['cap', 'amount', 'amount20'].includes(k)) return x ? amount(x) : '—'
  if (['short', 'long', 'pe'].includes(k)) return num(x, k === 'pe' ? 2 : 1)
  return pct(
    x,
    ['vol', 'roe', 'profitYoY', 'salesYoY'].includes(k) ? 1 : 2,
    ['change', 'roe', 'profitYoY', 'salesYoY'].includes(k),
    !['vol', 'roe', 'amplitude'].includes(k),
  )
}
function note(row: Stock) {
  if (row.reason) return row.reason
  if (row.alert === 'hold') return '风险暂停'
  if (row.extended) return '扩展观察'
  if (row.alert) return '标题待复核'
  if (row.shortBlock || row.longBlock) return (row.shortBlock ? '短期' : '长期') + '待核对'
  return row.checked ? '已查公告' : '待查公告'
}
function download() {
  const all = Object.keys(fieldNames) as Field[]
  csv(
    '知衡-' + market.value + '-' + active.value.asOf,
    [
      '市场',
      '代码',
      '名称',
      '行业',
      '分组',
      '收盘日期',
      '币种',
      '图表日线源',
      '命中技术条件',
      '选股条件句',
      ...all.map((k) => fieldNames[k]),
      '状态',
      '对照指标',
      '评分门槛',
      '距离门槛',
      '近14日公告类型',
      '最近公告日',
      '个股新闻查询',
      '个股新闻条数',
      '最近个股新闻日期',
      '关联快讯条数',
      '下次日程',
      '除权除息日',
      '财报或会议日',
      '预计解禁日',
      '当期日线缺口',
    ],
    filtered.value.map((r) => [
      r.market,
      r.symbol,
      r.name,
      r.sector,
      r.group,
      r.date,
      active.value.currency,
      r.historyFeed || '',
      describePatterns(r.patterns),
      sentence.value,
      ...all.map((k) =>
        [
          'r5',
          'r20',
          'r63',
          'vol',
          'dd',
          'roe',
          'change',
          'salesYoY',
          'profitYoY',
          'r1y',
          'r3y',
          'r5y',
          'dd1y',
          'historyStart',
          'historyEnd',
          'amplitude',
          'gap5',
          'gap20',
          'gap60',
        ].includes(k)
          ? format(r, k)
          : r[k],
      ),
      note(r),
      gate.value?.name || '',
      gate.value?.base ?? '',
      gate.value?.distance(r) || '',
      r.filingTopics?.join('、') || '',
      r.lastNotice || '',
      newsState(r),
      r.newsCount || 0,
      r.latestNews || '',
      r.wireCount || 0,
      r.appointment || '',
      r.exDate?.day || '',
      r.reportDate?.day || '',
      r.unlockDate?.day || '',
      r.historyGap ? gapLabels[r.historyGap] : '',
    ]),
  )
}
</script>
<template>
  <section class="card filter-card" :class="{ 'period-filter': periods, folded: compactFilters }">
    <div v-if="periods" class="between wrap filter-caption">
      <span class="ellipsis">
        {{ scopes.find((p) => p.id === scope)?.t }}
        <b>{{ num(matches.rows.length, 0) }}</b>
        只
        <template
          v-if="industry || group || query || criteria || sentence || chartRules || depth || exclusion"
        >
          · 已筛选
        </template>
      </span>
      <button class="btn sm" @click="filtersOpen = !filtersOpen" :aria-expanded="filtersOpen">
        <SlidersHorizontal />
        {{ filtersOpen ? '收起筛选' : '展开筛选' }}
      </button>
    </div>
    <div class="between wrap filter-top">
      <div class="segment scope" aria-label="股票范围">
        <button v-for="p in scopes" :key="p.id" @click="chooseScope(p.id)" :class="{ on: scope === p.id }">
          {{ p.t }}
          <em>{{ num(p.n, 0) }}</em>
        </button>
      </div>
      <div class="rows preset-controls wrap">
        <select
          v-if="presets.length"
          aria-label="常用筛选方案"
          :value="chosen?.name || ''"
          @change="restore"
          :disabled="saving || loading"
        >
          <option value="" disabled>常用方案 ({{ presets.length }})</option>
          <option v-for="item in presets" :key="item.version" :value="item.name">{{ item.name }}</option>
        </select>
        <button
          type="button"
          class="btn sm"
          :class="{ tint: editing }"
          @click="editing = !editing"
          :aria-expanded="editing"
        >
          <BookmarkPlus />
          保存方案
        </button>
        <button
          class="icon sm"
          v-if="chosen"
          :title="'移除方案 ' + chosen.name"
          aria-label="移除筛选方案"
          :disabled="saving"
          @click="persist(true)"
        >
          <Trash2 />
        </button>
        <button class="link" @click="go('sources')">
          查看纳入条件
          <ChevronRight />
        </button>
      </div>
    </div>
    <form v-if="editing" @submit.prevent="persist()" class="rows wrap preset-editor">
      <input
        v-model="presetName"
        required
        maxlength="24"
        aria-label="筛选方案名"
        placeholder="为这组筛选条件命名"
      />
      <button
        class="btn primary sm"
        type="submit"
        :disabled="saving || !presetName.trim() || !!conditions.error"
      >
        保存到{{ active.name }}
      </button>
      <button class="icon sm" type="button" aria-label="取消保存方案" @click="editing = false"><X /></button>
      <small v-if="shifts">保留范围、筛选条件和排名变化页签。比较日期、口径和异动筛选会重置。</small>
      <small v-else-if="periods">保留范围、条件和周期对照页签。名次口径、分组和排序会重置。</small>
      <small v-else>保留范围、条件、表格视图和排序。打开时使用最新数据。</small>
    </form>
    <div class="hint scope-hint" v-if="scope === 'extended' || scope === 'core'">
      <ShieldCheck />
      <span v-if="scope === 'core'">
        市值达到模拟门槛的已评分股票，入选计划还需满足公告、财报、波动和预算等条件。
      </span>
      <span v-else>
        达到相同成交额与历史长度要求，但市值低于模拟门槛。可查询、收藏和跟踪，不分配模拟额度。
      </span>
    </div>
    <div class="rows filters wrap">
      <label class="input-search">
        <Search />
        <input type="search" v-model="query" aria-label="筛选名称或代码" placeholder="名称、代码、拼音" />
      </label>
      <select v-model="group" aria-label="证券分组">
        <option value="">全部分组</option>
        <option v-if="group && !groups.includes(group)" :value="group">{{ group }} · 暂无</option>
        <option v-for="t in groups" :key="t">{{ t }}</option>
      </select>
      <select v-model="industry" aria-label="行业筛选">
        <option value="">全部行业</option>
        <option v-if="industry && !active.sectors.includes(industry)" :value="industry">
          {{ industry }} · 暂无
        </option>
        <option v-for="s in active.sectors" :key="s">{{ s }}</option>
      </select>
      <button
        class="btn"
        :class="{ tint: showSentence || sentence }"
        :aria-expanded="showSentence"
        @click="showSentence = !showSentence"
      >
        <TextSearch />
        一句话选股
      </button>
      <button class="btn" :class="{ tint: extra || criteria }" @click="extra = !extra">
        <SlidersHorizontal />
        更多筛选 {{ criteria || '' }}
      </button>
      <button class="btn" @click="resetFilters">
        <RefreshCcw />
        重置
      </button>
    </div>
    <SentenceFilter
      v-if="showSentence || sentence"
      v-model="sentence"
      :market="market"
      :expanded="showSentence"
      :before="prior.length"
      :rule="conditions"
      :trail="matches.trail"
      @expand="showSentence = true"
    />
    <div v-if="extra" class="extras">
      <div class="rows wrap">
        <label>
          任一周期评分 ≥
          <input type="number" min="0" max="100" v-model.number="minScore" placeholder="0–100" />
        </label>
        <label>
          市值 ≥
          <input type="number" min="0" v-model.number="minCap" placeholder="亿元" />
        </label>
        <label>
          正市盈率 ≤
          <input type="number" min="0" v-model.number="maxPE" placeholder="倍" />
        </label>
        <label>
          年化波动 ≤
          <input type="number" min="0" v-model.number="maxVol" placeholder="%" />
        </label>
      </div>
      <div class="rows wrap matters">
        <label>
          近 14 日公告
          <select v-model="matter" aria-label="近期公告类型">
            <option value="">不限类型</option>
            <option value="any">有公告</option>
            <option v-if="matter && matter !== 'any' && !subjects.includes(matter)" :value="matter">
              {{ matter }} · 暂无
            </option>
            <option v-for="s in subjects" :key="s">{{ s }}</option>
          </select>
        </label>
        <label>
          公司日程
          <select v-model="schedule" aria-label="公司日程类别">
            <option value="">全部类别</option>
            <option value="reportDate">财报或会议</option>
            <option value="exDate">除权除息</option>
            <option v-if="market === 'cn'" value="unlockDate">限售股解禁</option>
          </select>
        </label>
        <label>
          <select v-model="upcoming" aria-label="近期公司日程">
            <option value="">不限日期</option>
            <option v-for="days in [7, 30, 90]" :key="days" :value="String(days)">
              未来 {{ days }} 天内
            </option>
          </select>
        </label>
        <label>
          个股新闻
          <select v-model="newsScope" aria-label="个股新闻查询">
            <option value="">不限</option>
            <option value="matched">有个股新闻</option>
            <option value="clear">已匹配且无报错</option>
            <option value="empty">已查无匹配</option>
            <option value="partial">来源不全</option>
            <option value="unchecked">尚未查询</option>
          </select>
        </label>
        <label>
          <input v-model="wireOnly" type="checkbox" />
          有关联快讯
        </label>
        <small v-if="matter || upcoming || schedule || wireOnly || newsScope">
          以研究生成日为准。公告按标题归类，预约日期可能变化，覆盖有限。
        </small>
      </div>
      <div class="rows wrap checks">
        <label>
          <input type="checkbox" v-model="watched" />
          仅自选
        </label>
        <label>
          <input type="checkbox" v-model="profit" />
          净利润同比增长
        </label>
        <label>
          <input type="checkbox" v-model="check" />
          已查询公告
        </label>
        <label>
          <input type="checkbox" v-model="clear" />
          隐藏风险提示和周期限制
        </label>
      </div>
    </div>
  </section>
  <section class="card catalog">
    <div class="between wrap card-heading">
      <div class="tabs">
        <button
          v-for="t in ['总览', '周期对照', '排名变化', '基本面', '趋势风险', '技术选股', '历史覆盖']"
          :key="t"
          :class="{ on: view === t }"
          @click="showView(t)"
        >
          {{ t }}
        </button>
      </div>
      <div v-if="!periods" class="rows wrap catalog-actions">
        <small>{{ num(filtered.length, 0) }} 只</small>
        <button
          class="btn sm"
          :disabled="!subset.length"
          @click="starPage"
          title="勾选本页股票，批量添加到自选或分组"
        >
          <Star />
          本页自选
        </button>
        <button
          class="btn sm compare-button"
          :class="{ tint: choices[market].length }"
          @click="go('compare')"
        >
          <Columns3 />
          对比 {{ choices[market].length }}/4
        </button>
        <button class="btn sm" @click="download" :disabled="!filtered.length">
          <Download />
          导出 CSV
        </button>
      </div>
    </div>
    <PatternFilter
      v-if="technical || chartRules"
      v-model:value="chartRules"
      v-model:any="anyPattern"
      :rows="pool"
      :short-session="active.coverage.shortSession"
      :expanded="technical"
      @expand="showView('技术选股')"
    />
    <div v-if="historical || depth || exclusion || scope === 'unrated'" class="depth-panel">
      <div class="rows wrap">
        <select v-model="depth" aria-label="有效日线长度">
          <option value="">全部历史长度</option>
          <option v-for="[v, t] in depthOptions" :key="v" :value="v">{{ t }}</option>
        </select>
        <select
          v-if="showReasons"
          :value="exclusion"
          aria-label="首个未评分原因"
          @change="chooseReason(($event.target as HTMLSelectElement).value)"
        >
          <option value="">不限未评分原因</option>
          <option v-if="exclusion && !active.coverage.excluded[exclusion]" :value="exclusion">
            {{ exclusion }} · 暂无
          </option>
          <option v-for="[reason, n] in reasons" :value="reason" :key="reason">
            {{ reason }} · {{ num(n, 0) }}
          </option>
        </select>
        <button v-else class="link" @click="chooseScope('unrated')">
          查看未评分原因
          <ChevronRight />
        </button>
        <small v-if="active.coverage.chartCount != null" class="depth-figure">
          名录内有日线
          <b>{{ num(active.coverage.chartCount, 0) }}</b>
          只 · 共 {{ num(active.coverage.chartBars, 0) }} 条
        </small>
      </div>
      <small v-if="depth.startsWith('gap')" class="gap-help">
        按
        {{
          active.asOf
        }}
        当天报有成交额、尚无可用研究日线的股票筛选。历史图表可显示更早记录。到数据中心「扩充日线」可重新核查。
      </small>
      <EligibilityPanel
        v-if="showReasons && !loading"
        :rows="reasonRows"
        :data="active"
        :reason="exclusion"
        @select="chooseReason"
      />
      <details v-if="historical">
        <summary>以各股末个有效交易日为准 · 口径与缺失说明</summary>
        <p>
          首末日与日数取自本机可核对的完整图表，期间可能有停牌和数据缺口。
          <template v-if="market === 'cn'">北交所日线从 2021 年 11 月 15 日开市起统计。</template>
          未评分按全名录首个未通过条件计数，成交额中位数来自近期研究窗口。
        </p>
        <p>
          按来源复权价计算近一年涨跌和最大回撤、三年与五年复合年化。取周年日或此前十天内最近交易日，平均每年至少
          190 条记录。数据不足或极端跳变留空。个股历史表现不代表策略回测或预期收益。
        </p>
      </details>
    </div>
    <div class="empty" v-if="loading">
      <LoaderCircle class="spin" />
      正在读取本机名录
    </div>
    <div class="empty" v-else-if="error">
      {{ error }}
      <button class="btn" @click="retry">重试</button>
    </div>
    <RankChanges
      v-else-if="shifts && book"
      :key="book.market + ':move:' + book.id + ':' + comparisonReset"
      :book="book"
      :rows="matches.rows"
      :scope="scope"
      :plans-only="fromPlans"
      @reset="resetFilters"
      @include-all="chooseScope('all')"
      @choose="fromPlans = $event === 'plans'"
    />
    <HorizonBoard
      v-else-if="periods && book"
      :key="book.market + ':' + book.id + ':' + comparisonReset"
      :book="book"
      :rows="matches.rows"
      :plans-only="fromPlans"
      @reset="resetFilters"
      @choose="fromPlans = $event === 'plans'"
    />
    <div class="empty" v-else-if="!filtered.length">
      <ScanSearch />
      <h3>没有符合条件的股票</h3>
      <p>可放宽条件或切换到全部名录。</p>
      <button class="btn" @click="reset">清除筛选</button>
    </div>
    <div v-else class="table-scroll" ref="table">
      <table :class="{ 'history-table': historical }">
        <thead>
          <tr>
            <th class="fixed-col">股票 / 行业</th>
            <th
              v-for="f in fields"
              :key="f"
              :aria-sort="sort !== f ? 'none' : direction ? 'descending' : 'ascending'"
            >
              <button @click="order(f)" :class="{ brand: sort === f }">
                {{ fieldNames[f] }}
                <ArrowUpDown v-if="sort !== f" />
                <ArrowDown v-else-if="direction" />
                <ArrowUp v-else />
              </button>
            </th>
            <th>研究状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in subset" :key="r.symbol" class="clickable" @click="openStock(market, r.symbol)">
            <td class="fixed-col">
              <div class="rows">
                <input
                  class="compare-pick"
                  type="checkbox"
                  :aria-label="'对比 ' + r.symbol"
                  :title="'对比 ' + r.name"
                  :checked="choices[market].includes(r.symbol)"
                  :disabled="choices[market].length >= 4 && !choices[market].includes(r.symbol)"
                  @click.stop
                  @change="compareStock(market, r.symbol, false)"
                />
                <WatchButton :m="market" :symbol="r.symbol" />
                <button
                  class="symbol left"
                  @click.stop="openStock(market, r.symbol)"
                  :title="r.name + ' · ' + note(r)"
                >
                  <b class="ellipsis">{{ r.name }}</b>
                  <small class="ellipsis">{{ r.symbol }} · {{ r.sector }}</small>
                  <small v-if="historical && r.historyGap" class="gap-note" :title="gapHints[r.historyGap]">
                    {{ gapLabels[r.historyGap] }}
                  </small>
                  <small v-else-if="historical && r.reason" class="compact-reason">{{ r.reason }}</small>
                </button>
              </div>
            </td>
            <td v-for="k in fields" :key="k">
              <span v-if="k === 'short' || k === 'long'" :class="['score', { high: (r[k] || 0) >= 75 }]">
                {{ format(r, k) }}
              </span>
              <span
                v-else
                :class="[
                  [
                    'change',
                    'r5',
                    'r20',
                    'r63',
                    'salesYoY',
                    'profitYoY',
                    'r1y',
                    'r3y',
                    'r5y',
                    'gap5',
                    'gap20',
                    'gap60',
                    'streak',
                  ].includes(k)
                    ? tone(r[k])
                    : '',
                  { warn: k === 'historyEnd' && r.historyEnd && historyDate(r.historyEnd) !== active.asOf },
                ]"
              >
                {{ format(r, k) }}
              </span>
              <small v-if="k === 'price' && r.date !== active.asOf" class="warn">
                {{ shortDate(r.date) }}
              </small>
              <small v-if="k === 'historyDays'">{{ r.historyFeed }}</small>
              <small class="warn" v-if="gate && k === gate.field">{{ gate.distance(r) }}</small>
              <small v-if="k === 'streak' && Math.abs(r.streak || 0) === 63">≥ 63 日</small>
            </td>
            <td>
              <span
                class="status ellipsis"
                :class="r.alert || r.shortBlock || r.longBlock ? 'warn' : r.checked ? 'brand' : 'muted'"
                :title="r.reason || r.shortBlock || r.longBlock || note(r)"
              >
                {{ note(r) }}
              </span>
              <small v-if="newsScope" :class="{ warn: r.newsIncomplete }">
                {{ newsState(r) }}
                <template v-if="r.newsCount">· {{ r.newsCount }} 条 · {{ shortDate(r.latestNews) }}</template>
              </small>
              <small v-if="wireOnly && r.wireCount">关联快讯 · {{ r.wireCount }} 条</small>
              <small
                v-if="technical && r.patterns?.length"
                :title="describePatterns(r.patterns)"
                class="ellipsis tech-summary"
              >
                {{ describePatterns(r.patterns) }}
              </small>
              <small v-if="matter && r.lastNotice" :title="r.filingTopics?.join('、')">
                最近公告 · {{ shortDate(r.lastNotice) }}
              </small>
              <small v-if="(schedule || upcoming) && dateHint(r)">
                {{
                  schedule === 'exDate'
                    ? '除权除息'
                    : schedule === 'unlockDate'
                      ? '预计解禁'
                      : schedule === 'reportDate'
                        ? '财报或会议'
                        : '日程'
                }}
                · {{ shortDate(dateHint(r)?.day) }}
              </small>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <Pager v-if="!periods" v-model:page="page" v-model:size="size" :count="count" :total="filtered.length" />
    <WatchImport ref="importer" />
  </section>
  <div class="rows catalog-note">
    <ShieldCheck />
    综合分只在同一市场内比较。有效成交按当地收盘日统计，全部名录可能包含停牌或旧报价。财务数据采用可取得的最近报告。
  </div>
</template>
<style scoped>
.depth-panel {
  padding: 12px 20px;
  background: var(--flat);
  color: var(--sub);
  font-size: 12px;
}
.depth-panel select {
  height: 32px;
  max-width: 100%;
  font-size: 12px;
}
.depth-figure {
  margin-left: auto;
  font-size: 12px;
}
.depth-figure b {
  color: var(--brand);
}
.depth-panel details {
  margin-top: 8px;
  line-height: 1.7;
}
.depth-panel summary {
  cursor: pointer;
  width: fit-content;
}
.depth-panel p {
  margin: 6px 0 0;
}
.preset-controls {
  gap: 9px;
}
.preset-controls select {
  max-width: 160px;
  font-size: 12px;
  height: 31px;
}
.preset-editor {
  padding: 10px 13px;
  background: var(--flat);
  border-radius: 8px;
  margin: 12px 0 4px;
  gap: 8px;
}
.preset-editor small {
  font-size: 12px;
  color: var(--sub);
}
.preset-editor input {
  width: min(226px, 100%);
  height: 34px;
}
.filter-card {
  padding: 18px 21px;
}
.filter-caption {
  display: none;
}
@media (max-width: 1240px) {
  .period-filter.filter-card {
    padding-block: 10px;
  }
  .period-filter .filter-caption {
    display: flex;
    gap: 8px;
    font-size: 13px;
    color: var(--sub);
  }
  .filter-caption b {
    color: var(--ink);
    margin-left: 4px;
  }
  .period-filter .filter-top {
    margin-top: 10px;
  }
  .period-filter.folded > :not(.filter-caption) {
    display: none;
  }
}
.filter-top {
  margin-bottom: 17px;
}
.scope {
  flex-wrap: wrap;
  max-width: 100%;
}
.scope-hint {
  margin: 0 0 15px;
}
.scope em {
  margin-left: 6px;
  font-weight: 520;
  font-size: 12px;
  opacity: 0.8;
}
.filters {
  gap: 11px;
}
.input-search {
  position: relative;
  flex: 1;
  min-width: 174px;
  max-width: 395px;
}
.input-search .lucide {
  position: absolute;
  left: 12px;
  top: 10px;
  width: 16px;
  color: var(--muted);
}
.input-search input {
  padding-left: 36px;
  width: 100%;
  height: 39px;
}
.filters select {
  height: 39px;
  width: 16%;
  min-width: 127px;
}
.extras {
  margin-top: 17px;
  padding-top: 16px;
  border-top: 1px solid var(--edge);
  display: grid;
  gap: 17px;
}
.extras label,
.checks label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--sub);
}
.extras .rows {
  gap: 15px 22px;
}
.matters select {
  font-size: 12px;
  min-width: 130px;
  padding-block: 6px;
}
.extras input[type='number'] {
  width: 90px;
  padding: 6px 8px;
}
.checks label {
  cursor: pointer;
}
.checks input {
  margin: 0;
  accent-color: var(--brand);
}
.catalog {
  overflow: hidden;
}
.catalog .card-heading {
  padding-block: 5px 0;
  min-height: 56px;
}
.tabs {
  border: 0;
  flex-wrap: wrap;
}
.tech-summary {
  display: block;
  max-width: 155px;
  color: var(--sub);
}
.table-scroll {
  max-height: clamp(340px, calc(100vh - 420px), 880px);
}
th {
  padding: 0 12px;
  height: 43px;
}
th button {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}
th button:hover {
  color: var(--brand);
}
th .lucide {
  width: 12px;
  height: 12px;
  color: var(--muted);
}
th .brand .lucide {
  color: inherit;
}
td {
  padding: 10px 12px;
}
.fixed-col {
  position: sticky;
  left: 0;
  background: var(--surface);
  z-index: 1;
  padding-left: 14px;
}
th.fixed-col {
  z-index: 2;
  background: var(--flat);
  padding-left: 22px;
}
tr:hover .fixed-col {
  background: var(--flat);
}
.fixed-col .rows {
  gap: 8px;
}
.symbol {
  width: clamp(113px, 10.5vw, 189px);
}
.symbol b {
  font-size: 13.5px;
}
.symbol:hover b {
  color: var(--brand);
}
.symbol small {
  font-size: 11.5px;
  margin-top: 3px;
}
.score {
  font-weight: 615;
  display: inline-flex;
  justify-content: flex-end;
  padding: 3px 6px;
  min-width: 40px;
}
.compare-pick {
  margin-left: 6px;
  flex-shrink: 0;
  accent-color: var(--brand);
}
@media (max-width: 720px) {
  .catalog-actions {
    gap: 6px;
  }
  .catalog-actions .btn {
    padding-inline: 7px;
  }
  .catalog-actions .lucide {
    display: none;
  }
  .catalog .card-heading {
    flex-wrap: wrap;
  }
}
.score.high {
  color: var(--brand);
  border-radius: 5px;
  background: var(--brand-bg);
}
.status {
  max-width: 122px;
  white-space: normal;
  line-height: 1.45;
  font-size: 12px;
  display: inline-block;
}
.compact-reason {
  display: none;
}
.gap-help {
  display: block;
  margin-top: 7px;
  line-height: 1.55;
}
.history-table .symbol .gap-note {
  display: block;
  color: var(--brand);
  font-size: 12px;
  line-height: 1.45;
}
@media (max-width: 1450px) {
  .history-table :is(th, td):not(.fixed-col) {
    padding-inline: 7px;
    font-size: 12px;
  }
  .history-table th button {
    gap: 2px;
  }
  .history-table .status {
    max-width: 100px;
    text-align: left;
  }
}
@media (max-width: 1210px) {
  .compact-reason {
    display: block;
    white-space: normal;
    line-height: 1.45;
    color: var(--sub);
  }
}
.catalog-note {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.8;
}
.catalog-note .lucide {
  width: 16px;
  height: 16px;
}
@media (max-width: 720px) {
  .filter-card {
    padding: 13px;
  }
  .scope {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 3px;
  }
  .scope button {
    padding: 6px 2px;
    height: auto;
    flex: 1;
    font-size: 12px;
  }
  .scope em {
    display: block;
    margin-left: 0;
    font-size: 11px;
  }
  .filter-top .link {
    display: none;
  }
  .filters select {
    width: calc(50% - 6px);
    flex: 1;
  }
  .input-search {
    min-width: 100%;
  }
  .catalog .card-heading {
    padding-block: 7px;
  }
  .table-scroll {
    max-height: 68vh;
  }
  .tabs {
    gap: 13px;
    max-width: 100%;
    min-width: 0;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: thin;
  }
  .tabs > button {
    flex-shrink: 0;
  }
  .tabs > button {
    font-size: 13px;
    padding: 10px 0;
  }
  .catalog .card-heading small {
    font-size: 11px;
  }
  .symbol {
    width: 91px;
  }
  .fixed-col {
    padding-left: 6px;
  }
  .fixed-col .rows {
    gap: 4px;
  }
  .depth-panel {
    padding: 10px 13px;
  }
  .depth-figure {
    margin-left: 0;
  }
}
</style>
