<script setup lang="ts">
import { computed, ref, shallowRef, watch, defineAsyncComponent } from 'vue'
import { ArrowDownToLine, ChevronDown, ChevronRight, Info, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { message } from '../state'
import { labels, pct, tone, shortDate } from '../format'
import type { Market, Horizon } from '../types'
import type { Window } from '../marketImpact'
import { profile, validate, legs, segments, type SessionData, type Totals } from '../sessionMoves'
import MoveChart from './MoveChart.vue'

const MarketImpact = defineAsyncComponent(() => import('./MarketImpact.vue'))
const BasketTrial = defineAsyncComponent(() => import('./BasketTrial.vue'))
const props = defineProps<{
  m: Market
  version: number
  symbols: string[]
  selected: string
  asOf: string
  h: Horizon
  trial?: boolean
}>()
const lens = ref<'parts' | 'impact' | 'basket'>(
  props.trial && props.symbols.length === 5 ? 'basket' : 'parts',
)
defineEmits<{ study: [] }>()
const data = shallowRef<SessionData>()
const error = ref('')
const attempt = ref(0)
const n = ref(60)
const span = ref<Window>(props.h === '5' ? 5 : 63)
const index = ref(true)
const chosen = ref(props.selected)
const daily = ref(false)
const horizons = [20, 60, 120]
const overview = computed(() => data.value?.items.map((item) => profile(data.value!, item, n.value)) || [])
const current = computed(
  () => overview.value.find((r) => r.item.symbol === chosen.value) ?? overview.value[0],
)
const facts = computed(() => current.value?.history.slice().reverse() || [])
const hasMissing = computed(() => overview.value.some((r) => !r.full))
const issues = computed(() => {
  const reasons = new Map<string, number>()
  for (const row of current.value?.history || []) {
    if (!row.daily) reasons.set(row.note, (reasons.get(row.note) || 0) + 1)
  }
  return [...reasons].map(([r, c]) => r + ' ' + c + ' 日').join('、')
})
const insight = computed(() => {
  const r = current.value
  const x = r?.accumulated
  if (!r || !x) return ''
  if (Math.abs(x.total) < 0.00005) return '可比交易日的合计涨跌接近零。'
  if (Math.abs(x.gap - x.session) < 0.001) return '隔夜与日内的累计变化相近。'
  const kind = Math.sign(x.total) * (x.gap - x.session) > 0 ? '隔夜' : '日内'
  const second = kind === '隔夜' ? '日内' : '隔夜'
  const verb = x.total > 0 ? '上涨' : '下跌'
  const against = x.gap * x.session < 0
  return (
    (r.full ? '这段时间的' : '可比日的') +
    verb +
    '主要来自' +
    kind +
    (against ? '，' + second + '走势抵消了部分' + (x.total > 0 ? '涨幅' : '跌幅') + '。' : '。')
  )
})
watch(
  attempt,
  async (_, __, onCleanup) => {
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    data.value = undefined
    error.value = ''
    try {
      const got = await api.sessionMoves(props.m, props.symbols, props.version, ac.signal)
      if (ac.signal.aborted) return
      validate(got, props.m, props.version, props.symbols)
      if (got.asOf !== props.asOf) throw new Error('行情日期已变化，请重新打开涨跌拆解')
      data.value = got
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    }
  },
  { immediate: true },
)
watch([n, chosen], () => {
  daily.value = false
})
function columns(t: Totals | null) {
  return [t?.gap, t?.session, t?.total, t?.index]
}
function download() {
  if (!data.value) return
  csv(
    ['涨跌拆解', labels[props.m], props.asOf, n.value + '日'].join('-'),
    [
      '市场',
      '证券代码',
      '名称',
      '行情日',
      '日线来源',
      '窗口交易日',
      '配对日数',
      '昨收日期',
      '交易日',
      '隔夜',
      '日内',
      '合计',
      data.value.index.name,
      '累计隔夜',
      '累计日内',
      '累计合计',
      '同日指数累计',
      '备注',
    ],
    overview.value.flatMap((s) =>
      s.history.map((r) => [
        labels[props.m],
        s.item.symbol,
        s.item.name,
        props.asOf,
        s.item.source,
        n.value,
        s.count,
        r.previous,
        r.day,
        ...columns(r.daily),
        ...columns(r.running),
        r.note,
      ]),
    ),
  )
}
</script>
<template>
  <div class="empty" v-if="error">
    <TriangleAlert />
    <p>{{ error }}</p>
    <button class="btn" @click="attempt++">重试拆解</button>
  </div>
  <div class="empty" v-else-if="!data || !current">
    <LoaderCircle class="spin" />
    正在匹配本机日线
  </div>
  <template v-else>
    <div class="mode" role="group" aria-label="拆解方式">
      <button :aria-pressed="lens === 'parts'" @click="lens = 'parts'">隔夜与日内</button>
      <button :aria-pressed="lens === 'impact'" @click="lens = 'impact'">大盘影响</button>
      <button v-if="data.items.length === 5" :aria-pressed="lens === 'basket'" @click="lens = 'basket'">
        五股试算
      </button>
    </div>
    <MarketImpact v-if="lens === 'impact'" v-model:symbol="chosen" v-model:days="span" :data="data" />
    <BasketTrial v-else-if="lens === 'basket'" :data="data" />
    <template v-else>
      <div class="tools between wrap">
        <div role="group" aria-label="涨跌拆解区间" class="days">
          <button v-for="k in horizons" :key="k" :aria-pressed="n === k" @click="n = k">{{ k }} 日</button>
        </div>
        <div class="rows actions">
          <label>
            <input type="checkbox" v-model="index" />
            对比{{ data.index.name }}
          </label>
          <button class="btn" @click="download">
            <ArrowDownToLine />
            导出逐日
          </button>
        </div>
      </div>

      <div class="move-layout" :class="{ one: overview.length === 1 }">
        <div class="overview">
          <div class="headline between">
            <h3>{{ overview.length > 1 ? '候选股' : '个股' }}区间涨跌</h3>
            <small>{{ shortDate(current.history[0].day) }} – {{ shortDate(data.asOf) }}</small>
          </div>
          <div class="move-line fields">
            <span>股票</span>
            <span v-for="k in legs" :key="k">{{ segments[k] }}</span>
            <span>配对日</span>
          </div>
          <button
            v-for="r in overview"
            :key="r.item.symbol"
            :aria-pressed="chosen === r.item.symbol"
            :title="r.item.name + ' · ' + r.item.symbol + ' · 可比 ' + r.count + ' / ' + n + ' 日'"
            @click="chosen = r.item.symbol"
            class="move-line stock"
          >
            <span class="name">
              <b class="ellipsis">{{ r.item.name }}</b>
              <small class="ellipsis">{{ r.item.symbol }}</small>
            </span>
            <span v-for="k in legs" :key="k" :class="[k, tone(r.accumulated?.[k])]">
              {{ pct(r.accumulated?.[k]) }}
            </span>
            <span :class="{ warn: !r.full }">
              {{ r.count }}
              <small v-if="!r.full">/{{ n }}</small>
            </span>
          </button>
          <p class="sub" v-if="hasMissing">
            每只股票只累计相邻且有效的交易日，覆盖不足 90% 时留空。各股有效日期可能不同。
          </p>
          <div v-if="overview.length === 1" class="terms">
            <div>
              <strong>隔夜</strong>
              <span>前一交易日收盘至当日开盘</span>
            </div>
            <div>
              <strong>日内</strong>
              <span>当日开盘至当日收盘</span>
            </div>
            <div>
              <strong>合计</strong>
              <span>两段按复利合并的涨跌</span>
            </div>
          </div>
        </div>
        <section class="history">
          <div class="between wrap title">
            <h3 class="ellipsis">{{ current.item.name }}</h3>
            <small>{{ current.item.symbol }} · {{ current.item.source || '暂无日线' }}</small>
          </div>
          <MoveChart :series="current" :index="data.index.name" :show-index="index" />
          <div class="after">
            <p v-if="insight">{{ insight }}</p>
            <p v-if="!current.full" class="warn">
              {{ current.count }} / {{ n }} 日可配对{{ issues ? '，' + issues : '' }}。{{
                current.covered ? '只累计可比日，不含浅色空档。' : '缺少完整区间或覆盖不足，仅显示逐日变化。'
              }}
            </p>
            <p v-if="index && current.comparable < current.count" class="warn">
              部分配对日缺少指数，指数累计留空。
            </p>
          </div>
        </section>
      </div>
      <div class="details between wrap">
        <span>
          可比 {{ current.count }} 日 · 复权变化 {{ current.adjusted }} 日 · 另有开盘和收盘报价可核对
          {{ current.checked }} 日
        </span>
        <button class="link" :aria-expanded="daily" @click="daily = !daily">
          {{ daily ? '收起' : '查看' }}逐日明细
          <ChevronDown :class="{ turn: daily }" />
        </button>
      </div>
      <div class="table-box" role="region" tabindex="0" aria-label="逐日涨跌拆解" v-if="daily">
        <table>
          <thead>
            <tr>
              <th>当日</th>
              <th>昨收日期</th>
              <th>隔夜</th>
              <th>日内</th>
              <th>合计</th>
              <th>{{ data.index.name }}</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in facts" :key="r.day">
              <th>{{ r.day }}</th>
              <td>{{ shortDate(r.previous) }}</td>
              <td v-for="k in legs" :key="k" :class="tone(r.daily?.[k])">{{ pct(r.daily?.[k]) }}</td>
              <td>{{ pct(r.daily?.index) }}</td>
              <td :class="{ warn: !r.daily }">{{ r.note || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer>
        <p>
          <Info />
          <span>
            隔夜按昨收至今开，日内按今开至今收。两段按复利合并。个股采用日线复权口径，指数为价格变化。历史涨跌未扣费用，当天开盘前的跳空不计入当日开盘买入后的收益。
          </span>
        </p>
        <button class="link" @click="$emit('study')">
          查看时段检验
          <ChevronRight />
        </button>
      </footer>
    </template>
  </template>
</template>
<style scoped>
.mode {
  display: flex;
  gap: 21px;
  align-items: center;
  border-bottom: 1px solid var(--edge);
  margin: 0 0 12px;
}
.mode button {
  position: relative;
  padding: 3px 2px 10px;
  font-weight: 560;
  color: var(--sub);
  font-size: 13px;
}
.mode button[aria-pressed='true'] {
  color: var(--brand);
}
.mode button[aria-pressed='true']::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: currentColor;
}
.tools {
  gap: 8px;
  background: var(--flat);
  padding: 10px 13px;
  border: 1px solid var(--line);
  border-radius: 11px;
}
.days {
  display: flex;
  align-items: center;
  gap: 3px;
}
.days button {
  border-radius: 7px;
  color: var(--sub);
  font-size: 12.5px;
  padding: 6px 15px;
  min-height: 32px;
  white-space: nowrap;
}
.days button[aria-pressed='true'] {
  background: var(--brand);
  color: var(--surface);
  font-weight: 590;
}
.actions {
  gap: 17px;
}
.actions label {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sub);
  font-size: 12px;
  cursor: pointer;
}
input {
  width: 15px;
  height: 15px;
  accent-color: var(--brand);
}
.btn {
  font-size: 12px;
}
.move-layout {
  display: grid;
  grid-template-columns: minmax(0, 0.94fr) minmax(0, 1.06fr);
  gap: 26px;
  padding: 20px 0;
}
.overview,
.history {
  min-width: 0;
}
.headline,
.title {
  gap: 8px;
  margin-bottom: 13px;
}
h3 {
  font-size: 15px;
  color: var(--ink);
}
small {
  font-size: 12px;
  color: var(--sub);
}
.move-line {
  display: grid;
  grid-template-columns: minmax(80px, 1.6fr) repeat(3, minmax(62px, 1fr)) minmax(48px, 0.68fr);
  gap: 4px;
  align-items: center;
  padding: 8px 11px;
  text-align: right;
  width: 100%;
}
.move-line > :first-child {
  text-align: left;
}
.fields {
  background: var(--soft);
  border-radius: 8px 8px 0 0;
  font-size: 12px;
  color: var(--sub);
}
.stock {
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  position: relative;
  min-height: 61px;
}
.stock:hover {
  background: var(--hover);
}
.stock[aria-pressed='true'] {
  background: var(--brand-faint);
}
.stock[aria-pressed='true']:before {
  content: '';
  height: 62%;
  width: 3px;
  position: absolute;
  left: 0;
  top: 19%;
  border-radius: 0 2px 2px 0;
  background: var(--brand);
}
.name,
.name .ellipsis {
  display: block;
  min-width: 0;
}
.name b {
  font-size: 13px;
  color: var(--ink);
  font-weight: 600;
}
.name small {
  font-size: 11.5px;
  margin-top: 1px;
}
.stock > span {
  white-space: nowrap;
}
.stock .total {
  font-weight: 640;
}
.stock > span:last-child {
  font-size: 12px;
}
.stock > span:last-child small {
  font-size: 10px;
  color: inherit;
}
.warn {
  color: var(--gold);
}
.terms {
  margin-top: 15px;
  display: grid;
  gap: 8px;
}
.terms div {
  background: var(--flat);
  display: flex;
  gap: 18px;
  border: 1px solid var(--line);
  padding: 12px 14px;
  border-radius: 8px;
  font-size: 12px;
  color: var(--sub);
}
.terms strong {
  color: var(--text);
  font-weight: 620;
}
.after {
  border-radius: 8px;
  font-size: 12px;
  background: var(--brand-faint);
  color: var(--brand-strong);
  padding: 10px 12px;
  margin-top: 5px;
}
.after:has(.warn) {
  background: var(--gold-bg);
}
.after:empty {
  display: none;
}
.after p + p {
  margin-top: 3px;
}
.sub {
  margin-top: 12px;
  font-size: 12px;
  color: var(--sub);
}
.details,
footer {
  border-top: 1px solid var(--line);
  padding-top: 12px;
  color: var(--sub);
  font-size: 12px;
  gap: 6px 12px;
}
.turn {
  transform: rotate(180deg);
}
.table-box {
  overflow: auto;
  max-height: 279px;
  margin: 11px 0 5px;
}
th,
td {
  text-align: right;
  white-space: nowrap;
  font-size: 12px;
  padding: 9px 12px;
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}
th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
  text-align: left;
}
thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--soft);
}
thead th:first-child {
  z-index: 3;
}
td:last-child {
  text-align: left;
  font-size: 11px;
}
footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  margin-top: 11px;
  line-height: 1.7;
}
footer p {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  flex: 1 0 min(460px, 100%);
}
footer svg {
  width: 15px;
  height: 15px;
  color: var(--brand);
  flex-shrink: 0;
  margin-top: 3px;
}
@media (max-width: 960px) {
  .move-layout {
    gap: 18px;
    grid-template-columns: minmax(0, 1fr);
  }
  .terms {
    display: none;
  }
  .stock {
    min-height: 47px;
    padding-block: 6px;
  }
}
@media (max-width: 540px) {
  .tools {
    gap: 7px 8px;
    padding: 8px;
  }
  .actions {
    gap: 8px;
    justify-content: space-between;
    flex: 1;
  }
  .days {
    justify-content: space-between;
  }
  .days button {
    padding-inline: 8px;
    font-size: 12px;
  }
  .actions label {
    white-space: nowrap;
    font-size: 11px;
  }
  .actions .btn {
    font-size: 11px;
    padding: 6px 9px;
  }
  .move-layout {
    padding-block: 14px;
  }
  .move-line {
    grid-template-columns: minmax(66px, 1.3fr) repeat(3, minmax(44px, 1fr)) minmax(34px, 0.67fr);
    gap: 3px;
    padding-inline: 7px;
    font-size: 11.5px;
  }
  .move-line .name b {
    font-size: 12px;
  }
  .move-line .name small,
  .stock > span:last-child {
    font-size: 10.5px;
  }
  .stock > span:last-child small {
    font-size: 9px;
  }
  .headline,
  .title {
    margin-bottom: 8px;
  }
  .details,
  .sub,
  footer {
    font-size: 11.5px;
  }
}
@media (max-width: 460px) {
  .tools {
    padding: 0 0 8px;
    border-width: 0 0 1px;
    background: var(--surface);
    border-radius: 0;
  }
  .days,
  .actions {
    min-width: 100%;
  }
  .days {
    background: var(--flat);
    border-radius: 7px;
  }
  .days button {
    flex: 1;
  }
}
@media (max-width: 368px) {
  .move-line {
    padding-inline: 5px;
    gap: 2px;
    font-size: 10px;
    grid-template-columns: minmax(52px, 1.23fr) repeat(3, minmax(43px, 1fr)) minmax(36px, 0.77fr);
  }
  .move-line .name b {
    font-size: 11px;
  }
  .move-line .name small,
  .stock > span:last-child,
  .stock > span:last-child small {
    font-size: 9.5px;
  }
}
</style>
