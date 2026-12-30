<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  Download,
  LoaderCircle,
  Info,
  CalendarDays,
} from '@lucide/vue'
import type { Forward } from '../types'
import { api } from '../api'
import { market, version, horizon, message, openStock } from '../state'
import { labels, price, num, pct, tone, dt, planDate } from '../format'
import { csv } from '../data'
import {
  batchModes,
  batchCurves,
  batchExport,
  emptyState,
  matchingBatch,
  stageName,
  type BatchMode,
  type BatchPath,
} from '../batchPath'
import OpeningReview from './OpeningReview.vue'

const props = defineProps<{ result: Forward; day?: string }>()
const opts = computed(() => props.result.rows)
const chosen = ref('')
const slot = computed(() => opts.value.findIndex((x) => x.day === chosen.value))
const edition = computed(() => opts.value[slot.value])
const missing = ref(false)
watch(
  opts,
  (rows) => {
    const prefer = props.day && rows.find((t) => t.day === props.day)
    const seen = rows.find((r) =>
      r.items.some((i) => i.observation.last || i.observation.state === 'complete'),
    )
    missing.value = Boolean(props.day && !prefer)
    chosen.value = (prefer || seen || rows[0])?.day || ''
  },
  { immediate: true },
)
function move(index: number) {
  const target = opts.value[index]
  if (target) {
    missing.value = false
    chosen.value = target.day
  }
}
const data = shallowRef<BatchPath>()
const mode = ref<BatchMode>('all')
const pressure = ref(false)
const position = ref(0)
const hovered = ref<number>()
const focus = ref(0)
const error = ref('')
const attempt = ref(0)
const busy = ref(false)
watch(
  [edition, market, horizon, version, attempt],
  async ([record, m, h, v], _, cleanup) => {
    const task = new AbortController()
    cleanup(() => task.abort())
    data.value = undefined
    position.value = 0
    hovered.value = undefined
    focus.value = 0
    busy.value = false
    error.value = ''
    if (!v || !record || m !== record.market || Number(h) !== record.horizon) return
    busy.value = true
    try {
      const path = await api.batchPath(m, h, v, record.day, record.id, task.signal)
      if (task.signal.aborted) return
      if (v !== version.value || !matchingBatch(path, record, v))
        throw Error('批次、行情或核价结果有变化，请刷新后复核')
      data.value = path
      position.value = Math.max(0, path.rows.length - 1)
    } catch (err) {
      if (!task.signal.aborted) error.value = message(err)
    } finally {
      if (!task.signal.aborted) busy.value = false
    }
  },
  { immediate: true },
)
const stage = computed(() => (data.value ? stageName(data.value) : ''))
const active = computed(() => hovered.value ?? position.value)
const series = computed(() => (data.value ? batchCurves(data.value, mode.value, pressure.value) : undefined))
const view = computed(() => data.value?.rows[active.value])
const values = computed(() => series.value?.values[active.value])
const selection = computed(() => edition.value?.items[focus.value])
const initial = computed(() => data.value?.items[focus.value])
const item = computed(() => view.value?.items[focus.value])
const selectedLabel = computed(() =>
  mode.value === 'portfolio' ? '模拟资金' : mode.value === 'band' ? '区间等额' : '全体等额',
)
const applied = computed(() => mode.value !== 'portfolio' && pressure.value)
const explanation = computed(
  () =>
    ({
      all: '开盘时将全部候选等分，含零股观察和区间外的股票。和同日起止的完整指数比较。',
      band: '每只保留相同名额，仅开盘在原区间内的部分计入涨跌。其余留作现金，指数也按入围比例折算。',
      portfolio: '保留首版预算和模拟股数。未触发资金留现金，指数仅按触发金额计入。',
    })[mode.value],
)
function jump(n: number) {
  hovered.value = undefined
  position.value = Math.max(0, Math.min(n, (data.value?.rows.length || 1) - 1))
}
function offset(event: MouseEvent | PointerEvent) {
  const host = (event.currentTarget as Element).getBoundingClientRect()
  const fraction = (((event.clientX - host.left) / host.width) * 1000 - 10) / 980
  return Math.round(Math.min(1, Math.max(0, fraction)) * ((data.value?.rows.length || 1) - 1))
}
function openDay(index: number) {
  jump(index)
}
const pp = (n: number | null | undefined) => (n == null ? '—' : num(n * 100, 2, true))
function save() {
  const report = data.value,
    record = edition.value
  if (!report || !record || !report.rows.length || !record.items.length) return
  const out = batchExport(record, report)
  csv('逐日复盘-' + report.market + '-' + report.day + '-' + report.horizon + '日', out.labels, out.rows)
}
</script>
<template>
  <div v-if="!result.count" class="card empty">
    <CalendarDays />
    <h3>暂无可复盘的首版</h3>
    <p>完整更新后，从下一次开盘前发布的第一批计划开始记录。</p>
  </div>
  <section v-else-if="edition" class="batch-path">
    <div class="card path-top">
      <div class="between wrap path-heading">
        <div>
          <div class="rows">
            <h2>
              <ChartNoAxesCombined />
              {{ labels[result.market] }} · {{ result.horizon }} 日复盘
            </h2>
            <span v-if="stage" class="pill" :class="{ positive: data?.rows.length === result.horizon }">
              {{ stage }}
            </span>
          </div>
          <p>
            {{ dt(edition.created, true) }} 北京时间发布 ·
            {{ edition.independent ? '不重叠批次' : '与前期重叠' }} · {{ edition.items.length }} 只候选
          </p>
        </div>
        <div class="path-pick">
          <button
            type="button"
            class="btn sm"
            :disabled="slot >= opts.length - 1"
            aria-label="更早一批"
            @click="move(slot + 1)"
          >
            <ChevronLeft />
          </button>
          <select v-model="chosen" aria-label="选择首版信号日" @change="missing = false">
            <option v-for="v in opts" :key="v.id" :value="v.day">
              {{ v.day }} · {{ v.due ? '到期' : v.label === '全部观察' ? '观察' : '未到期' }}
            </option>
          </select>
          <button
            type="button"
            class="btn sm"
            :disabled="slot <= 0"
            aria-label="更新一批"
            @click="move(slot - 1)"
          >
            <ChevronRight />
          </button>
        </div>
        <div class="path-actions rows wrap">
          <OpeningReview v-if="slot < 8" :key="edition.id" :day="edition.day" edition="first" />
          <button class="btn sm" :disabled="!data?.rows.length || !edition.items.length" @click="save">
            <Download />
            导出逐日数据
          </button>
        </div>
      </div>
      <div class="path-banner" v-if="missing">
        所选日期没有可用的首版记录，已显示其他信号日。请核对上方日期。
      </div>
      <ol class="steps" v-if="data" aria-label="复盘进度">
        <li class="passed">
          <i></i>
          <span>信号日</span>
          <b>{{ planDate(edition.day, edition.day) }}</b>
        </li>
        <li :class="{ passed: data.opened }">
          <i></i>
          <span>首次开盘</span>
          <b>{{ planDate(edition.entry, edition.day) }}</b>
        </li>
        <li :class="{ passed: data.rows.length }">
          <i></i>
          <span>{{ data.rows.length ? '已过交易日' : '等待收盘' }}</span>
          <b>{{ data.rows.length }} / {{ edition.horizon }} 日</b>
        </li>
        <li :class="{ passed: data.rows.length === edition.horizon }">
          <i></i>
          <span>到期核对</span>
          <b>{{ planDate(edition.expires, edition.day) }}</b>
        </li>
      </ol>
      <div v-if="busy" class="path-empty">
        <LoaderCircle class="spin" />
        正在按本机日线复算
      </div>
      <div v-else-if="error" class="path-empty warn">
        {{ error }}
        <button class="link" @click="attempt++">重试</button>
      </div>
      <div v-else-if="data && !edition.items.length" class="path-empty">本批次没有符合筛选条件的候选。</div>
      <div v-else-if="data && !data.rows.length" class="path-empty">
        <Info />
        <div>
          <b>{{ data.opened ? '开盘后先核对观察区间' : '盘前名单已保存' }}</b>
          <p>
            {{ planDate(data.entry, data.day) }} 收盘后更新日线，再查看首日表现。{{
              slot < 8 ? '可以从上方打开开盘核对。' : ''
            }}
          </p>
          <button v-if="slot + 1 < opts.length" class="link" @click="move(slot + 1)">
            查看上一批 · {{ opts[slot + 1].day }}
            <ArrowRight />
          </button>
        </div>
      </div>
      <template v-else-if="data && view && values && series">
        <div class="between wrap chart-head">
          <div class="segment compact" aria-label="复盘口径">
            <button
              v-for="(name, key) in batchModes"
              :key="key"
              :class="{ on: mode === key }"
              :aria-pressed="mode === key"
              @click="mode = key"
            >
              {{ name }}
            </button>
          </div>
          <label v-if="mode !== 'portfolio'" class="rows cost">
            <input type="checkbox" v-model="pressure" />
            往返再加 {{ result.signals.stressBps }} 基点
          </label>
          <span class="muted" v-else>模拟预算 {{ num(edition.budget, 0) }} {{ result.currency }}</span>
        </div>
        <div class="chart-area">
          <div class="plot-column">
            <div class="between wrap legend">
              <div class="rows">
                <span>
                  <i></i>
                  {{ selectedLabel }}
                </span>
                <span>
                  <i></i>
                  {{ result.benchmark }}{{ mode === 'all' ? '' : ' · 同投入' }}
                </span>
              </div>
              <small>累计涨跌 · 首日开盘起</small>
            </div>
            <div class="plot" v-if="series.valid">
              <div class="axis">
                <span>{{ pct(series.top, 1) }}</span>
                <span
                  v-if="series.zero > 45 && series.zero < 114"
                  :style="{ top: (series.zero / 156) * 100 + '%' }"
                >
                  0%
                </span>
                <span>{{ pct(series.bottom, 1) }}</span>
              </div>
              <svg
                viewBox="0 0 1000 156"
                preserveAspectRatio="none"
                role="img"
                aria-label="逐日累计净回报与指数，缺价处断开"
                @pointermove="
                  (e) => {
                    if (e.pointerType === 'mouse') hovered = offset(e)
                  }
                "
                @pointerleave="hovered = undefined"
                @click="jump(offset($event))"
              >
                <line
                  v-for="n in [12, 45, 78, 111, 144]"
                  :key="n"
                  x1="10"
                  x2="990"
                  :y1="n"
                  :y2="n"
                  class="chart-grid"
                />
                <line x1="10" x2="990" :y1="series.zero" :y2="series.zero" class="zero-line" />
                <line :x1="series.x(active)" :x2="series.x(active)" y1="4" y2="152" class="pointer" />
                <g v-for="k in ['base', 'value'] as const" :key="k" :class="k">
                  <path :d="series[k].path" />
                  <template v-for="pt in series[k].dots" :key="pt.i">
                    <line
                      v-if="pt.i === active"
                      :x1="pt.x"
                      :x2="pt.x"
                      :y1="pt.y"
                      :y2="pt.y + 0.01"
                      class="halo"
                    />
                    <line
                      :x1="pt.x"
                      :x2="pt.x"
                      :y1="pt.y"
                      :y2="pt.y + 0.01"
                      class="dot"
                      :class="{ focus: pt.i === active }"
                    />
                  </template>
                </g>
              </svg>
            </div>
            <div v-else class="plot pending">
              <Info />
              <span>{{ mode === 'portfolio' ? '尚无可核对的模拟资金数据' : '尚无可完整配对的收盘日' }}</span>
            </div>
            <div class="scrub">
              <button aria-label="前一个收盘日" :disabled="!position" @click="jump(position - 1)">
                <ArrowLeft />
              </button>
              <input
                type="range"
                :value="position"
                :min="0"
                :max="data.rows.length - 1"
                step="1"
                :disabled="data.rows.length === 1"
                aria-label="选择复盘收盘日"
                :aria-valuetext="view.day"
                @input="jump(Number(($event.target as HTMLInputElement).value))"
              />
              <button
                aria-label="后一个收盘日"
                :disabled="position === data.rows.length - 1"
                @click="jump(position + 1)"
              >
                <ArrowRight />
              </button>
            </div>
            <div class="date-labels">
              <button class="link" @click="openDay(0)">首日 · {{ planDate(data.entry, data.day) }}</button>
              <button v-if="data.rows.length > 1" class="link" @click="openDay(data.rows.length - 1)">
                {{ data.rows.length === result.horizon ? '到期' : '最近' }} ·
                {{ planDate(data.rows[data.rows.length - 1].day, data.day) }}
              </button>
            </div>
          </div>
          <aside class="reading">
            <div class="between">
              <strong>{{ view.day }}</strong>
              <span>第 {{ view.sequence }} / {{ edition.horizon }} 日</span>
            </div>
            <div class="numbers">
              <div>
                <small>
                  {{ applied ? '加压后净涨跌' : mode === 'portfolio' ? '模拟预算回报' : '累计净涨跌' }}
                </small>
                <b :class="tone(values.value)">{{ pct(values.value) }}</b>
              </div>
              <div>
                <small>同期指数</small>
                <b :class="tone(values.base)">{{ pct(values.base) }}</b>
              </div>
              <div>
                <small>差值 · 百分点</small>
                <b :class="tone(values.active)">{{ pp(values.active) }}</b>
              </div>
            </div>
            <div class="breakdown">
              <span v-if="mode === 'portfolio'">
                模拟触发 {{ view.triggered }} / {{ view.funded }} 只　·　{{ view.label }}
              </span>
              <span v-else>个股与指数可比 {{ view.matched }} / {{ edition.items.length }} 只</span>
              <p v-if="mode !== 'portfolio' && !view.known" class="warn">
                仅 {{ view.priced }} 只候选有可用价格。组内报价或指数缺失，该日留空。
              </p>
              <p v-else-if="mode === 'portfolio' && view.portfolio == null" class="warn">
                当前无法计算完整的资金表现。
              </p>
              <p v-else-if="mode === 'portfolio' && view.benchmark == null" class="warn">
                指数报价缺失，无法比较差值。
              </p>
              <p v-else>{{ explanation }}</p>
            </div>
          </aside>
        </div>
      </template>
    </div>

    <section
      v-if="data && edition.items.length && view && selection && item && initial"
      class="card candidate-path"
    >
      <header class="between wrap">
        <h2>分段涨跌</h2>
        <small>按 {{ view.day }} 收盘估值 · 选股票查看明细</small>
      </header>
      <div class="mark-grid">
        <div class="table-scroll">
          <table aria-label="首版候选的逐日涨跌">
            <thead>
              <tr>
                <th>首版候选</th>
                <th>开盘区间</th>
                <th>前收到开盘</th>
                <th>首日盘中</th>
                <th>首日收盘后</th>
                <th>{{ applied ? '加压后累计' : '累计净涨跌' }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(v, i) in edition.items"
                :key="v.symbol"
                :class="{ picked: focus === i }"
                @click="focus = i"
              >
                <td>
                  <button
                    :aria-pressed="focus === i"
                    :title="v.name"
                    :aria-label="'查看分段 · ' + v.name"
                    @click="focus = i"
                  >
                    <b>{{ v.name }}</b>
                    <small>{{ v.symbol }}</small>
                  </button>
                </td>
                <td>
                  <span v-if="data.items[i].inside == null" class="warn">待核价</span>
                  <span v-else :class="{ 'in-range': data.items[i].inside }">
                    {{ data.items[i].inside ? '区间内' : '区间外' }}
                  </span>
                  <small>{{ v.shares ? num(v.shares, 0) + ' 股' : '仅观察' }}</small>
                </td>
                <td data-phase="前收到开盘" :class="tone(data.items[i].gap)">{{ pct(data.items[i].gap) }}</td>
                <td data-phase="首日盘中" :class="tone(data.items[i].session)">
                  {{ pct(data.items[i].session) }}
                </td>
                <td data-phase="首日收盘后" :class="view.sequence > 1 ? tone(view.items[i].sinceFirst) : ''">
                  {{ view.sequence > 1 ? pct(view.items[i].sinceFirst) : '—' }}
                </td>
                <td v-if="view.items[i].net == null" class="warn">{{ emptyState(view.items[i].state) }}</td>
                <td v-else :class="tone(applied ? view.items[i].stressed : view.items[i].net)">
                  <b>{{ pct(applied ? view.items[i].stressed : view.items[i].net) }}</b>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <aside class="split-details">
          <button
            class="link"
            @click="openStock(edition.market, selection.symbol, undefined, horizon)"
            title="查看这只股票的当前研究"
          >
            <b>{{ selection.name }}</b>
            <ChevronRight />
          </button>
          <div class="between wrap">
            <span>{{ selection.symbol }}</span>
            <span>原股数 {{ num(selection.shares, 0) }}</span>
          </div>
          <dl>
            <div>
              <dt>原观察区间</dt>
              <dd>{{ price(selection.low, market) }} – {{ price(selection.high, market) }}</dd>
            </div>
            <div>
              <dt>信号日参考</dt>
              <dd>{{ price(initial.previous, market) }}</dd>
            </div>
            <div>
              <dt>首日开盘 / 收盘</dt>
              <dd>{{ price(initial.open, market) }} / {{ price(initial.firstClose, market) }}</dd>
            </div>
            <div>
              <dt>{{ planDate(view.day, edition.day) }} 收盘</dt>
              <dd>{{ price(item.close, market) }}</dd>
            </div>
            <div>
              <dt>开盘至所选日 · 毛涨跌</dt>
              <dd :class="tone(item.gross)">{{ pct(item.gross) }}</dd>
            </div>
            <div>
              <dt>往返 {{ selection.costBps + (applied ? result.signals.stressBps : 0) }} 基点后</dt>
              <dd :class="tone(applied ? item.stressed : item.net)">
                {{ pct(applied ? item.stressed : item.net) }}
              </dd>
            </div>
          </dl>
          <p class="warn" v-if="item.net == null">{{ emptyState(item.state) }} · 本日累计留空</p>
          <p v-else-if="!selection.shares">{{ selection.why || '首版仅作观察' }}。不计入模拟资金。</p>
          <p v-else-if="!initial.inside">首日开盘未进区间，原预算中未计入买入。</p>
          <p v-else>按首版股数模拟，实际成交情况未知。</p>
        </aside>
      </div>
      <p class="minor">
        单股按开盘买入独立观察，含区间外和零股候选。跳空是在开盘前发生的变化，不计入开盘后的表现。前两段是原价涨跌，首日收盘后按复权价计算，分段涨跌须连乘。
      </p>
    </section>
    <div class="path-note">
      <Info />
      <p>
        只使用开盘前发布的首版和本机已收盘日线，复权调整或行情补订可能改变重算值。持有期内按当日收盘估值，扣一次假设往返费用。未满
        {{ edition.horizon }} 个交易日均不计入到期统计。开盘登记与日线可能来自不同时间或来源，分歧需单独核对。
      </p>
    </div>
  </section>
</template>
<style scoped>
.batch-path {
  display: grid;
  gap: var(--space);
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  font-variant-numeric: tabular-nums;
}
.batch-path p,
.batch-path small,
.path-note,
.muted {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.65;
}
.path-heading h2,
.candidate-path h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--ink);
  font-size: 17px;
}
h2 .lucide,
.path-empty .lucide {
  color: var(--brand);
  width: 20px;
}
.path-heading {
  gap: 14px;
  padding: 19px 20px 14px;
}
.path-heading p {
  margin-top: 4px;
}
.path-pick {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) 34px;
  gap: 5px;
  align-items: center;
}
.path-pick select {
  min-width: 0;
  width: 100%;
  height: 34px;
  border: 1px solid var(--edge);
  border-radius: 7px;
  padding: 0 10px;
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  cursor: pointer;
}
.path-pick .btn {
  padding: 4px;
  justify-content: center;
  height: 34px;
}
.path-banner,
.path-empty {
  margin: 0 20px 16px;
  border-radius: 9px;
  padding: 12px 16px;
  font-size: 13px;
}
.path-banner {
  color: var(--gold);
  background: var(--gold-bg);
}
.path-empty {
  background: var(--flat);
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding-block: 22px;
  line-height: 1.7;
}
.path-empty p {
  margin-top: 4px;
}
.path-empty .link {
  margin-top: 9px;
}
.steps {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  list-style: none;
  margin: 2px 20px 14px;
  padding: 0;
}
.steps li {
  display: grid;
  gap: 4px;
  justify-items: center;
  text-align: center;
  font-size: 12px;
  color: var(--sub);
  position: relative;
}
.steps li::before,
.steps li::after {
  content: '';
  height: 2px;
  background: var(--edge);
  width: 50%;
  top: 6px;
  position: absolute;
}
.steps li::before {
  left: 0;
}
.steps li::after {
  right: 0;
}
.steps li:first-child::before,
.steps li:last-child::after {
  display: none;
}
.steps .passed::before,
.steps .passed:has(+ .passed)::after {
  background: var(--brand);
}
.steps .passed b {
  color: var(--ink);
}
.steps b {
  font-weight: 620;
  font-size: 14px;
}
.steps i {
  height: 13px;
  width: 13px;
  background: var(--surface);
  border-radius: 50%;
  border: 3px solid var(--edge);
  z-index: 1;
}
.steps .passed i {
  border-color: var(--brand);
  box-shadow: 0 0 0 3px var(--brand-bg);
}
.path-top,
.candidate-path {
  min-width: 0;
  overflow: hidden;
}
.chart-head {
  padding: 15px 20px 12px;
  border-top: 1px solid var(--line);
  gap: 10px;
}
.cost {
  font-size: 13px;
  color: var(--sub);
  cursor: pointer;
}
.cost input {
  accent-color: var(--brand);
}
.chart-area,
.mark-grid {
  display: grid;
  gap: 18px;
  align-items: stretch;
  grid-template-columns: minmax(0, 1fr) minmax(250px, 27%);
  padding: 0 20px 18px;
}
.plot-column {
  min-width: 0;
}
.legend {
  font-size: 12px;
  line-height: 20px;
  color: var(--sub);
  padding: 2px 0;
}
.legend span {
  white-space: nowrap;
}
.legend .rows {
  flex-wrap: wrap;
}
.legend span i {
  display: inline-block;
  width: 15px;
  height: 3px;
  margin-right: 6px;
  vertical-align: middle;
  border-radius: 2px;
  background: var(--brand);
}
.legend span + span i {
  background: var(--blue);
}
.plot {
  margin-top: 7px;
  min-height: 156px;
  display: grid;
  grid-template-columns: 62px minmax(0, 1fr);
}
.plot.pending {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border-radius: 8px;
  background: var(--flat);
  color: var(--sub);
  font-size: 13px;
  text-align: center;
}
.axis {
  position: relative;
  color: var(--sub);
  font-size: 11px;
}
.axis span {
  position: absolute;
  top: 7.692%;
  left: 0;
  transform: translateY(-50%);
}
.axis span:last-child {
  top: 92.3077%;
}
.plot svg {
  width: 100%;
  height: 156px;
  cursor: crosshair;
  touch-action: pan-y;
}
.plot svg :is(path, line) {
  vector-effect: non-scaling-stroke;
  fill: none;
}
.chart-grid {
  stroke: var(--line);
  stroke-width: 1px;
  stroke-dasharray: 3 4;
}
.zero-line {
  stroke: var(--edge);
  stroke-width: 1.4px;
}
.pointer {
  stroke: var(--muted);
  stroke-dasharray: 3 3;
}
.value {
  stroke: var(--brand);
  stroke-width: 2.4px;
  stroke-linejoin: round;
}
.base {
  stroke: var(--blue);
  stroke-width: 1.9px;
  stroke-linejoin: round;
}
.dot,
.halo {
  stroke-linecap: round;
  stroke-width: 3px;
}
.dot.focus {
  stroke-width: 8px;
}
.halo {
  stroke: var(--surface);
  stroke-width: 12px;
}
.scrub,
.date-labels {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
}
.scrub input {
  flex: 1;
  min-width: 0;
  accent-color: var(--brand);
  height: 25px;
}
.scrub button {
  background: var(--flat);
  border-radius: 6px;
  border: 1px solid var(--edge);
  width: 34px;
  height: 30px;
  display: grid;
  place-items: center;
}
.scrub button:hover:not(:disabled) {
  color: var(--brand);
  border-color: var(--brand-edge);
}
.scrub .lucide,
.split-details .lucide {
  width: 15px;
}
.date-labels .link {
  font-size: 12px;
}
.date-labels {
  margin-top: 4px;
}
.reading,
.split-details {
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 15px 16px;
  font-size: 13px;
  color: var(--sub);
  min-width: 0;
}
.reading strong {
  color: var(--ink);
  font-size: 15px;
}
.numbers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 11px 6px;
  margin: 13px 0;
}
.numbers div:first-child {
  grid-column: 1/-1;
}
.numbers b {
  font-size: 18px;
  font-weight: 620;
  display: block;
  line-height: 1.25;
}
.numbers div:first-child b {
  font-size: 26px;
}
.breakdown {
  padding-top: 10px;
  border-top: 1px solid var(--edge);
}
.breakdown span {
  font-size: 12px;
  color: var(--ink);
}
.breakdown p {
  margin-top: 3px;
}
.candidate-path header {
  padding: 17px 20px 13px;
}
.mark-grid {
  padding-bottom: 12px;
}
.mark-grid .table-scroll {
  min-width: 0;
  overflow: auto;
  scrollbar-width: thin;
  max-width: 100%;
  border-radius: 8px;
  border: 1px solid var(--line);
}
.mark-grid table {
  width: 100%;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  border-spacing: 0;
  border-collapse: separate;
  min-width: 0;
}
.mark-grid td,
.mark-grid th {
  padding: 9px 10px;
  text-align: right;
  border-bottom: 1px solid var(--line);
}
.mark-grid th {
  font-size: 12px;
  font-weight: 550;
  background: var(--soft);
  color: var(--sub);
}
.mark-grid td:first-child,
.mark-grid th:first-child {
  text-align: left;
  position: sticky;
  left: 0;
  box-shadow: 1px 0 0 var(--line);
  z-index: 1;
}
.mark-grid td {
  background: var(--surface);
}
.mark-grid tr:last-child td {
  border-bottom: none;
}
.mark-grid th:first-child {
  background: var(--soft);
}
.mark-grid tr.picked td {
  background: var(--brand-faint);
}
.mark-grid tr.picked td:first-child {
  box-shadow:
    inset 3px 0 var(--brand),
    1px 0 0 var(--line);
}
.mark-grid tbody tr {
  cursor: pointer;
}
.mark-grid tbody tr:not(.picked):hover td {
  background: var(--hover);
}
.mark-grid button {
  text-align: left;
  font-size: 13px;
}
.mark-grid td button b,
.split-details button b {
  display: block;
  max-width: 125px;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.mark-grid td button b {
  color: var(--ink);
  font-weight: 600;
}
.mark-grid td small {
  display: block;
  color: var(--sub);
  font-size: 11px;
}
.mark-grid .in-range {
  color: var(--brand);
}
.split-details .link {
  max-width: 100%;
  font-size: 16px;
}
.split-details button b {
  max-width: 92%;
}
.split-details .between {
  font-size: 12px;
  margin-top: 4px;
}
.split-details dl {
  margin: 9px 0;
  padding: 7px 0;
  border-block: 1px solid var(--edge);
}
.split-details dl div {
  display: flex;
  gap: 4px 8px;
  flex-wrap: wrap;
  justify-content: space-between;
  line-height: 1.9;
  font-size: 12px;
}
.split-details dd {
  font-weight: 600;
}
.split-details dd:not(.up, .down) {
  color: var(--ink);
}
.minor {
  padding: 0 20px 17px;
}
.path-note {
  display: flex;
  gap: 8px;
}
.path-note .lucide {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  margin-top: 2px;
}
.warn,
.batch-path .warn {
  color: var(--gold);
}
@media (max-width: 1210px) {
  .chart-area,
  .mark-grid {
    gap: 12px;
    grid-template-columns: minmax(0, 1fr) 245px;
  }
  .reading,
  .split-details {
    padding-inline: 13px;
  }
  .mark-grid td,
  .mark-grid th {
    padding: 8px;
  }
}
@media (max-width: 960px) {
  .chart-area,
  .mark-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .reading {
    grid-row: 1;
  }
  .numbers {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .numbers div:first-child {
    grid-column: auto;
  }
  .numbers div:first-child b {
    font-size: 18px;
  }
  .split-details dl {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0 25px;
  }
}
@media (max-width: 640px) {
  .path-heading,
  .chart-head,
  .candidate-path header {
    padding: 14px 13px 10px;
    gap: 9px;
  }
  .steps {
    margin: 5px 9px 13px;
  }
  .steps li {
    font-size: 11px;
  }
  .steps b {
    font-size: 12px;
  }
  .path-actions {
    width: 100%;
    justify-content: space-between;
  }
  .path-pick {
    width: 100%;
  }
  .path-pick select {
    text-align: center;
    height: 38px;
  }
  .chart-area,
  .mark-grid {
    padding: 0 12px 13px;
  }
  .reading,
  .split-details {
    padding: 12px;
  }
  .chart-head .segment {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .chart-head .segment button {
    font-size: 12px;
    min-height: 35px;
    padding-inline: 2px;
  }
  .split-details dl {
    grid-template-columns: minmax(0, 1fr);
  }
  .minor {
    padding: 0 13px 14px;
  }
  .reading {
    padding: 10px 12px 8px;
  }
  .reading .between strong {
    font-size: 14px;
  }
  .scrub button {
    min-width: 38px;
    min-height: 36px;
  }
  .scrub input {
    height: 34px;
  }
  .date-labels .link {
    min-height: 28px;
  }
  .reading .numbers {
    margin: 8px 0;
  }
  .reading .breakdown {
    padding-top: 6px;
  }
  .reading .breakdown p {
    margin-top: 3px;
  }
  .plot-column {
    padding-top: 0;
  }
  .legend {
    gap: 2px;
  }
  .legend .rows {
    gap: 8px;
  }
  .numbers b,
  .numbers div:first-child b {
    font-size: clamp(15px, 4.3vw, 18px);
  }
  .path-banner,
  .path-empty {
    margin-inline: 12px;
  }
  .mark-grid td button b {
    max-width: 96px;
  }
  .mark-grid td,
  .mark-grid th {
    padding-inline: 7px;
  }
  .plot {
    grid-template-columns: 54px minmax(0, 1fr);
  }
  .axis {
    font-size: 10px;
  }
}
@media (max-width: 640px) {
  .mark-grid table,
  .mark-grid thead,
  .mark-grid tbody {
    display: block;
    width: 100%;
  }
  .mark-grid tr {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1.02fr);
    grid-template-areas: 'ticker zone total' 'before open after';
  }
  .mark-grid thead tr {
    grid-template-areas: 'ticker zone total';
  }
  .mark-grid thead th:nth-child(n + 3):nth-child(-n + 5) {
    display: none;
  }
  .mark-grid td,
  .mark-grid th {
    min-width: 0;
    border-bottom: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: flex-end;
    gap: 1px;
    line-height: 1.4;
    padding: 8px;
  }
  .mark-grid tr:not(:last-child) {
    border-bottom: 1px solid var(--edge);
  }
  .mark-grid tr.picked td:first-child,
  .mark-grid td:first-child,
  .mark-grid th:first-child {
    grid-area: ticker;
    position: static;
    box-shadow: none;
    align-items: flex-start;
  }
  .mark-grid tr.picked td:first-child,
  .mark-grid tr.picked td:nth-child(3) {
    box-shadow: inset 3px 0 var(--brand);
  }
  .mark-grid td:first-child button,
  .mark-grid td button b,
  .mark-grid td button small {
    max-width: 100%;
    text-overflow: ellipsis;
    white-space: nowrap;
    overflow: hidden;
  }
  .mark-grid tr > :nth-child(2) {
    grid-area: zone;
  }
  .mark-grid td:nth-child(3) {
    grid-area: before;
    text-align: left;
    align-items: flex-start;
  }
  .mark-grid td:nth-child(4) {
    grid-area: open;
  }
  .mark-grid td:nth-child(5) {
    grid-area: after;
  }
  .mark-grid tr > :last-child {
    grid-area: total;
  }
  .mark-grid td:nth-child(n + 3):nth-child(-n + 5) {
    padding-top: 1px;
    font-size: 12px;
  }
  .mark-grid td[data-phase]::before {
    content: attr(data-phase);
    color: var(--sub);
    font-size: 11px;
  }
  .mark-grid td:last-child b {
    font-size: 14px;
  }
}
@media (max-width: 365px) {
  .path-heading h2,
  .candidate-path h2 {
    font-size: 15px;
  }
  .steps b {
    font-size: 11px;
  }
  .numbers small {
    font-size: 10.5px;
  }
  .numbers b,
  .numbers div:first-child b {
    font-size: 14px;
  }
  .path-actions .btn,
  .path-actions :deep(.btn) {
    font-size: 11.5px;
    padding-inline: 7px;
  }
  .path-actions {
    gap: 3px;
  }
}
</style>
