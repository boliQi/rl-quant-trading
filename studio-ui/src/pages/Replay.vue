<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from 'vue'
import {
  Archive,
  Search,
  RotateCcw,
  ChevronRight,
  ChevronLeft,
  ChevronsLeft,
  ChevronsRight,
  CalendarDays,
  Eye,
  EyeOff,
  Download,
  History,
  ChevronDown,
  RefreshCw,
  LoaderCircle,
  Layers3,
} from '@lucide/vue'
import { api } from '../api'
import { active, market, go, message, openStock, replayRequest, version } from '../state'
import { num, pct, price, tone, labels } from '../format'
import { resource, paginate } from '../data'
import {
  identifier,
  select,
  records,
  downloadReplay,
  curve,
  states,
  type Playback,
  type ReplayRecord,
} from '../replay'
import QuoteChart from '../components/QuoteChart.vue'
import ChartFrame from '../components/ChartFrame.vue'

const { value: catalog, loading, error, retry } = resource(api.replayCatalog)
const typed = ref(''),
  source = ref(''),
  old = ref(false),
  order = ref('count')
const fullChart = ref(false),
  issue = ref(''),
  warning = ref('')
const openList = ref(false),
  busy = ref(false),
  jump = ref(5),
  showH = ref(63)
const file = shallowRef<Playback>(),
  dateInput = ref('')
const sequence = computed(() => records(catalog.value))
const nonlive = computed(() => sequence.value.filter((v) => v.book !== 'live').length)
const result = computed(() => select(sequence.value, source.value, typed.value, old.value, order.value))
const currentId = ref(''),
  resetId = ref(0)
const row = computed(() => result.value.find((v) => v.id === currentId.value) || result.value[0])
const { page, count, subset } = paginate(() => result.value, 10)
const oldSize = computed(() => sequence.value.filter((v) => v.start && v.start < 20000101).length)
const related = computed(() =>
  row.value ? sequence.value.filter((v) => v.symbol === row.value?.symbol) : [],
)
const outcomes = computed(() => file.value?.outcomes || [])
const editing = computed(() => !!file.value && dateInput.value !== file.value.day)
watch(editing, (changed) => {
  if (!changed || !file.value || busy.value) return
  warning.value = ''
  if (file.value.outcomes.length) file.value = { ...file.value, outcomes: [] }
})
const picked = computed(
  () =>
    outcomes.value.find((o) => o.h === showH.value && o.status === 'ok') ||
    outcomes.value.find((o) => o.status === 'ok'),
)
const options = computed(() =>
  picked.value && file.value ? curve(picked.value, file.value.benchmark) : null,
)
const label = computed(() =>
  file.value?.name ? file.value.name + ' · ' + file.value.symbol : file.value?.symbol || '',
)
const chartSource = computed(() =>
  file.value ? [row.value?.group, file.value.source].filter(Boolean).join(' · ') : '',
)
const contacts = computed(() => catalog.value?.groups.find((g) => g.key === source.value)?.note)
let request: AbortController | undefined
function halt() {
  request?.abort()
  request = undefined
  busy.value = false
}
function reset(symbol = '') {
  resetId.value++
  halt()
  typed.value = symbol
  source.value = ''
  old.value = false
  order.value = 'count'
  currentId.value = ''
  openList.value = false
  fullChart.value = false
  warning.value = issue.value = ''
  file.value = undefined
}
watch(market, () => reset())
watch(
  replayRequest,
  (seed) => {
    if (seed && seed.m === market.value) {
      reset(seed.symbol)
      replayRequest.value = undefined
    }
  },
  { immediate: true },
)

