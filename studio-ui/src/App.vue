<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  LayoutDashboard,
  Rows3,
  BellRing,
  Star,
  ScanSearch,
  NotebookTabs,
  Newspaper,
  ChartNoAxesCombined,
  Database,
  Settings2,
  Search,
  Moon,
  Sun,
  RefreshCw,
  ChevronDown,
  PanelLeft,
  Menu,
  X,
  ChevronRight,
  LoaderCircle,
  CircleCheck,
  TriangleAlert,
  AlertCircle,
  DatabaseZap,
  History,
  WifiOff,
  ShieldCheck,
  Globe2,
  ArrowUpRight,
  Layers3,
  ChartNoAxesColumn,
  ChartCandlestick,
  Columns3,
} from '@lucide/vue'
import type { Market, Page } from './types'
import { labels, markets, pages, clock, dt, num } from './format'
import {
  active,
  boot,
  cancelJob,
  collapsed,
  dark,
  dismiss,
  drawer,
  error,
  expandedJob,
  go,
  home,
  isLoading,
  job,
  load,
  market,
  terminalMode,
  openRotation,
  compareWall,
  unreadRules,
  notices,
  offline,
  page,
  refresh,
  refreshMenu,
  spaceHint,
  release,
  showNav,
  showSearch,
  time,
} from './state'
import Dashboard from './pages/Dashboard.vue'
import EmptyMarket from './components/EmptyMarket.vue'
import MarketToggle from './components/MarketToggle.vue'
import SearchDialog from './components/SearchDialog.vue'

