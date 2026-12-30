<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import {
  ArrowRight,
  CheckCheck,
  ChevronRight,
  Clock3,
  Download,
  LoaderCircle,
  RefreshCw,
  X,
} from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { dt, horizonName, pct, price, tone } from '../format'
import { active, horizon, market, time, version, inspectSorting } from '../state'
import {
  outcomes,
  editions,
  sources,
  counts,
  evidenceLabel,
  priceIssue,
  openingPrice,
  exportRows,
  marker,
  type Review,
  type EditionKey,
} from '../opening'

const props = defineProps<{ compact?: boolean; edition?: EditionKey; day?: string }>()
const emit = defineEmits<{ reviewed: [value: Review] }>()
const title = useId()
const dialog = ref<HTMLDialogElement>()
const shown = ref(false)
const loading = ref(false)
const error = ref('')
const requested = ref('')
const result = ref<Review>()
const comparing = ref(false)
const sourcesOpen = ref(false)
const tab = ref<EditionKey>('first')
const list = computed(() => result.value?.lists[tab.value])
const items = computed(() => list.value?.items || [])
const count = computed(() => counts(items.value))
const explanations = computed(() => items.value.filter((v) => priceIssue(v)))
const waiting = computed(() => result.value?.source === 'pending')
const showSources = computed(() => items.value.some((p) => !!p.evidence))
const reviewing = computed(() => sourcesOpen.value && showSources.value)
const cross = computed(() => {
  const rows = items.value.filter((p) => !!p.evidence)
  return {
    confirmed: rows.filter((p) => p.open != null && p.evidence?.quote != null && p.evidence?.daily != null)
      .length,
    conflicts: rows.filter((p) => p.result === 'conflict').length,
  }
})
const checkAt = computed(() => result.value?.checkAgain || result.value?.checkFrom)
const checkPaused = computed(() => !!checkAt.value && Date.parse(checkAt.value) > time.value.getTime())
const cooldown = computed(
  () => !!result.value?.retryAt && Date.parse(result.value.retryAt) > time.value.getTime(),
)
const change = computed(() => {
  const groups = result.value?.lists
  if (!groups?.latest) return ''
  const ids = new Set(groups.first.items.map((p) => p.symbol))
  const common = groups.latest.items.filter((p) => ids.has(p.symbol)).length
  return common === ids.size && common === groups.latest.items.length
    ? '两版股票相同'
    : '两版共有 ' + common + ' 只'
})
const detail = computed(() => {
  const p = count.value
  if (!p.funded) return '本版全部为观察项，落入区间也不计模拟成交。'
  if (waiting.value) return '待开盘后核对原定区间，盘中和收盘价不能替代开盘价。'
  const parts = ['原模拟 ' + p.funded + ' 只', '区间内 ' + p.eligible + ' 只']
  if (p.missed) parts.push('区间外 ' + p.missed + ' 只')
  if (p.blocked) parts.push('可能受限 ' + p.blocked + ' 只')
  if (p.unknown) parts.push('待核 ' + p.unknown + ' 只')
  return parts.join('，') + '。区间内也不能保证成交。'
})
let pending: AbortController | undefined
async function load(day = '', live: boolean | 'verify' = false, preferred: EditionKey = 'first') {
  pending?.abort()
  const req = new AbortController()
  pending = req
  requested.value = day
  error.value = ''
  loading.value = true
  comparing.value = live === 'verify'
  if (!live) {
    sourcesOpen.value = false
    result.value = undefined
    tab.value = preferred
  }
  try {
    const response = await api.opening(market.value, horizon.value, version.value, day, live, req.signal)
    if (req.signal.aborted) return
    if (response.id !== version.value) throw Error('数据已变更，请重新打开')
    if ('lists' in response) {
      result.value = response
      emit('reviewed', response)
      if (live === 'verify') sourcesOpen.value = true
      if (!response.lists[tab.value]) tab.value = 'first'
    } else result.value = undefined
  } catch (e) {
    if (!req.signal.aborted) error.value = e instanceof Error ? e.message : '开盘核对暂不可用'
  } finally {
    if (pending === req) {
      loading.value = false
      comparing.value = false
    }
  }
}
async function show() {
  shown.value = true
  await nextTick()
  dialog.value?.showModal()
  void load(props.day || '', false, props.edition)
}
defineExpose({ show })
function dismiss() {
  dialog.value?.close()
}
function inspectEntry() {
  dismiss()
  inspectSorting(market.value, horizon.value, 'entry')
}
function inspectPool() {
  const day = result.value?.day
  dismiss()
  inspectSorting(market.value, horizon.value, 'groups', day)
}
function clear() {
  pending?.abort()
  shown.value = false
  result.value = undefined
}
function save() {
  if (!result.value) return
  const r = result.value
  csv(
    '开盘核对-' + market.value + '-' + horizon.value + '日-' + r.day,
    [
      '市场',
      '周期',
      '信号日',
      '开盘日',
      '到期日',
      '版本',
      '发布时间',
      '量价方法',
      '排序',
      '证券代码',
      '名称',
      '名额类型',
      '信号日收盘价',
      '区间下沿',
      '区间上沿',
      '开盘价',
      '开盘涨跌幅（小数）',
      '核对结果',
      '来源',
      '最近查询时间',
      '复核状态',
      '快照开盘价',
      '快照异常',
      '日线开盘价',
      '日线异常',
      '日线复核时间',
      '核价说明',
      '开盘日除权线索来源',
      '当时采集时间',
      '日期类型',
      '日线开盘相同的早先日期',
    ],
    exportRows(r, market.value, horizon.value),
  )
}
watch([market, horizon, version], dismiss)
watch(time, (now, previous) => {
  if (!shown.value || !waiting.value || !result.value) return
  const at = Date.parse(result.value.opening)
  if (previous.getTime() < at && at <= now.getTime()) void load(result.value.day)
})
onBeforeUnmount(clear)
</script>
<template>
  <button type="button" :class="compact ? 'link launch' : 'btn sm tint'" aria-haspopup="dialog" @click="show">
    <CheckCheck v-if="!compact" />
    开盘核对
    <ChevronRight v-if="compact" />
  </button>
  <Teleport to="body">
    <dialog
      v-if="shown"
      ref="dialog"
      class="opening-review"
      :aria-labelledby="title"
      @click.self="dismiss"
      @close="clear"
      @keydown.stop
    >
      <article>
        <header class="between">
          <div>
            <span class="eyebrow">{{ active.name }} · {{ horizonName(horizon) }} {{ horizon }} 日</span>
            <h2 :id="title">首日开盘核对</h2>
          </div>
          <div class="rows">
            <button
              v-if="result"
              class="btn sm export"
              :disabled="loading"
              aria-label="导出开盘核对"
              title="导出该日的所有版本"
              @click="save"
            >
              <Download />
              <span>导出</span>
            </button>
            <button class="icon" aria-label="关闭开盘核对" @click="dismiss"><X /></button>
          </div>
        </header>
        <div role="alert" class="banner problem" v-if="error">
          {{ error }}
          <button v-if="!result" class="link" @click="load(requested)">重新读取</button>
        </div>
        <template v-if="result && list">
          <div class="line-up">
            <label>
              信号日
              <select
                :value="result.day"
                :disabled="loading"
                aria-label="选择信号日"
                @change="load(($event.target as HTMLSelectElement).value)"
              >
                <option v-for="d in result.dates" :key="d" :value="d">{{ d }}</option>
              </select>
            </label>
            <div class="rows timing">
              <Clock3 />
              {{ dt(result.opening) }} 开盘
              <ArrowRight />
              {{ result.expires }} 到期
            </div>
          </div>
          <div class="versions">
            <div v-if="result.lists.latest" class="switch" role="group" aria-label="选择发布版本">
              <button v-for="(name, k) in editions" :key="k" :aria-pressed="tab === k" @click="tab = k">
                {{ name }}
              </button>
            </div>
            <span v-else class="pill blue">发布首版</span>
            <span>{{ dt(list.created) }} 记录</span>
            <span v-if="change">{{ change }}</span>
          </div>
          <div v-if="result.online" class="banner action">
            <div>
              <b>
                {{ result.readAt ? '查询快照 ' + dt(result.readAt) : '可按需核对今日开盘价' }}
                <template v-if="result.checkedAt">· 日线 {{ dt(result.checkedAt) }}</template>
              </b>
              <p v-if="comparing" role="status">正在逐只核对两版候选的日线，请稍候。</p>
              <p v-else-if="result.checkStopped" class="mismatch" role="status">
                {{
                  result.checkStopped === 'time' ? '本次复核超时' : '日线来源暂不可用'
                }}，未查到的股票保留已有读数。可稍后重试。
              </p>
              <p v-else-if="result.checkFrom">
                点击复核才向 Yahoo 查询两版候选。冲突时暂停判定。仅在本次运行中暂存开盘信息。
              </p>
              <p v-else>向腾讯行情查询两版候选代码，报价可能延迟。不会发送持仓、预算或笔记。</p>
            </div>
            <div class="query-actions">
              <button class="btn primary sm" :disabled="loading || cooldown" @click="load(result.day, true)">
                <RefreshCw :class="{ spin: loading && !comparing }" />
                {{
                  loading && !comparing
                    ? '查询中'
                    : cooldown
                      ? dt(result.retryAt).slice(-5) + ' 后再查'
                      : result.readAt
                        ? '重新查询'
                        : '联网查开盘价'
                }}
              </button>
              <button
                v-if="result.checkFrom"
                class="btn sm tint"
                :disabled="loading || checkPaused"
                @click="load(result.day, 'verify')"
              >
                <LoaderCircle v-if="comparing" class="spin" />
                <CheckCheck v-else />
                {{
                  comparing
                    ? '核对中'
                    : checkPaused && checkAt
                      ? dt(checkAt).slice(-5) + ' 后复核'
                      : result.checkedAt
                        ? '再核对日线'
                        : '用日线复核'
                }}
              </button>
            </div>
          </div>
          <div class="summary" v-if="items.length">
            <div>
              <small>原模拟名额</small>
              <b>
                {{ count.funded }}
                <em>/ {{ items.length }}</em>
              </b>
            </div>
            <div>
              <small>仅观察</small>
              <b>
                {{ count.watch }}
                <em>只</em>
              </b>
            </div>
            <div>
              <small>开盘价可核</small>
              <b>
                {{ count.known }}
                <em>/ {{ items.length }}</em>
              </b>
            </div>
            <div>
              <small>落入区间</small>
              <b class="brand">
                {{ count.known ? count.inside : '—' }}
                <em v-if="count.known">/ {{ count.known }}</em>
              </b>
            </div>
          </div>
          <div class="compare-line" v-if="showSources">
            <div class="switch" role="group" aria-label="选择核对内容">
              <button :aria-pressed="!reviewing" @click="sourcesOpen = false">观察区间</button>
              <button :aria-pressed="reviewing" @click="sourcesOpen = true">报价来源</button>
            </div>
            <span class="rows" aria-live="polite">
              <CheckCheck />
              {{ result.source === 'daily' ? '两处相符' : '两源一致' }} {{ cross.confirmed }} /
              {{ items.length }}
              <b v-if="cross.conflicts" class="mismatch">冲突 {{ cross.conflicts }} 只</b>
            </span>
          </div>
          <div class="record" v-if="items.length">
            <div class="data-row caption">
              <span>候选股票</span>
              <span>原名额</span>
              <span>{{ reviewing ? '行情快照' : '开盘价 / 涨跌' }}</span>
              <span>
                {{ reviewing ? (result.source === 'daily' ? '本机日线' : 'Yahoo 日线') : '开盘观察区间' }}
              </span>
              <span>{{ reviewing ? '核对结果' : '位置' }}</span>
            </div>
            <div
              class="data-row symbol"
              :class="{ compared: reviewing, discrepancy: p.result === 'conflict' }"
              v-for="p in items"
              :key="p.symbol"
            >
              <div class="name">
                <b>{{ p.name }}</b>
                <small>{{ p.symbol }}</small>
              </div>
              <div class="tag" :class="{ brand: p.funded }">{{ p.funded ? '模拟' : '观察' }}</div>
              <template v-if="reviewing">
                <div class="price evidence">
                  <small>{{ result.source === 'daily' ? '快照' : '腾讯快照' }}</small>
                  <b v-if="p.evidence?.quote != null">{{ openingPrice(p.evidence.quote, market) }}</b>
                  <span v-else>
                    {{ p.evidence?.quoteIssue ? outcomes[p.evidence.quoteIssue] : '缺报价' }}
                  </span>
                </div>
                <div class="range evidence">
                  <small>{{ result.source === 'daily' ? '本机日线' : 'Yahoo 日线' }}</small>
                  <b v-if="p.evidence?.daily != null">{{ openingPrice(p.evidence.daily, market) }}</b>
                  <b v-else-if="!p.evidence && p.open != null">{{ openingPrice(p.open, market) }}</b>
                  <span v-else>
                    {{ p.evidence?.dailyIssue ? outcomes[p.evidence.dailyIssue] : '缺日线' }}
                  </span>
                </div>
              </template>
              <template v-else>
                <div class="price">
                  <b>
                    {{ openingPrice(p.open, market) }}
                  </b>
                  <small :class="tone(p.gap && Math.abs(p.gap) >= 0.00005 ? p.gap : 0)" v-if="p.open != null">
                    {{ pct(p.gap) }}
                  </small>
                  <small v-else>前收 {{ price(p.price, market) }}</small>
                </div>
                <div class="range">
                  <div
                    class="axis"
                    v-if="p.open != null"
                    :style="marker(p)"
                    :class="{ outside: p.result !== 'inside' }"
                    aria-hidden="true"
                  >
                    <i />
                    <u />
                  </div>
                  <div>{{ price(p.low, market) }} – {{ price(p.high, market) }}</div>
                </div>
              </template>
              <div class="status">
                <span
                  class="pill"
                  :class="{
                    positive: p.result === 'inside',
                    caution: !['inside', 'waiting', 'unread'].includes(p.result),
                  }"
                >
                  {{ outcomes[p.result] }}
                </span>
                <small v-if="reviewing" :class="{ mismatch: p.result === 'conflict' }">
                  {{ evidenceLabel(p, result.source) || '仅日线' }}
                </small>
              </div>
            </div>
          </div>
          <p v-else class="banner">这版没有符合条件的候选。</p>
          <section class="diagnosis" aria-label="核价说明" v-if="explanations.length">
            <div v-for="p in explanations" :key="p.symbol">
              <b>{{ p.name }}</b>
              <span>{{ priceIssue(p) }}</span>
              <small v-if="p.exDate">{{ p.exDate.source }} · {{ dt(p.exDate.observed, true) }} 采集</small>
            </div>
          </section>
          <p class="explain" v-if="items.length" aria-live="polite">{{ detail }}</p>
          <footer>
            <div class="foot-line">
              <span>
                {{ sources[result.source] }}
                <template v-if="result.source === 'daily'">· 数据截至 {{ result.through }}</template>
              </span>
              <span>时刻按北京时间显示</span>
              <button class="link" @click="inspectPool">
                全池分组
                <ChevronRight />
              </button>
              <button class="link" @click="inspectEntry">
                历史入场对照
                <ChevronRight />
              </button>
            </div>
            <p>
              {{
                result.source === 'pending'
                  ? '这里只显示开盘前留存的名单，开盘后可手动核对。'
                  : result.source === 'none' && !result.online
                    ? '如未取得当日日线，请先更新行情。'
                    : '开盘涨跌相对信号日收盘价。遇到缺价或价格口径变化，保留待核状态。'
              }}
              <template v-if="result.source === 'checked'">
                两源可能共享数据。时间为最近查询时间，来源缺价时保留此前有效读数。
                <template v-if="market === 'cn'">
                  沪深日线开盘若与近期同源开盘相同，且没有有效快照，区间暂不判断。
                </template>
              </template>
              <template v-else-if="result.source === 'daily' && showSources">
                本机日线可能来自同一份快照。
              </template>
              本页不下单，不改动首版复盘。个人设置变化可能使首页与发布名单不同。
            </p>
          </footer>
        </template>
        <div v-else-if="loading" class="empty">
          <LoaderCircle class="spin" />
          正在读取本机发布记录
        </div>
        <div v-else-if="!error" class="empty">本市场还没有盘前发布的完整计划。</div>
      </article>
    </dialog>
  </Teleport>