function choose(v: ReplayRecord) {
  openList.value = false
  currentId.value = v.id
}
function switchBook(v: ReplayRecord) {
  source.value = ''
  old.value = false
  typed.value = v.symbol
  order.value = 'count'
  choose(v)
}
async function load(day = '', full = false, reveal = false) {
  const entry = row.value
  if (!entry || !catalog.value) return
  const older = file.value
  const m = market.value
  halt()
  const ac = new AbortController()
  request = ac
  busy.value = true
  issue.value = warning.value = ''
  const q = {
    m,
    book: entry.book,
    symbol: entry.symbol,
    day,
    full: full ? '1' : '0',
    reveal: reveal ? '1' : '0',
  }
  try {
    const data = await api.replay(q, ac.signal)
    if (ac.signal.aborted) return
    if (
      data.market !== m ||
      data.id !== version.value ||
      data.book !== entry.book ||
      data.symbol !== entry.symbol ||
      data.total !== entry.count ||
      data.last !== identifier(entry.end) ||
      (entry.start && identifier(entry.start) !== data.first) ||
      !data.chart.length ||
      data.chart.at(-1)?.[0] !== data.day ||
      (!reveal && data.outcomes.length) ||
      (reveal && (!older || data.day !== older.day || data.chart.at(-1)?.[4] !== older.chart.at(-1)?.[4]))
    ) {
      file.value = undefined
      throw new Error('档案版本或观察日已变动，请重新读取目录。')
    }
    if (reveal && older && fullChart.value === full) {
      // Reject a refreshed series even if the last close stayed unchanged.
      if (JSON.stringify(data.chart) !== JSON.stringify(older.chart) || data.benchmark !== older.benchmark) {
        file.value = undefined
        throw new Error('观察日价格或对照指数已变化，请重新读取目录。')
      }
      data.chart = older.chart
    }
    file.value = data
    fullChart.value = full
    dateInput.value = data.day
    if (data.requested !== data.day) warning.value = data.requested + ' 没有相应记录，已取此前最近成交日。'
  } catch (e) {
    if (!ac.signal.aborted) {
      issue.value = message(e)
      if (file.value) dateInput.value = file.value.day
    }
  } finally {
    if (!ac.signal.aborted) busy.value = false
  }
}
watch(
  [row, market, version, resetId],
  ([v], _, onCleanup) => {
    halt()
    file.value = undefined
    fullChart.value = false
    issue.value = warning.value = ''
    dateInput.value = ''
    if (!v || !catalog.value || catalog.value.market !== market.value) return
    const timer = window.setTimeout(() => void load(), typed.value ? 130 : 0)
    onCleanup(() => window.clearTimeout(timer))
  },
  { immediate: true },
)
onBeforeUnmount(halt)
function navigate(d?: string) {
  if (!d || busy.value || !file.value || d === file.value.day) return
  void load(d, fullChart.value, false)
}
function move(step: number) {
  if (editing.value) return
  navigate(file.value?.step[String(step)])
}
function toggleResults() {
  const v = file.value
  if (!v || busy.value || editing.value) return
  if (v.outcomes.length) {
    file.value = { ...v, outcomes: [] }
    return
  }
  showH.value = 63
  void load(v.day, fullChart.value, true)
}
function restore() {
  const v = file.value
  if (!v || busy.value || editing.value) return
  void load(v.day, !fullChart.value, !!v.outcomes.length)
}
function save() {
  if (!file.value || !row.value || busy.value || editing.value) return
  downloadReplay(file.value, row.value.group)
}
function step(event: KeyboardEvent) {
  if (event.target instanceof HTMLElement && event.target.closest('input,textarea,select,details,button,a'))
    return
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const n = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
  if (n) {
    event.preventDefault()
    move(n)
  }
}
</script>
<template>
  <section class="archive-reader" aria-label="历史回放工作台">
    <div class="card intro between wrap">
      <div>
        <h2 class="title-icon">
          <History />
          {{ labels[market] }} · 历史回放
        </h2>
        <p>选档案和观察日，先看当时的 K 线，再核对后续收盘变化。档案只读，和当前选股分开。</p>
      </div>
      <div class="rows record-stats" v-if="catalog">
        <div>
          <small>名录行情</small>
          <b>{{ num(sequence.length - nonlive, 0) }}</b>
        </div>
        <div>
          <small>独立档案</small>
          <b>{{ num(nonlive, 0) }}</b>
        </div>
        <div>
          <small>始于 2000 年前</small>
          <b>{{ num(oldSize, 0) }}</b>
        </div>
        <button class="icon sm" aria-label="重新读取回放目录" title="重新读取回放目录" @click="retry">
          <RefreshCw />
        </button>
      </div>
    </div>
    <div v-if="loading || error" class="card empty">
      <LoaderCircle v-if="loading" class="spin" />
      {{ error || '正在读取本机行情目录…' }}
      <button v-if="error" class="btn" @click="retry">重试</button>
    </div>
    <div v-else-if="catalog" class="workspace-grid">
      <section class="catalog card" :class="{ unfold: openList || !row }" aria-label="回放档案目录">
        <header>
          <h3 class="title-icon">
            <Archive />
            查找行情
          </h3>
          <select v-model="source" aria-label="选择回放档案">
            <option value="">全部来源 · {{ num(sequence.length, 0) }}</option>
            <option v-for="g in catalog.groups" :value="g.key" :key="g.key">
              {{ g.name }} · {{ num(g.items.length, 0) }}
            </option>
          </select>
          <label class="find">
            <Search />
            <input
              type="search"
              v-model="typed"
              maxlength="70"
              placeholder="代码或档案名称"
              aria-label="检索历史行情"
            />
          </label>
          <div class="rows between">
            <label class="check">
              <input type="checkbox" v-model="old" />
              2000 年前
            </label>
            <select v-model="order" aria-label="档案排序">
              <option value="count">日数最多</option>
              <option value="start">起始最早</option>
              <option value="end">截止最近</option>
              <option value="code">证券代码</option>
            </select>
          </div>
          <button
            type="button"
            class="fold btn"
            :aria-expanded="openList"
            v-if="row"
            @click="openList = !openList"
          >
            {{ openList ? '收起列表' : '选择其他记录' }} · {{ num(result.length, 0) }} 条
            <ChevronDown />
          </button>
        </header>
        <div class="list">
          <div v-if="!result.length" class="empty">
            <Layers3 />
            没有符合条件的价格序列
            <button class="btn sm" @click="reset()">清空筛选</button>
          </div>
          <button
            type="button"
            v-for="v in subset"
            :key="v.id"
            class="entry"
            :aria-pressed="v.id === row?.id"
            @click="choose(v)"
          >
            <span class="rows between">
              <b :title="v.name" class="ellipsis">{{ v.name || v.symbol }}</b>
              <span v-if="v.name" class="symbol">{{ v.symbol }}</span>
              <span v-else>{{ num(v.count, 0) }} 日</span>
            </span>
            <small>
              {{ v.group }} · {{ v.start ? String(v.start).slice(0, 4) : '—' }} –
              {{ String(v.end).slice(0, 4) }}
            </small>
          </button>
          <div v-if="result.length" class="pages rows between">
            <small>{{ num(result.length, 0) }} 条</small>
            <div class="rows">
              <button class="icon sm" :disabled="page === 1" @click="page = 1" aria-label="回放目录首页">
                <ChevronsLeft />
              </button>
              <button class="icon sm" :disabled="page === 1" @click="page--" aria-label="回放目录上一页">
                <ChevronLeft />
              </button>
              <small>{{ page }} / {{ count }}</small>
              <button class="icon sm" :disabled="page === count" @click="page++" aria-label="回放目录下一页">
                <ChevronRight />
              </button>
              <button
                class="icon sm"
                :disabled="page === count"
                @click="page = count"
                aria-label="回放目录末页"
              >
                <ChevronsRight />
              </button>
            </div>
          </div>
        </div>
        <p class="booknote">
          {{
            contacts || '按来源分别计数。同一代码可能有多条档案，名称以档案材料为准。无名称时请用原代码查询。'
          }}
        </p>
      </section>
      <div class="play-column">
        <div v-if="issue" class="hint caution wrap">
          <span>{{ issue }}</span>
          <button class="link" @click="retry">重新读取目录</button>
        </div>
        <div v-if="!row" class="card empty">
          <Archive />
          此范围暂无可回放的证券。
          <button class="link" @click="go('sources')">查看本机资料</button>
        </div>
        <div v-else-if="!file && !issue" class="card empty">
          <LoaderCircle class="spin" />
          读取历史日线…
        </div>
        <template v-if="row && file">
          <section class="play card" :aria-busy="busy" aria-label="历史行情观察" @keydown="step" tabindex="0">
            <header>
              <div class="between wrap heading">
                <div>
                  <div class="rows wrap">
                    <h2>{{ label }}</h2>
                    <span class="tag">{{ row.group }}</span>
                  </div>
                  <p class="range">
                    {{ file.first }} 至 {{ file.last }} · {{ num(file.total, 0) }} 个成交日 ·
                    {{ file.source }}
                  </p>
                </div>
                <div class="rows wrap">
                  <button
                    v-if="row.book === 'live'"
                    class="btn sm"
                    @click="openStock(market, row.symbol, 'chart')"
                  >
                    当前资料
                  </button>
                  <button class="btn sm" :disabled="busy || editing" @click="save">
                    <Download />
                    {{ file.outcomes.length ? '导出后续' : '导出已显示日线' }}
                  </button>
                </div>
              </div>
              <div
                v-if="related.length > 1"
                class="rows wrap related"
                role="group"
                aria-label="同代码独立档案"
              >
                <span>同代码</span>
                <button
                  v-for="v in related"
                  :key="v.id"
                  class="link"
                  :aria-pressed="v.id === row.id"
                  @click="switchBook(v)"
                >
                  {{ v.group }}
                </button>
                <small>单独查看，不拼接</small>
              </div>
            </header>
            <div class="player">
              <form class="rows wrap" @submit.prevent="navigate(dateInput)">
                <label class="rows date">
                  观察日
                  <input
                    type="date"
                    required
                    v-model="dateInput"
                    :min="file.first"
                    :max="catalog.asOf"
                    :disabled="busy"
                    aria-label="回放观察日"
                  />
                </label>
                <button class="btn tint sm" type="submit" :disabled="busy || dateInput === file.day">
                  <CalendarDays />
                  定位
                </button>
              </form>
              <div class="rows mover">
                <button
                  class="icon"
                  :disabled="busy || editing || !file.step[-1]"
                  aria-label="上一个成交日"
                  title="上一个成交日"
                  @click="move(-1)"
                >
                  <ChevronLeft />
                </button>
                <button
                  class="link"
                  :disabled="busy || editing || !file.step[-jump]"
                  :aria-label="'向前回看 ' + jump + ' 个成交日'"
                  @click="move(-jump)"
                >
                  −{{ jump }}
                </button>
                <select v-model.number="jump" aria-label="回放步长">
                  <option :value="5">5 日</option>
                  <option :value="63">63 日</option>
                </select>
                <button
                  class="link"
                  :disabled="busy || editing || !file.step[jump]"
                  :aria-label="'向后查看 ' + jump + ' 个成交日'"
                  @click="move(jump)"
                >
                  +{{ jump }}
                </button>
                <button
                  class="icon"
                  :disabled="busy || editing || !file.step[1]"
                  aria-label="下一个成交日"
                  title="下一个成交日"
                  @click="move(1)"
                >
                  <ChevronRight />
                </button>
                <button
                  class="icon"
                  :disabled="busy"
                  aria-label="回到默认观察日"
                  title="回到默认观察日"
                  @click="load()"
                >
                  <RotateCcw />
                </button>
              </div>
            </div>
            <p v-if="editing && !busy" class="date-info" role="status">
              请点「定位」切换日期。图表仍截至 {{ file.day }}。
              <button class="link" @click="dateInput = file.day">取消修改</button>
            </p>
            <p v-else-if="warning" class="date-info" role="status">{{ warning }}</p>
            <div class="observation" aria-live="polite">
              <div>
                <small>{{ file.day }} · 档案收盘</small>
                <b>{{ price(file.chart.at(-1)?.[4], market) }}</b>
              </div>
              <div v-for="n in [1, 5, 20, 63]" :key="n">
                <small>{{ n === 1 ? '当日' : '近 ' + n + ' 日' }}</small>
                <strong :class="tone(file.change[n])">{{ pct(file.change[n]) }}</strong>
              </div>
              <button
                :disabled="busy || editing"
                :class="['btn', 'sm', outcomes.length ? 'tint' : 'primary']"
                @click="toggleResults"
              >
                <LoaderCircle v-if="busy" class="spin" />
                <EyeOff v-else-if="outcomes.length" />
                <Eye v-else />
                {{ outcomes.length ? '隐藏后续' : '查看后续' }}
              </button>
            </div>
            <section v-if="outcomes.length" class="revealed" aria-label="观察日后的实际表现">
              <div class="between wrap">
                <h3>观察日后 · 对照{{ file.benchmark }}</h3>
                <small>仅比较收盘变化，非交易收益</small>
              </div>
              <div class="table-scroll">
                <table aria-label="观察日后表现">
                  <thead>
                    <tr>
                      <th>指数交易日</th>
                      <th>对应收盘</th>
                      <th>证券涨跌</th>
                      <th>指数涨跌</th>
                      <th>涨跌差</th>
                      <th>最低相对涨跌</th>
                      <th>记录</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="v in outcomes" :key="v.h" :class="{ chosen: picked?.h === v.h }">
                      <td>
                        <button
                          class="link"
                          :disabled="v.status !== 'ok'"
                          :aria-pressed="picked?.h === v.h"
                          @click="showH = v.h"
                        >
                          {{ v.h }} 日
                        </button>
                      </td>
                      <td>{{ v.end || '—' }}</td>
                      <template v-if="v.status === 'ok'">
                        <td data-key="证券涨跌" :class="tone(v.change)">{{ pct(v.change) }}</td>
                        <td data-key="指数涨跌">{{ pct(v.benchmark) }}</td>
                        <td data-key="涨跌差">
                          {{ v.relative == null ? '—' : num(v.relative * 100, 2, true) + ' 个百分点' }}
                        </td>
                        <td data-key="最低相对涨跌">{{ pct(v.low) }}</td>
                        <td data-key="记录">{{ v.missing ? '缺 ' + v.missing + ' 日' : '齐全' }}</td>
                      </template>
                      <td v-else colspan="5" class="absent">{{ states[v.status] }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <ChartFrame
                v-if="options && picked"
                :options="options"
                class="path"
                :label="picked.h + ' 日后续走势'"
              />
              <p>
                以观察日收盘为起点，按{{
                  file.benchmark
                }}的实际交易日取终点。中途缺少成交时保留断点，不报区间最低涨跌。缺少终点价格时不顺延。未计费用、成交约束和退市结算。
              </p>
            </section>
            <QuoteChart
              v-if="file.chart.length > 1"
              :key="row.id"
              :name="label"
              :bars="file.chart"
              :source="chartSource"
              :basis="file.basis"
              :limit-history="file.available <= 760 || editing"
              :full="fullChart"
              :loading="busy"
              @history="restore"
            />
            <div v-else class="empty">截至观察日仅有一条记录，可切换到后续成交日。</div>
            <footer>
              <p>
                截至 {{ file.day }} 有 {{ num(file.available, 0) }} 条成交记录，本次显示
                {{ num(file.chart.length, 0) }}
                条日线。步进及近期涨跌按个股实际成交记录计算，停牌时会跨过无成交日期。
              </p>
              <p>
                {{ file.note }}
                以观察日的档案收盘为基准换算图表。历史复权可能含后续修订，不能据此还原当时的信息和成交条件。
              </p>
            </footer>
          </section>
        </template>
      </div>
    </div>
  </section>
</template>
<style scoped src="./replay.css"></style>