const StockDrawer = defineAsyncComponent(() => import('./components/StockDrawer.vue'))
const views = {
  home: Dashboard,
  terminal: defineAsyncComponent(() => import('./pages/Terminal.vue')),
  book: defineAsyncComponent(() => import('./pages/Book.vue')),
  screener: defineAsyncComponent(() => import('./pages/Screener.vue')),
  watch: defineAsyncComponent(() => import('./pages/Watch.vue')),
  journal: defineAsyncComponent(() => import('./pages/Journal.vue')),
  compare: defineAsyncComponent(() => import('./pages/Compare.vue')),
  industry: defineAsyncComponent(() => import('./pages/Industry.vue')),
  events: defineAsyncComponent(() => import('./pages/Events.vue')),
  validation: defineAsyncComponent(() => import('./pages/Validation.vue')),
  replay: defineAsyncComponent(() => import('./pages/Replay.vue')),
  sources: defineAsyncComponent(() => import('./pages/Sources.vue')),
  settings: defineAsyncComponent(() => import('./pages/Settings.vue')),
}
const groups = [
  {
    title: '工作空间',
    links: [
      { id: 'home', icon: LayoutDashboard },
      { id: 'terminal', icon: ChartCandlestick },
      { id: 'book', icon: Layers3 },
      { id: 'screener', icon: ScanSearch },
      { id: 'watch', icon: Star },
      { id: 'journal', icon: NotebookTabs },
    ],
  },
  {
    title: '研究工具',
    links: [
      { id: 'compare', icon: Columns3 },
      { id: 'industry', icon: ChartNoAxesColumn },
      { id: 'events', icon: Newspaper },
      { id: 'validation', icon: ChartNoAxesCombined },
      { id: 'replay', icon: History },
      { id: 'sources', icon: Database },
    ],
  },
] as const
const noTabs: Page[] = ['home', 'book', 'settings', 'watch', 'journal', 'terminal']
const noDataOK: Page[] = ['home', 'book', 'settings', 'sources', 'watch', 'journal', 'terminal']
const notebook = window.matchMedia('(min-width: 901px) and (max-height: 924px)')
const fitWindow = ref(notebook.matches)
function readSize() {
  fitWindow.value = notebook.matches
}
const savedDensity = localStorage.getItem('homeDensity')
const density = ref(savedDensity === 'compact' || savedDensity === 'roomy' ? savedDensity : 'auto')
const fitHome = computed(
  () =>
    page.value === 'home' && (density.value === 'compact' || (density.value === 'auto' && fitWindow.value)),
)
watch(density, (value) => localStorage.setItem('homeDensity', value))
const menuRoot = ref<HTMLElement>()
const total = computed(() => markets.reduce((n, m) => n + (home.value?.markets[m].coverage?.traded || 0), 0))
const dateStamp = computed(() =>
  time.value.toLocaleDateString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  }),
)
const navLabel = computed(() => (active.value?.id ? '行情截至 ' + active.value.asOf : '暂无市场数据'))
const showBar = computed(() => !noTabs.includes(page.value))
const catchUp = computed(
  () =>
    (active.value?.sessionsBehind ?? 0) >= 2 &&
    active.value?.stale &&
    active.value?.coverage?.histories > 100,
)
const issues = computed(() => Object.entries(job.value?.errors || {}))
function keydown(e: KeyboardEvent) {
  if (
    ((['F2', 'F3', 'F4', 'F7', 'F8', 'F9'].includes(e.key) && page.value === 'terminal') ||
      (e.key === 'F8' && page.value === 'compare')) &&
    !drawer.value &&
    !showSearch.value &&
    !e.altKey &&
    !e.ctrlKey &&
    !e.metaKey &&
    !e.shiftKey &&
    !document.querySelector('[role=dialog],dialog[open]') &&
    !(e.target as HTMLElement)?.matches('input,textarea,select,[contenteditable]')
  ) {
    e.preventDefault()
    if (e.key === 'F9') {
      openRotation()
      return
    }
    if (e.key === 'F8') {
      compareWall.value = page.value === 'terminal' || !compareWall.value
      if (page.value === 'terminal') go('compare')
      return
    }
    const target =
      e.key === 'F2' ? 'index' : e.key === 'F3' ? 'pulse' : e.key === 'F7' ? 'disclosure' : 'activity'
    terminalMode.value = terminalMode.value === target ? 'quote' : target
  }
  if (e.key === 'Escape') {
    if (showSearch.value) showSearch.value = false
    else if (refreshMenu.value) refreshMenu.value = false
    else if (showNav.value) showNav.value = false
    else if (drawer.value) drawer.value = undefined
    else expandedJob.value = false
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && home.value) {
    e.preventDefault()
    showSearch.value = !showSearch.value
  }
}
function outside(e: MouseEvent) {
  if (!menuRoot.value?.contains(e.target as Node)) refreshMenu.value = false
}
function toggleNav() {
  if (window.innerWidth <= 980) showNav.value = !showNav.value
  else collapsed.value = !collapsed.value
}
onMounted(() => {
  notebook.addEventListener('change', readSize)
  document.addEventListener('keydown', keydown)
  document.addEventListener('click', outside)
  boot()
})
onUnmounted(() => {
  notebook.removeEventListener('change', readSize)
  document.removeEventListener('keydown', keydown)
  document.removeEventListener('click', outside)
  release()
})
function showSources(m: Market) {
  go('sources', m)
  expandedJob.value = false
}
</script>

