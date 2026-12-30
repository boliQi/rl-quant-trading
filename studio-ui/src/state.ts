import { computed, ref, shallowRef, watch } from 'vue'
import type { Horizon, Home, Job, Market, MarketData, Mode, Page, Plan, Saved } from './types'
import { api } from './api'
import { labels, labelKey, markets, pages } from './format'

export const home = shallowRef<Home>()
export const isLoading = ref(false)
export const error = ref('')
export const offline = ref(false)
export const saved = shallowRef<Saved[]>([])
export const job = shallowRef<Job>()
export const expandedJob = ref(false)
export const time = shallowRef(new Date())
export const page = ref<Page>('home')
export const market = ref<Market>(markets.find((m) => m === localStorage.getItem('market')) || 'cn')
export const horizon = ref<Horizon>(localStorage.getItem('horizon') === '5' ? '5' : '63')
export const active = computed<MarketData>(() => home.value?.markets[market.value] as MarketData)
export const version = computed(() => active.value?.id)
export const dark = ref(localStorage.getItem('theme') === 'dark')
export const greenUp = ref(localStorage.getItem('palette') === 'green')
export const collapsed = ref(localStorage.getItem('collapsed') === 'yes')
export const showNav = ref(false)
export const showSearch = ref(false)
export const refreshMenu = ref(false)
export const drawer = shallowRef<{
  m: Market
  symbol: string
  tab?: string
  h: Horizon
  activityDay?: string
  frozenActivity?: boolean
}>()
export const openCalendar = ref(false)
export function inspectCalendar() {
  openCalendar.value = true
  go('journal')
}
export const spaceHint = computed(() => {
  const mib = home.value?.freeMiB
  if (mib == null || !Number.isFinite(mib) || mib < 0 || mib >= 3 * 1024 || offline.value) return ''
  return mib < 1024 ? (mib < 1 ? '不足 1 MiB' : mib + ' MiB') : (mib / 1024).toFixed(1) + ' GiB'
})
export const batchRequest = shallowRef<{ m: Market; h: Horizon; day: string }>()
export function inspectBatch(m: Market, h: Horizon, day: string) {
  batchRequest.value = { m, h, day }
  horizon.value = h
  go('journal', m)
}
export const industryFocus = ref('')
export const sectorView = ref<'sectors' | 'rotation' | 'materials'>('sectors')
export function openRotation() {
  go('industry')
  sectorView.value = 'rotation'
}
export const sectorLink = ref('')
export const quoteLink = ref('')
export const quoteFiling = shallowRef<{
  market: Market
  symbol: string
  mark: import('./types').FilingMark
}>()
export const terminalMode = ref<'quote' | 'pulse' | 'activity' | 'index' | 'disclosure'>('quote')
export const compareWall = ref(false)
export const filingRequest = ref<false | 'list' | 'study'>(false)
export const rateRequest = ref(false)
export const replayRequest = shallowRef<{ m: Market; symbol: string }>()
export function openReplay(m: Market, symbol = '') {
  replayRequest.value = { m, symbol }
  go('replay', m)
}
export const validationScope = ref<'recent' | 'long' | 'joint' | 'orders' | 'sorting' | 'shelf'>('recent')
type SortingView = 'price' | 'exit' | 'entry' | 'groups' | 'sessions' | 'outcomes' | 'stability'
export const sortingRequest = shallowRef<{ start: SortingView; day?: string }>()
export function inspectSorting(m: Market, h: Horizon, start: SortingView = 'price', day?: string) {
  horizon.value = h
  go('validation', m)
  sortingRequest.value = { start, day }
  validationScope.value = 'sorting'
}
export function inspectJoint(m: Market) {
  go('validation', m)
  validationScope.value = 'joint'
}
export function inspectHistory(m: Market, h: Horizon) {
  horizon.value = h
  go('validation', m)
  validationScope.value = 'long'
}
export function viewQuote(m: Market, symbol: string, mark?: import('./types').FilingMark) {
  quoteFiling.value = mark ? { market: m, symbol, mark } : undefined
  terminalMode.value = 'quote'
  quoteLink.value = symbol
  go('terminal', m)
}
type CatalogFilter = {
  depth?: string
  exclusion?: string
  periods?: boolean
  changes?: boolean
  news?: 'clear' | 'empty' | 'partial' | 'unchecked'
}
export const catalogLink = ref<CatalogFilter & { group: string }>()
export const notices = ref<{ id: number; message: string; type: 'info' | 'error' }[]>([])
export const watches = computed(
  () => new Map((home.value?.watching || []).map((w) => [labelKey(w.market, w.symbol), w])),
)
export const isWatched = (m: Market, symbol: string) => watches.value.has(labelKey(m, symbol))
export const watchGroups = computed(() => home.value?.watchGroups || [])
export function inGroup(m: Market, symbol: string, group: string) {
  const item = watches.value.get(labelKey(m, symbol))
  if (!item) return false
  if (!group) return true
  return group === 'loose' ? !item.groups?.length : !!item.groups?.includes(group)
}
export const closeRules = computed(() =>
  markets
    .flatMap((m) => home.value?.markets[m]?.triggers || [])
    .sort((a, b) => Number(b.unread) - Number(a.unread)),
)
export const unreadRules = computed(() => closeRules.value.filter((x) => x.unread).length)
export const savedPlan = (p: Plan) =>
  saved.value.find(
    (x) => x.market === p.market && x.day === p.asOf && x.symbol === p.symbol && x.horizon === p.horizon,
  )