</template>

<style scoped>
.diagnosis {
  margin-block: 12px 4px;
  background: var(--flat);
  border-radius: 8px;
  padding: 9px 12px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--sub);
}
.diagnosis div + div {
  border-top: 1px solid var(--line);
  margin-top: 6px;
  padding-top: 6px;
}
.diagnosis b {
  color: var(--gold);
  margin-right: 7px;
}
.diagnosis small {
  margin-left: 7px;
  font-size: 11px;
  display: inline-block;
}
.launch {
  margin-left: 6px;
  color: var(--brand);
  font-size: inherit;
  padding: 2px 0 2px 11px;
  border-left: 1px solid var(--edge);
}
.launch:hover {
  color: var(--brand-strong);
  text-decoration: underline;
}
.launch .lucide {
  width: 12px;
  height: 12px;
}
.opening-review {
  padding: 0;
  margin: auto;
  width: min(780px, calc(100vw - 32px));
  max-width: none;
  max-height: calc(100dvh - 36px);
  background: var(--surface);
  color: var(--text);
  box-shadow: 0 24px 95px #071c3545;
  border: 0;
  border-radius: 18px;
  font-size: 13px;
  line-height: 1.55;
  overscroll-behavior: contain;
  font-variant-numeric: tabular-nums;
}
.opening-review::backdrop {
  background: var(--mask);
  backdrop-filter: blur(3px);
}
article {
  padding: 23px 25px 19px;
  display: grid;
  gap: 14px;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
h2 {
  font-size: 21px;
  letter-spacing: 0.02em;
  margin: 2px 0 0;
}
.eyebrow {
  color: var(--brand);
  font-size: 12px;
  font-weight: 600;
}
.line-up,
.versions,
.foot-line,
.summary,
.banner {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px 16px;
}
.line-up,
.banner,
.foot-line {
  justify-content: space-between;
}
.line-up,
.versions,
.tag,
.foot-line,
footer small {
  color: var(--sub);
  font-size: 12px;
}
label,
select,
.timing {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
select {
  font-size: 13px;
  font-weight: 540;
  padding: 6px 8px;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--edge);
  border-radius: 7px;
}
.timing .lucide {
  width: 15px;
  height: 15px;
}
.versions {
  gap: 6px 12px;
}
.switch {
  display: flex;
  background: var(--soft);
  padding: 3px;
  border-radius: 9px;
}
.switch button {
  padding: 5px 13px;
  border-radius: 6px;
  white-space: nowrap;
}
.switch button[aria-pressed='true'] {
  background: var(--surface);
  color: var(--brand);
  font-weight: 630;
  box-shadow: 0 1px 6px #102a431b;
}
.summary {
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 11px;
  padding: 13px 0;
  gap: 0;
}
.summary > div {
  flex: 1;
  padding: 0 18px;
}
.summary > div + div {
  border-left: 1px solid var(--edge);
}
small {
  display: block;
  font-size: 12px;
  color: var(--sub);
}
.summary b {
  display: block;
  color: var(--ink);
  font-weight: 640;
  font-size: 24px;
  line-height: 1.25;
  margin-top: 5px;
}
em {
  font-style: normal;
  color: var(--muted);
  font-weight: 450;
  font-size: 14px;
}
.brand,
.summary b.brand {
  color: var(--brand);
}
.data-row {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(112px, 1.3fr) 52px minmax(96px, 1fr) minmax(144px, 1.25fr) 100px;
  gap: 16px;
  min-height: 59px;
  padding: 6px 9px;
  border-bottom: 1px solid var(--line);
}
.data-row:hover {
  background: var(--flat);
}
.data-row > div:nth-child(n + 3),
.caption > span:nth-child(n + 3) {
  text-align: right;
}
.data-row > div:nth-child(4),
.caption > span:nth-child(4) {
  text-align: center;
}
.data-row b {
  font-weight: 610;
  color: var(--ink);
  font-size: 14px;
}
.caption {
  min-height: 34px;
  color: var(--sub);
  font-size: 12px;
  background: var(--soft);
  border-radius: 7px;
}
.symbol small {
  font-size: 11.5px;
}
.axis {
  height: 4px;
  position: relative;
  background: var(--edge);
  margin: 5px 9px 8px;
  border-radius: 4px;
}
.axis i {
  display: block;
  position: absolute;
  inset: 0 calc(100% - var(--hi)) 0 var(--lo);
  background: var(--brand);
  opacity: 0.34;
  border-radius: 5px;
}
.axis u {
  position: absolute;
  top: 50%;
  left: var(--point);
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--brand);
  transform: translate(-50%, -50%);
  box-shadow: 0 0 0 2px var(--surface);
}
.axis.outside u {
  background: var(--gold);
}
.compare-line,
.query-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.compare-line {
  justify-content: space-between;
  font-size: 12px;
  color: var(--brand);
}
.compare-line .lucide {
  width: 15px;
  height: 15px;
}
.mismatch,
.symbol.discrepancy small.mismatch {
  color: var(--gold);
}
.symbol.discrepancy {
  background: var(--gold-bg);
}
.evidence span {
  color: var(--sub);
  font-size: 12px;
}
.symbol .evidence small {
  display: none;
}
.status small {
  display: block;
  margin-top: 3px;
  color: var(--sub);
}
.action > div:first-child {
  flex: 1 1 327px;
}
.action {
  gap: 9px 12px;
  padding: 10px 12px;
}
.action .query-actions {
  row-gap: 6px;
}
.explain {
  font-size: 13px;
  font-weight: 540;
  color: var(--text);
}
.banner {
  font-size: 12px;
  padding: 13px 15px;
  border-radius: 10px;
  background: var(--brand-faint);
  color: var(--sub);
}
.banner b {
  font-size: 13px;
  color: var(--brand);
  font-weight: 570;
}
.banner.problem {
  background: var(--gold-bg);
  color: var(--gold);
}
footer {
  font-size: 12px;
  color: var(--sub);
  display: grid;
  gap: 4px;
}
.foot-line {
  font-weight: 560;
  color: var(--text);
}
@media (max-width: 720px) {
  .opening-review {
    width: calc(100vw - 16px);
    max-height: calc(100dvh - 20px);
    border-radius: 13px;
  }
  article {
    padding: 15px;
    gap: 12px;
  }
  .summary > div {
    padding: 0 9px;
  }
  .summary b {
    font-size: 20px;
  }
  .caption {
    display: none;
  }
  .data-row {
    grid-template-columns: 1fr 1fr auto;
    grid-template-areas: 'name price status' 'tag range range';
    gap: 8px;
    padding: 10px 2px;
    min-height: 77px;
  }
  .name {
    grid-area: name;
  }
  .tag {
    grid-area: tag;
  }
  .price {
    grid-area: price;
  }
  .status {
    grid-area: status;
    min-width: 90px;
  }
  .range {
    grid-area: range;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    font-size: 12px;
    gap: 7px;
    flex-wrap: wrap;
  }
  .range:before {
    content: '区间';
    color: var(--sub);
    font-size: 11px;
  }
  .range .axis {
    flex: auto;
    margin: 0;
    min-width: 42px;
  }
  .export span {
    display: none;
  }
  .query-actions {
    flex: 1 0 100%;
  }
  .compared {
    grid-template-areas: 'name name tag' 'price range status';
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  }
  .compared .tag {
    text-align: right;
  }
  .compared .evidence {
    display: grid;
    gap: 2px;
    justify-items: start;
    justify-content: start;
  }
  .compared .range:before {
    content: none;
  }
  .symbol .evidence small {
    display: block;
  }
  .action button {
    flex-grow: 1;
    min-height: 36px;
  }
}
@media (max-width: 480px) {
  .summary > div {
    flex: 0 1 50%;
    padding: 3px 12px;
  }
  .summary > div:nth-child(3) {
    border-left: 0;
  }
  .summary {
    gap: 5px 0;
    padding: 6px 0;
  }
  .summary b {
    font-size: 19px;
    margin-top: 1px;
  }
  h2 {
    font-size: 18px;
  }
  .versions .switch {
    flex: 1 0 100%;
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
  .data-row {
    grid-template-columns: minmax(80px, 1.15fr) minmax(62px, 1fr) auto;
    gap: 5px;
  }
  .data-row b {
    font-size: 13px;
  }
  .symbol small {
    font-size: 11px;
  }
  .symbol .pill {
    font-size: 11px;
    padding: 3px 6px;
  }
  .symbol .status {
    min-width: 76px;
  }
  .line-up .timing {
    font-size: 11.5px;
    gap: 5px;
  }
  .line-up .timing .lucide {
    width: 12px;
  }
  .range .axis {
    flex-basis: 100%;
    margin: 5px 0 1px;
    order: 2;
  }
  .range {
    gap: 3px 6px;
  }
  .launch {
    margin-left: 1px;
    padding-left: 5px;
  }
  .launch .lucide {
    display: none;
  }
}
</style>