<template>
  <div
    class="shell"
    :class="{ collapsed, 'nav-open': showNav, 'home-fit': fitHome, 'fixed-fit': density === 'compact' }"
  >
    <div v-if="showNav" class="nav-mask" @click="showNav = false"></div>
    <aside class="sidebar">
      <button class="logo" aria-label="知衡投研首页" @click="go('home')">
        <img src="/mark.svg" alt="" width="40" height="40" />
        <span>
          知衡投研
          <small>ZHIHENG</small>
        </span>
      </button>
      <nav aria-label="主导航">
        <section v-for="g in groups" :key="g.title" class="nav-group">
          <h4>{{ g.title }}</h4>
          <button
            v-for="p in g.links"
            :key="p.id"
            :class="['nav-link', { selected: page === p.id }]"
            :aria-current="page === p.id ? 'page' : undefined"
            :title="pages[p.id]"
            @click="go(p.id)"
          >
            <component :is="p.icon" />
            <span>{{ pages[p.id] }}</span>
            <span
              v-if="p.id === 'watch' && unreadRules"
              class="nav-number nav-alert"
              :title="'收盘提醒 ' + unreadRules + ' 只待看'"
            >
              <BellRing />
              {{ unreadRules }}
            </span>
            <span v-else-if="p.id === 'watch' && home?.watching.length" class="nav-number">
              {{ home.watching.length }}
            </span>
          </button>
        </section>
      </nav>
      <div class="sidebar-bottom">
        <div class="sidebar-data" v-if="home && !offline">
          <button @click="go('sources')" title="查看数据中心">
            <span class="dot"></span>
            本机研究库
            <ArrowUpRight />
          </button>
          <div class="side-total">
            {{ num(total, 0) }}
            <span>只</span>
          </div>
          <small>三地最近收盘有成交</small>
        </div>
        <button
          :class="['nav-link', { selected: page === 'settings' }]"
          title="偏好设置"
          @click="go('settings')"
        >
          <Settings2 />
          <span>偏好设置</span>
        </button>
        <div class="version-row">
          <button
            v-if="spaceHint"
            class="space-link"
            @click="go('sources')"
            title="数据盘剩余空间偏少，查看数据中心"
          >
            <TriangleAlert />
            余 {{ spaceHint }}
          </button>
          <template v-else>
            <ShieldCheck />
            <span>本机运行</span>
          </template>
          <small>v{{ home?.version || '1.0' }}</small>
        </div>
      </div>
    </aside>

    <div class="app-body">
      <header class="app-head">
        <button class="icon menu-toggle" @click="toggleNav" title="切换侧栏" aria-label="切换侧栏">
          <PanelLeft class="wide-menu" />
          <Menu class="narrow-menu" />
        </button>
        <h1>{{ pages[page] }}</h1>
        <div class="segment compact market-modes" v-if="page === 'terminal'" aria-label="行情视图">
          <button
            :class="{ on: terminalMode === 'quote' }"
            :aria-pressed="terminalMode === 'quote'"
            aria-label="个股行情"
            @click="terminalMode = 'quote'"
          >
            个股
            <span class="full-label">行情</span>
          </button>
          <button
            :class="{ on: terminalMode === 'index' }"
            :aria-pressed="terminalMode === 'index'"
            aria-label="指数行情"
            @click="terminalMode = 'index'"
            title="指数行情与对照 (F2)"
          >
            指数
            <span class="full-label">行情</span>
          </button>
          <button
            :class="{ on: terminalMode === 'pulse' }"
            :aria-pressed="terminalMode === 'pulse'"
            aria-label="市场全景"
            @click="terminalMode = 'pulse'"
            title="切换至市场全景 (F3)"
          >
            <span class="full-label">市场</span>
            全景
          </button>
          <button
            :class="{ on: terminalMode === 'activity' }"
            :aria-pressed="terminalMode === 'activity'"
            :aria-label="market === 'cn' ? '融资融券' : market === 'hk' ? '申报淡仓' : '场外成交'"
            @click="terminalMode = 'activity'"
            title="切换至本市场的两融、淡仓或场外卖空数据 (F4)"
          >
            <span class="full-label">
              {{ market === 'cn' ? '融资融券' : market === 'hk' ? '申报淡仓' : '场外成交' }}
            </span>
            <span class="compact-label">
              {{ market === 'cn' ? '两融' : market === 'hk' ? '淡仓' : '场外' }}
            </span>
          </button>
          <button
            :class="{ on: terminalMode === 'disclosure' }"
            :aria-pressed="terminalMode === 'disclosure'"
            :aria-label="market === 'cn' ? '龙虎榜' : market === 'hk' ? '港股通持股' : '内部人买卖'"
            @click="terminalMode = 'disclosure'"
            title="公开交易记录与持股变动 (F7)"
          >
            <span class="full-label">
              {{ market === 'cn' ? '龙虎榜' : market === 'hk' ? '港股通持股' : '内部人买卖' }}
            </span>
            <span class="compact-label">
              {{ market === 'cn' ? '龙虎榜' : market === 'hk' ? '港股通' : '申报' }}
            </span>
          </button>
        </div>
        <div class="header-date" v-else>
          <i></i>
          {{ dateStamp }}
          <span>{{ clock(time) }}</span>
        </div>
        <div class="head-actions">
          <button
            class="search-trigger"
            title="搜索股票 (Ctrl + K)"
            aria-label="搜索股票"
            @click="showSearch = true"
          >
            <Search />
            <span>搜索股票名称或代码</span>
            <kbd>Ctrl K</kbd>
          </button>
          <button
            v-if="unreadRules"
            class="icon inbox-bell"
            :aria-label="'查看收盘提醒 ' + unreadRules + ' 只待看'"
            :title="'收盘提醒 · ' + unreadRules + ' 只待看'"
            @click="go('watch')"
          >
            <BellRing />
            <b>{{ unreadRules > 99 ? '99+' : unreadRules }}</b>
          </button>
          <label v-if="page === 'home'" class="home-density" title="首页布局 · 自动模式按窗口高度调整间距">
            <Rows3 aria-hidden="true" />
            <select v-model="density" aria-label="首页布局">
              <option value="auto">自适应</option>
              <option value="compact">紧凑</option>
              <option value="roomy">宽松</option>
            </select>
            <ChevronDown aria-hidden="true" />
          </label>
          <button
            class="icon theme-btn"
            :title="dark ? '切换浅色' : '切换深色'"
            :aria-label="dark ? '切换浅色' : '切换深色'"
            @click="dark = !dark"
          >
            <Sun v-if="dark" />
            <Moon v-else />
          </button>
          <span class="split-line"></span>
          <div class="action-set" ref="menuRoot">
            <button
              class="btn primary sync-main"
              @click="
                job?.running ? (expandedJob = !expandedJob) : refresh(market, catchUp ? 'expand' : 'daily')
              "
              :title="
                job?.running
                  ? '查看进度'
                  : catchUp
                    ? '逐股补齐日线，耗时较长，可中止后继续'
                    : '更新' + labels[market]
              "
            >
              <RefreshCw :class="{ spin: job?.running }" />
              <span>{{ job?.running ? job.progress + '%' : catchUp ? '补齐日线' : '更新数据' }}</span>
            </button>
            <button
              class="btn primary sync-more"
              aria-label="更多更新选项"
              :aria-expanded="refreshMenu"
              @click="refreshMenu = !refreshMenu"
            >
              <ChevronDown />
              <i v-if="spaceHint" class="space-dot" title="数据盘可用空间偏少"></i>
            </button>
            <div class="sync-menu card" v-if="refreshMenu">
              <small v-if="spaceHint" class="space-caption">
                数据盘剩余 {{ spaceHint }}，扩充前请留足空间。
              </small>
              <small>更新范围</small>
              <button @click="refresh(market)">
                <RefreshCw />
                更新{{ labels[market] }}
                <span>增量</span>
              </button>
              <button @click="refresh('all')">
                <Globe2 />
                更新全部市场
              </button>
              <button v-if="active.id && !active.stale" @click="refresh(market, 'research')">
                <Newspaper />
                仅刷新资讯与公告
              </button>
              <button @click="refresh(market, 'cached')">
                <History />
                从本机缓存重算
              </button>
              <button @click="go('sources')">
                <DatabaseZap />
                数据源与扩充范围
                <ChevronRight class="push" />
              </button>
            </div>
          </div>
        </div>
      </header>
      <main id="workspace" :inert="!!(drawer || showSearch)">
        <div v-if="!home" class="empty app-loading">
          <template v-if="error && !isLoading">
            <WifiOff />
            <h2>本机服务暂不可用</h2>
            <p>{{ error }}</p>
            <button class="btn primary" @click="load()">
              <RefreshCw />
              重试连接
            </button>
          </template>
          <template v-else>
            <LoaderCircle class="spin" />
            <h3>正在读取本机研究库</h3>
          </template>
        </div>
        <div v-else :class="['content', { 'quote-workspace': page === 'terminal' }]">
          <div v-if="offline" class="hint caution between">
            <span class="rows">
              <WifiOff />
              本机服务已断开，页面保留上次数据。
            </span>
            <button class="link" @click="load()">重新连接</button>
          </div>
          <div v-if="showBar" class="between wrap section-switch">
            <MarketToggle dates />
            <small class="rows">
              <span class="dot" :class="active.stale ? 'warn' : 'brand'"></span>
              {{ navLabel }}
              <i class="split-line"></i>
              {{ active.currency }}
              <span>{{ active.clock.state }}</span>
            </small>
          </div>
          <div v-if="active.stale && page !== 'settings'" class="hint caution between wrap lag-note">
            <span class="rows">
              <TriangleAlert />
              <span v-if="catchUp">
                行情截至 {{ active.asOf }}，距 {{ active.clock.expected }} 收盘差
                {{ active.sessionsBehind }} 个交易日。逐股补齐可能较久，可中止后续传。
              </span>
              <span v-else>
                现有行情截至 {{ active.asOf }}，落后于该市场最近收盘 {{ active.clock.expected }}，请先更新。
              </span>
            </span>
            <button v-if="!job?.running" class="link" @click="refresh(market, catchUp ? 'expand' : 'daily')">
              {{ catchUp ? '补齐' + active.name + '日线' : '更新' + active.name }}
            </button>
            <button v-else class="link" @click="expandedJob = true">查看进度</button>
          </div>
          <div
            v-else-if="active.coverage?.provisional && page !== 'settings'"
            class="hint caution between wrap"
          >
            <span class="rows">
              <TriangleAlert />
              收盘数据待核对，本期只作观察，不生成正式首版。请在收盘 45 分钟后重新更新。
            </span>
            <button class="link" :disabled="job?.running" @click="refresh(market)">重新核对收盘</button>
          </div>
          <component v-if="active.id || noDataOK.includes(page)" :is="views[page]" />
          <EmptyMarket v-else />
          <footer class="disclaimer">
            <span>用于个人研究与模拟，历史表现不能预示未来收益。</span>
            <button v-if="active.id" @click="go('sources')" title="查看数据来源">
              {{ active.name }} · {{ dt(active.created) }} 生成
              <ChevronRight />
            </button>
          </footer>
        </div>
      </main>
    </div>
    <section class="job-box card" v-if="expandedJob && job" aria-live="polite">
      <div class="between">
        <h3 class="rows">
          <LoaderCircle v-if="job.running" class="spin brand" />
          <AlertCircle v-else-if="issues.length" class="warn" />
          <CircleCheck v-else class="brand" />
          {{ job.running && job.market ? labels[job.market] + ' · ' : '' }}{{ job.stage }}
        </h3>
        <button
          class="icon sm"
          @click="expandedJob = false"
          :aria-label="job.running ? '收起更新进度' : '关闭提示'"
        >
          <X />
        </button>
      </div>
      <div class="progress-track" v-if="job.running"><div :style="{ width: job.progress + '%' }"></div></div>
      <div v-if="job.running" class="between">
        <small>
          {{ job.progress }}%
          <span v-if="job.total && job.total > 1">· {{ job.completed }} / {{ job.total }}</span>
          · 可继续浏览
        </small>
        <button class="link" @click="cancelJob">停止更新</button>
      </div>
      <small v-if="job.running && job.barsMinutes">
        按近期速度，本市场剩余{{ job.mode === 'scan' ? '逐股查询' : '日线' }}约需 {{ job.barsMinutes }} 分钟
      </small>
      <p v-for="[key, msg] in issues" :key="key" class="warn small">
        {{ labels[key as keyof typeof labels] || '服务' }} · {{ msg }}
        <button
          v-if="msg.includes('扩充日线') && key in labels"
          class="link"
          @click="showSources(key as Market)"
        >
          打开数据中心
          <ChevronRight />
        </button>
      </p>
    </section>
    <StockDrawer v-if="drawer" />
    <SearchDialog v-if="showSearch" />
    <div class="toasts" aria-live="polite">
      <button v-for="n in notices" :key="n.id" @click="dismiss(n.id)" :class="n.type">
        <CircleCheck v-if="n.type === 'info'" />
        <AlertCircle v-else />
        {{ n.message }}
      </button>
    </div>
  </div>
</template>
