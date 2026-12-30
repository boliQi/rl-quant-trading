<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Archive,
  RefreshCw,
  X,
  ChevronRight,
  CloudDownload,
  Play,
  ExternalLink,
  TimerReset,
  TriangleAlert,
} from '@lucide/vue'
import {
  market,
  job,
  version,
  startTask,
  cancelJob,
  go,
  horizon,
  inspectHistory,
  openReplay,
  inspectJoint,
  filingRequest,
  rateRequest,
  terminalMode,
  expandedJob,
} from '../state'
import { resource } from '../data'
import { api } from '../api'
import { dt, labels, num } from '../format'
import type { LibraryAction, LibraryStudy } from '../types'

const { value: data, error, loading, retry } = resource(api.inventory)
const view = computed(() =>
  data.value?.id === version.value && data.value?.market === market.value ? data.value : null,
)
const tab = ref<'资料更新' | '本机回测'>('资料更新')
const selected = ref<LibraryAction>()
const periods = ref(180)
const spans = computed(() =>
  selected.value === 'notices'
    ? [30, 90, 180, 365]
    : selected.value === 'activity'
      ? [20, 60, 120, 260, 750]
      : [],
)
const working = ref(false)
const local = computed(() => tab.value === '本机回测')
const unit = computed(() => (market.value === 'hk' ? '周' : '日'))
const running = computed(() =>
  job.value?.mode === 'library' && job.value.market === market.value && job.value.running ? job.value : null,
)
const names: Record<LibraryAction, string> = {
  notices: '历史公告',
  archive: '个股长历史',
  indices: '指数行情',
  activity: '交易统计',
  rates: '利率与汇率',
  study: '跨年代回测',
  joint: '双周期组合',
  events: '披露后表现',
  filing_study: '公告分类对照',
  sorting: '量价排序对照',
  sorting_reports: '财报增量对照',
  sorting_sessions: '隔夜与日内对照',
  sorting_outcomes: '命中与收益检验',
  rank_stability: '排名稳定性',
}
const groups = ['archive', 'notices', 'indices', 'activity', 'rates'] as const
const studies: LibraryStudy[] = ['study', 'joint', 'events', 'filing_study']
const steps: Record<LibraryStudy, string> = {
  study: '滚动训练与多起点检验',
  joint: '短期与长期共用资金',
  events: '比较披露后 5 日和 63 日涨跌',
  filing_study: '按公告主题对照 1、5、20、63 日走势',
}
const feed = computed(() => ({ cn: '融资融券', hk: '申报淡仓', us: '场外卖空成交' })[market.value])
const descriptions = computed<Record<LibraryAction, string>>(() => ({
  sorting: '按三个股票范围比较各方法，离线重算两个持有期及短期换手。',
  sorting_reports: '按实际披露日期比较盈利质量、增长和两者合用对排名的影响。',
  sorting_sessions: '比较隔夜和日内信号，分开核算下单前的跳空与持有期涨跌。',
  sorting_outcomes: '比较扣费后赚钱并跑赢指数的次数、最差样本与组合回撤，按相近的波动和成交额再做一次检验。',
  rank_stability: '保持训练资料与规则不变，仅改变树模型抽取特征时的随机种子，复算两种持有期的名次。',
  rates:
    '联网更新三地共用的利率、国债收益率和参考汇率。更新后，前台每日刷新会一并核对，按北京时间每天最多自动检查一次。查看历史环境对照还需要本机的指数行情。',
  notices:
    '按北京时间往前补齐公告标题和链接。复用已核对日期，重试不完整页。不会把今天下载的材料当成过去已知的消息。',
  archive:
    '核对历史基准与成分股，按同一来源的复权记录接续个股日线。仍有缺口时按股票联网补查。资料分批保存，可停止后续传。完成后可在「本机回测」使用。',
  indices: '按指数单独核对长期日线，保留较长版本。个股回测用的历史基准在「个股长历史」内单独维护。',
  activity:
    '复用可用期次，再向来源补查' +
    feed.value +
    '，最新一期会重新核对。若部分来源尚未发布，当期仍会显示缺项。',
  study:
    '按本机已有的历史样本分别训练和检验 5 日、63 日策略，包含成本压力和错开起点对照。耗时取决于证券数量与年份。',
  joint: '用历史成分重新训练两种周期，并比较不同的资金比例、调仓起点与交易成本。',
  events: '只用本机已有的交易披露和行情，保留信息可见时间差。检验披露之后的市场表现，不能据此推断因果。',
  filing_study:
    '按本机最近一年公告及个股行情，合并同一股票在两次收盘之间的文件。仅作事后比较，不把补录时间当作历史信号。',
}))
const lines = computed(() => {
  const d = view.value
  if (!d) return []
  if (local.value)
    return studies.map((key) => {
      const r = d.reports[key]
      return {
        key,
        detail: steps[key],
        amount: r.asOf || '未生成',
        state: r.stale ? '资料已变动' : r.asOf ? (r.asOf === d.asOf ? '与本期一致' : '较行情滞后') : '待检验',
        warn: r.stale || r.asOf !== d.asOf,
        title: r.created ? '上次生成 ' + dt(r.created, true) : '',
      }
    })
  const n = d.filings,
    a = d.archive,
    i = d.indices,
    t = d.activity
  const info = {
    rates: {
      amount: (d.rates?.count ?? 0) + ' 条序列',
      detail: d.rates?.total
        ? '三地共用 · ' + num(d.rates.total, 0) + ' 个读数'
        : '三地共用 · 利率、国债及参考汇率',
      warn: !!d.rates?.failure || !d.rates?.count,
      state: d.rates?.failure ? '上次更新失败' : d.rates?.count ? '上次核对 ' + d.rates.attempt : '待更新',
      title: d.rates?.fetched ? '最近完整更新 ' + dt(d.rates.fetched, true) : '',
    },
    archive: {
      amount: num(a.current, 0) + ' / ' + num(a.total, 0) + ' 只',
      detail: '同日有效成交股 · ' + num(a.bars, 0) + ' 根归档日线',
      warn: !a.aligned || a.current !== a.total,
      state: !a.aligned
        ? '基准待对齐'
        : a.total !== a.current
          ? '待补 ' + (a.total - a.current) + ' 只'
          : '同日已对齐',
      title: '只统计通过收盘核对的长历史库记录，图表还可能显示本期无成交股票的历史。',
    },
    notices: {
      amount: num(d.indexed, 0) + ' 条',
      detail: n ? n.from + ' 至 ' + n.to + ' · ' + n.days + ' 天' : '按本机名录索引的公开标题',
      warn: !n || !!(n.missing + n.partial),
      state: n
        ? n.partial + n.missing
          ? '缺 ' + n.missing + ' 天 · 部分 ' + n.partial + ' 天'
          : '日期连续'
        : '待建索引',
      title: n ? '最近核对 ' + dt(n.fetched, true) + '，日期连续只表示每日均已查询。' : '',
    },
    indices: {
      amount: i.count + ' / ' + i.total + ' 个',
      detail: '同日指数收盘记录',
      warn: i.count !== i.total,
      state: i.count === i.total ? '同日已对齐' : '待补 ' + (i.total - i.count) + ' 个',
      title: '',
    },
    activity: {
      amount: t.count + ' 期',
      detail: feed.value + (t.through ? ' · ' + t.from + ' 至 ' + t.through : ''),
      warn: t.partial > 0 || t.breaks > 0 || !t.count,
      state:
        [t.partial ? t.partial + ' 期有缺项' : '', t.breaks ? t.breaks + ' 处间隔' : '']
          .filter(Boolean)
          .join(' · ') || (t.count ? '可查询' : '待更新'),
      title: '',
    },
  }
  return groups.map((key) => ({ key, ...info[key] }))
})
function inspect(k: LibraryAction) {
  if (k === 'rates') {
    rateRequest.value = true
    go('events')
    return
  }
  if (k === 'study') inspectHistory(market.value, horizon.value)
  else if (k === 'joint') inspectJoint(market.value)
  else if (k === 'notices' || k === 'filing_study') {
    filingRequest.value = k === 'notices' ? 'list' : 'study'
    go('events')
  } else {
    terminalMode.value =
      k === 'events' ? 'disclosure' : k === 'activity' ? 'activity' : k === 'indices' ? 'index' : 'quote'
    go('terminal')
  }
}
function choose(k: LibraryAction) {
  if (running.value?.action === k) {
    expandedJob.value = true
    return
  }
  selected.value = selected.value === k ? undefined : k
  periods.value = k === 'notices' ? 180 : k === 'activity' ? 60 : 0
}
watch([market, version, tab], () => (selected.value = undefined))
watch(
  () => job.value?.running,
  (now, before) => {
    if (before && !now) retry()
  },
)
async function run() {
  if (!selected.value || !view.value || working.value || job.value?.running) return
  const action = selected.value,
    span = periods.value,
    m = market.value,
    id = view.value.id
  working.value = true
  try {
    await startTask(() => api.maintain(m, action, span, id))
    if (job.value?.running) selected.value = undefined
  } finally {
    working.value = false
  }
}
</script>
<template>
  <section class="card storage" aria-label="历史库管理">
    <header>
      <h3 class="title-icon">
        <Archive />
        历史库管理
      </h3>
      <div class="choices" role="group" aria-label="历史库操作">
        <button
          v-for="name in ['资料更新', '本机回测'] as const"
          :key="name"
          :aria-pressed="tab === name"
          @click="tab = name"
        >
          {{ name }}
        </button>
      </div>
      <small>{{ labels[market] }} · 行情 {{ view?.asOf || '核对中' }}</small>
      <button class="link" @click="openReplay(market)">历史回放</button>
      <button
        class="icon sm"
        :disabled="loading"
        @click="retry"
        aria-label="重新读取历史库状态"
        title="重新读取历史库状态"
      >
        <RefreshCw :class="{ spin: loading }" />
      </button>
    </header>
    <div class="summary" v-if="running" role="status">
      <button class="link" @click="expandedJob = true">
        <TimerReset />
        {{ running.stage }} · {{ running.progress }}%
        <ChevronRight />
      </button>
      <progress max="100" :value="running.progress" aria-label="资料任务进度" />
      <button class="link" @click="cancelJob">停止任务</button>
    </div>
    <div v-if="error" class="summary bad">
      {{ error }}
      <button class="link" @click="retry">重试</button>
    </div>
    <template v-else-if="view">
      <div
        class="summary bad"
        v-if="local && (!view.archive.aligned || view.archive.current < view.archive.total)"
      >
        <TriangleAlert />
        {{
          view.archive.aligned ? '长历史库尚未覆盖全部当日有效成交股。' : '本机长历史基准与收盘日尚未对齐。'
        }}
        <button class="link" @click="tab = '资料更新'">查看资料更新</button>
      </div>
      <div class="records" :class="{ local }">
        <article v-for="row in lines" :key="row.key" :class="{ expanded: selected === row.key }">
          <div class="record">
            <button
              class="name"
              :title="'打开' + names[row.key]"
              :aria-label="'查看' + names[row.key]"
              @click="inspect(row.key)"
            >
              {{ names[row.key] }}
              <ExternalLink />
            </button>
            <b>{{ row.amount }}</b>
            <span class="detail" :title="row.title">{{ row.detail }}</span>
            <span class="indicator" :class="{ bad: row.warn }" :title="row.title">{{ row.state }}</span>
            <button
              class="btn sm"
              @click="choose(row.key)"
              :aria-label="'配置' + names[row.key]"
              :aria-expanded="selected === row.key"
            >
              {{
                running?.action === row.key
                  ? '查看进度'
                  : selected === row.key
                    ? '收起'
                    : local
                      ? '重算'
                      : '更新'
              }}
              <ChevronRight :class="{ rotated: selected === row.key }" />
            </button>
          </div>
          <div class="form" v-if="selected === row.key">
            <div class="instruction">
              <strong>
                {{ local ? '离线检验' : '联网补充' }} · {{ labels[market] }} · {{ names[selected] }}
              </strong>
              <p>{{ descriptions[selected] }}</p>
              <small v-if="local">
                完成并核对行情版本后才替换对应报告。中途停止保留旧报告，重新运行需从头计算。
              </small>
              <small v-else-if="selected === 'archive' || selected === 'notices'">
                初次补齐可能需要数小时。已下载的分段可以复用。本机所在磁盘剩余
                {{ num(view.free / 1024 ** 3, 1) }} GB。
              </small>
            </div>
            <div class="field">
              <select v-if="spans.length" v-model="periods" :aria-label="names[selected] + '时间范围'">
                <option v-for="n in spans" :value="n" :key="n">
                  {{ n === 750 ? '最多' : '近' }} {{ n }} {{ selected === 'notices' ? '天' : unit }}
                </option>
              </select>
              <button class="btn primary sm" @click="run" :disabled="working || job?.running">
                <Play v-if="local" />
                <CloudDownload v-else />
                {{ job?.running ? '已有任务运行中' : local ? '开始回测' : '开始更新' }}
              </button>
              <button class="icon sm" aria-label="收起历史库配置" @click="selected = undefined"><X /></button>
            </div>
          </div>
        </article>
      </div>
      <footer>
        <small v-if="local">
          日期为报告采用的行情截止日。较早的历史样本可能已停止更新，具体检验区间见各份报告。重算不改动已保存计划。
        </small>
        <small v-else>
          以上任务按市场手动执行，独立于每日更新。归档日期连续不代表所有证券都有公告。点名称打开对应页面。
        </small>
      </footer>
    </template>
    <div v-else class="summary">{{ loading ? '正在核对本机档案…' : '行情版本已变化，请重新读取状态。' }}</div>
  </section>
</template>
<style scoped src="./library-panel.css"></style>