let counter = 0,
  inflight = 0,
  lastLoaded = 0,
  pollTimer = 0,
  disposed = false,
  pollActive = false
let clockTimer = 0

export function notify(message: string, type: 'info' | 'error' = 'info') {
  const id = ++counter
  notices.value = [...notices.value.slice(-2), { id, message, type }]
  window.setTimeout(() => dismiss(id), type === 'error' ? 8500 : 3600)
}
export function dismiss(id: number) {
  notices.value = notices.value.filter((n) => n.id !== id)
}
export const message = (e: unknown) => (e instanceof Error ? e.message : '操作未完成')

export function go(target: Page, m: Market = market.value) {
  if (target !== 'industry' || page.value !== 'industry') sectorView.value = 'sectors'
  if (target !== 'validation' || page.value !== 'validation') validationScope.value = 'recent'
  page.value = target
  market.value = m
  drawer.value = undefined
  showNav.value = false
  refreshMenu.value = false
  showSearch.value = false
  document.getElementById('workspace')?.scrollTo(0, 0)
  if (location.hash !== '#/' + target + '/' + m) location.hash = '/' + target + '/' + m
}
function fromHash() {
  const [p, m] = location.hash.replace(/^#\/?/, '').split('/')
  if (markets.includes(m as Market)) market.value = m as Market
  if (Object.hasOwn(pages, p)) page.value = p as Page
  if (page.value !== 'validation') validationScope.value = 'recent'
  document.title = pages[page.value] + ' · 知衡投研'
  drawer.value = undefined
  document.getElementById('workspace')?.scrollTo(0, 0)
}
export function openStock(
  m: Market,
  symbol: string,
  tab?: string,
  h = horizon.value,
  activityDay?: string,
  frozenActivity = false,
) {
  showSearch.value = false
  refreshMenu.value = false
  drawer.value = { m, symbol, tab, h, activityDay, frozenActivity }
}
export function openSector(sector: string) {
  sectorLink.value = sector
  go('screener')
}
export function openGroup(group: string, filters: CatalogFilter = {}) {
  catalogLink.value = { group, ...filters }
  go('screener')
}
export async function load(silent = false) {
  const n = ++inflight
  if (!silent) isLoading.value = true
  try {
    const [data, records] = await Promise.all([api.home(), api.journal()])
    if (n !== inflight) return
    error.value = ''
    offline.value = false
    home.value = data
    saved.value = records
    lastLoaded = Date.now()
  } catch (e) {
    if (n !== inflight) return
    if (home.value) offline.value = true
    else error.value = message(e)
  } finally {
    if (n === inflight) isLoading.value = false
  }
}
async function poll() {
  if (disposed || pollActive) return
  pollActive = true
  try {
    const previous = job.value
    const status = await api.status()
    if (job.value !== previous) return
    const old = job.value
    job.value = status.job
    const updated =
      !home.value ||
      status.revision !== home.value.revision ||
      markets.some((m) => status.versions[m] !== home.value?.markets[m].id)
    const sinceLoad = Date.now() - lastLoaded
    // Use the server's clock plus elapsed time. An unchanged version also
    // needs a fresh basket when its first opening window has elapsed.
    const asOf = Date.parse(home.value?.now || '')
    const opened = markets.some((m) => {
      const check = home.value?.markets[m]?.preopen
      if (check?.status !== 'ready') return false
      const at = Date.parse(check.opening)
      return asOf < at && at <= asOf + sinceLoad
    })
    if ((updated || opened || sinceLoad > 60_000 || offline.value) && !isLoading.value) await load(true)
    if (old?.running && !status.job.running && old.id === status.job.id) {
      if (Object.keys(status.job.errors).length) expandedJob.value = true
      else {
        expandedJob.value = false
        notify(
          status.job.cancelled
            ? '更新已取消，已保留完整结果'
            : status.job.mode === 'library'
              ? '历史库任务已完成'
              : '研究数据已更新',
        )
      }
    }
    const updates = home.value?.updates
    if (
      !document.hidden &&
      updates?.enabled &&
      !job.value?.running &&
      !offline.value &&
      !isLoading.value &&
      markets.some((m) => updates.markets[m].state === 'pending')
    ) {
      const started = await api.checkOpen()
      if (started.running) {
        job.value = started
        if (started.automatic) notify('正在更新到期市场的收盘资料与资讯，可随时取消')
      }
    }
  } catch {
    offline.value = true
  } finally {
    pollActive = false
    window.clearTimeout(pollTimer)
    if (!disposed) pollTimer = window.setTimeout(poll, job.value?.running ? 1200 : 8000)
  }
}
export async function refresh(m: Market | 'all', mode: Mode = 'daily', symbol?: string) {
  return startTask(() => api.refresh(m, mode, symbol))
}
export async function startTask(start: () => Promise<Job>) {
  refreshMenu.value = false
  if (job.value?.running) {
    expandedJob.value = true
    return
  }
  try {
    job.value = await start()
    expandedJob.value = true
    window.clearTimeout(pollTimer)
    pollTimer = window.setTimeout(poll, 650)
  } catch (e) {
    notify(message(e), 'error')
  }
}
export async function cancelJob() {
  try {
    job.value = await api.cancel()
  } catch (e) {
    notify(message(e), 'error')
  }
}
export async function change(action: Parameters<typeof api.update>[0], payload: object, description: string) {
  try {
    await api.update(action, payload)
    await load(true)
    if (description) notify(description)
    return true
  } catch (e) {
    notify(message(e), 'error')
    return false
  }
}
export async function toggleWatch(m: Market, symbol: string, note?: string) {
  const enabled = note !== undefined || !isWatched(m, symbol)
  if (
    !enabled &&
    (watches.value.get(labelKey(m, symbol))?.note ||
      watches.value.get(labelKey(m, symbol))?.groups?.length) &&
    !window.confirm('移出自选会一并清除此股的自选笔记和分组归属。确认移出？')
  )
    return false
  return change(
    'watch',
    { market: m, symbol, enabled, note },
    note !== undefined ? '已保存自选笔记' : enabled ? '已添加到' + labels[m] + '自选' : '已移出自选',
  )
}
export function save(p: Plan) {
  if (savedPlan(p)) {
    go('journal', p.market)
    return
  }
  const id = home.value?.markets[p.market].id
  return change(
    'save',
    { market: p.market, symbol: p.symbol, horizon: p.horizon, id },
    '已保存计划，可在「计划复盘」查看',
  )
}
export async function boot() {
  disposed = false
  fromHash()
  window.addEventListener('hashchange', fromHash)
  clockTimer = window.setInterval(() => (time.value = new Date()), 15_000)
  await load()
  await poll()
}
export function release() {
  disposed = true
  window.removeEventListener('hashchange', fromHash)
  window.clearInterval(clockTimer)
  window.clearTimeout(pollTimer)
}
watch(
  dark,
  (v) => {
    document.documentElement.dataset.theme = v ? 'dark' : 'light'
    localStorage.setItem('theme', v ? 'dark' : 'light')
  },
  { immediate: true },
)
watch(
  greenUp,
  (v) => {
    document.documentElement.dataset.up = v ? 'green' : 'red'
    localStorage.setItem('palette', v ? 'green' : 'red')
  },
  { immediate: true },
)
watch(market, (v) => localStorage.setItem('market', v))
watch(horizon, (v) => localStorage.setItem('horizon', v))
watch(collapsed, (v) => localStorage.setItem('collapsed', v ? 'yes' : 'no'))
