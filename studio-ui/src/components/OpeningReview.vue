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
import { dt, horizonName, num, pct, price, tone } from '../format'
import { active, horizon, market, time, version, inspectSorting } from '../state'
import {
  outcomes,
  editions,
  sources,
  counts,
  exportRows,
  marker,
  type Review,
  type EditionKey,
} from '../opening'

defineProps<{ compact?: boolean }>()
const title = useId()
const dialog = ref<HTMLDialogElement>()
const shown = ref(false)
const loading = ref(false)
const error = ref('')
const requested = ref('')
const result = ref<Review>()
const tab = ref<EditionKey>('first')
const list = computed(() => result.value?.lists[tab.value])
const items = computed(() => list.value?.items || [])
const count = computed(() => counts(items.value))
const waiting = computed(() => result.value?.source === 'pending')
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
async function load(day = '', live = false) {
  pending?.abort()
  const req = new AbortController()
  pending = req
  requested.value = day
  error.value = ''
  loading.value = true
  if (!live) {
    result.value = undefined
    tab.value = 'first'
  }
  try {
    const response = await api.opening(market.value, horizon.value, version.value, day, live, req.signal)
    if (req.signal.aborted) return
    if (response.id !== version.value) throw Error('数据已变更，请重新打开')
    if ('lists' in response) {
      result.value = response
      if (!response.lists[tab.value]) tab.value = 'first'
    } else result.value = undefined
  } catch (e) {
    if (!req.signal.aborted) error.value = e instanceof Error ? e.message : '开盘核对暂不可用'
  } finally {
    if (pending === req) loading.value = false
  }
}
async function show() {
  shown.value = true
  await nextTick()
  dialog.value?.showModal()
  void load()
}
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
          <div class="record" v-if="items.length">
            <div class="data-row caption">
              <span>候选股票</span>
              <span>原名额</span>
              <span>开盘价 / 涨跌</span>
              <span>开盘观察区间</span>
              <span>位置</span>
            </div>
            <div class="data-row symbol" v-for="p in items" :key="p.symbol">
              <div class="name">
                <b>{{ p.name }}</b>
                <small>{{ p.symbol }}</small>
              </div>
              <div class="tag" :class="{ brand: p.funded }">{{ p.funded ? '模拟' : '观察' }}</div>
              <div class="price">
                <b>
                  {{
                    market === 'us' &&
                    p.open != null &&
                    Math.abs(p.open * 100 - Math.round(p.open * 100)) > 1e-6
                      ? num(p.open, 4)
                      : price(p.open, market)
                  }}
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
              </div>
            </div>
          </div>
          <p v-else class="banner">这版没有符合条件的候选。</p>
          <p class="explain" v-if="items.length" aria-live="polite">{{ detail }}</p>
          <div v-if="result.online" class="banner action">
            <div>
              <b>{{ result.readAt ? '查询于 ' + dt(result.readAt) : '可按需核对今日开盘价' }}</b>
              <p>向腾讯行情查询两版候选代码，报价可能延迟。不会发送持仓、预算或笔记。</p>
            </div>
            <button class="btn primary sm" :disabled="loading || cooldown" @click="load(result.day, true)">
              <RefreshCw :class="{ spin: loading }" />
              {{
                loading
                  ? '查询中'
                  : cooldown
                    ? dt(result.retryAt).slice(-5) + ' 后再查'
                    : result.readAt
                      ? '重新查询'
                      : '联网查开盘价'
              }}
            </button>
          </div>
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
