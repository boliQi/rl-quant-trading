<script setup lang="ts">
import { computed, ref, shallowRef, watch, onMounted } from 'vue'
import {
  ChartNoAxesCombined,
  Download,
  X,
  RefreshCw,
  LoaderCircle,
  CircleHelp,
  ChevronRight,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { market, message, openStock } from '../state'
import { labels, num, pct, tone } from '../format'
import type { MarketData, Market } from '../types'
import {
  scopes,
  examples,
  kinds,
  matchesBook,
  paths,
  exportParts,
  exportPressure,
  type Example,
  type Pressure,
  type Scope,
} from '../pressure'
import ChartFrame from './ChartFrame.vue'
const props = defineProps<{ books: MarketData[]; revision: number }>()
defineEmits<{ close: [] }>()
const host = ref<HTMLElement>()
const m = ref<Market>(market.value)
const item = computed(() => props.books.find((d) => d.market === m.value) ?? props.books[0])
const range = ref(0),
  h = ref(63),
  scope = ref<Scope>('all')
const view = ref<Example>('end')
const data = shallowRef<Pressure>()
const episode = computed(() => data.value?.examples?.[view.value])
const cases = computed(() => (Object.keys(examples) as Example[]).filter((k) => data.value?.examples?.[k]))
const chart = computed(() => episode.value && paths(episode.value))
const parts = computed(() => {
  const r = data.value,
    e = episode.value
  if (!r || !e) return []
  return e.parts
    .map((v, i) => ({ ...v, pick: r.picks[i] }))
    .sort((a, b) => (view.value === 'draw' ? (a.fall ?? 0) - (b.fall ?? 0) : a.pnl - b.pnl))
})
const measure = computed(() => {
  const r = data.value
  if (!r?.summary || !r.total) return null
  return r.count / (r.total - (r.early || 0))
})
const differs = computed(() => {
  const r = data.value
  return r?.endpoints && r.summary && r.endpoints.lowest + 1e-8 < r.summary.lowest
})
const error = ref(''),
  busy = ref(false),
  attempt = ref(0)
const fingerprint = computed(() => {
  const b = item.value
  if (!b) return ''
  return [b.market, b.id, props.revision, b.portfolio.budget, b.portfolio.notional, b.portfolio.count].join(
    '/',
  )
})
watch(
  [fingerprint, h, range, scope, attempt],
  async (_, __, clean) => {
    const b = item.value
    const ac = new AbortController()
    clean(() => ac.abort())
    data.value = undefined
    error.value = ''
    busy.value = false
    view.value = 'end'
    if (!b) return
    const q = {
      m: b.market,
      id: String(b.id),
      revision: String(props.revision),
      h: String(h.value),
      years: String(range.value),
      scope: scope.value,
    }
    busy.value = true
    try {
      const res = await api.pressure(q, ac.signal)
      if (ac.signal.aborted) return
      if (
        !item.value ||
        res.revision !== props.revision ||
        res.h !== h.value ||
        res.years !== range.value ||
        res.scope !== scope.value ||
        !matchesBook(res, item.value)
      ) {
        throw new Error('当前计划或仓位已改变，请刷新三地计划后重试。')
      }
      if (!res.count && res.examples?.gap) view.value = 'gap'
      data.value = res
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) busy.value = false
    }
  },
  { immediate: true },
)
onMounted(() => host.value?.scrollIntoView({ block: 'start' }))
</script>
<template>
  <section ref="host" class="card pressure" aria-label="历史压力测试工作台">
    <header class="between wrap">
      <h3 class="title-icon">
        <ChartNoAxesCombined />
        历史压力测试
      </h3>
      <div class="rows">
        <button v-if="data?.endpoints && item" class="link" @click="exportPressure(data, item.currency)">
          <Download />
          导出窗口
        </button>
        <button class="icon sm" aria-label="重新测算历史压力" @click="attempt++"><RefreshCw /></button>
        <button class="icon sm" aria-label="关闭历史压力测试" @click="$emit('close')"><X /></button>
      </div>
    </header>
    <div class="bar rows wrap">
      <div role="group" aria-label="压力市场" class="seg">
        <button
          v-for="b in books"
          :key="b.market"
          :aria-pressed="item?.market === b.market"
          @click="m = b.market"
        >
          {{ labels[b.market] }}
        </button>
      </div>
      <div role="group" aria-label="压力周期" class="seg">
        <button v-for="d in [5, 63]" :key="d" :aria-pressed="h === d" @click="h = d">{{ d }} 日</button>
      </div>
      <select aria-label="压力测试仓位" v-model="scope">
        <option v-for="s in ['all', 'held', 'new', '5', '63'] as const" :key="s" :value="s">
          {{ scopes[s] }}
        </option>
      </select>
      <select aria-label="压力测试历史范围" v-model.number="range">
        <option v-for="n in [1, 3, 5, 10, 0]" :value="n" :key="n">
          {{ n ? '近 ' + n + ' 年' : '全部历史' }}
        </option>
      </select>
      <span class="sub" v-if="item">{{ item.currency }} · {{ item.asOf }} 收盘</span>
    </div>
    <div v-if="busy" class="empty" role="status">
      <LoaderCircle class="spin" />
      核对每只证券的共同交易日…
    </div>
    <div v-else-if="error" class="empty">
      <span>{{ error }}</span>
      <button class="btn sm" @click="attempt++">重试</button>
    </div>
    <div v-else-if="!data || !item" class="empty">请先生成研究数据。</div>
    <div v-else class="body">
      <div v-if="data.reason" role="status" class="hint caution">
        <CircleHelp />
        {{ data.reason }}
      </div>
      <template v-if="data.picks.length && data.total">
        <p class="explain">
          按当前 {{ data.picks.length }} 只证券的市值 {{ num(data.notional, 2) }} 重放，约占
          {{ num(data.budget, 0) }} {{ item.currency }} 预算的
          {{
            pct(data.notional / data.budget, 2, false, false)
          }}。组合变化按整份预算计算，包含现金。记录的是历史价格冲击。
        </p>
        <div class="meters" v-if="data.summary">
          <article>
            <small>完整窗口 · 期末最弱</small>
            <b :class="tone(data.summary.lowest)">{{ pct(data.summary.lowest) }}</b>
            <small>{{ item.currency }} {{ num(data.examples?.end?.pnl, 2, true) }}</small>
          </article>
          <article>
            <small>完整窗口 · 最深回撤</small>
            <b :class="tone(data.drawdown)">{{ pct(data.drawdown) }}</b>
            <small>从窗口内高点算起</small>
          </article>
          <article>
            <small>期末为负的完整窗口</small>
            <b>
              {{ num(data.summary.negative, 0) }}
              <em>/ {{ num(data.count, 0) }}</em>
            </b>
            <small>期末中位数 {{ pct(data.summary.median) }}</small>
          </article>
          <article>
            <small>不重叠区间</small>
            <b>
              {{ num(data.distinct, 0) }}
              <em>段</em>
            </b>
            <small>期末为负 {{ num(data.separate?.negative, 0) }} 段</small>
          </article>
        </div>
        <div class="comparison" v-if="data.endpoints">
          <div>
            <b>逐日完整</b>
            <p>{{ num(data.count, 0) }} 个窗口 · 最弱 {{ pct(data.summary?.lowest) }}</p>
            <small v-if="data.count">{{ data.first }} 至 {{ data.last }}</small>
            <small v-else>没有可计算回撤的完整行情</small>
          </div>
          <div>
            <b>放宽到只核对进出日期</b>
            <p>{{ num(data.endpoints.count, 0) }} 个窗口 · 最弱 {{ pct(data.endpoints.lowest) }}</p>
            <small>最弱区间 {{ data.endpoints.start }} 至 {{ data.endpoints.end }}</small>
          </div>
        </div>
        <div
          v-if="
            data.endpoints &&
            (data.endpoints.added || data.last !== data.asOf || (measure != null && measure < 0.8))
          "
          class="alert"
        >
          <TriangleAlert />
          <span>
            <strong v-if="!data.count || (measure != null && measure < 0.8)">共同历史覆盖有限。</strong>
            <template v-if="data.endpoints.added">
              有 {{ num(data.endpoints.added, 0) }} 个窗口中途缺价，仅核对起止收盘。{{
                differs ? '完整样本漏掉了期末跌幅更大的区间。' : ''
              }}
            </template>
            <template v-if="data.last && data.last !== data.asOf">
              最近完整窗口止于 {{ data.last }}。
            </template>
            缺价区间不报告回撤。
          </span>
        </div>
      </template>
      <template v-if="episode && chart">
        <div class="between wrap cases">
          <div class="seg" role="group" aria-label="选择历史压力情景">
            <button v-for="k in cases" :key="k" :aria-pressed="view === k" @click="view = k">
              {{ examples[k] }}
            </button>
          </div>
          <small>
            {{ view === 'gap' ? '中途缺价' : '逐日完整' }} · {{ episode.start }} 至 {{ episode.end }}
          </small>
        </div>
        <div class="stage">
          <ChartFrame class="plot" :options="chart" :label="examples[view] + '组合与同仓位指数走势'" />
          <div class="figures">
            <div>
              <small>组合期末</small>
              <strong :class="tone(episode.change)">{{ pct(episode.change) }}</strong>
            </div>
            <div>
              <small>同仓位 {{ data.benchmark }}</small>
              <strong>{{ pct(episode.reference) }}</strong>
            </div>
            <div>
              <small>期末变动 · {{ item.currency }}</small>
              <strong>{{ num(episode.pnl, 2, true) }}</strong>
            </div>
            <div>
              <small>回撤段变动</small>
              <strong>{{ num(episode.lossFromPeak, 2, true) }}</strong>
            </div>
            <div>
              <small>仅看证券部分</small>
              <strong>{{ pct(episode.pnl / data.notional) }}</strong>
            </div>
            <p v-if="episode.drawdown != null">
              最大回撤 {{ pct(episode.drawdown) }} · {{ episode.peak }} 至 {{ episode.trough }}
            </p>
            <p v-else>持有期间存在缺价，曲线在相应日期断开，无法核对回撤。</p>
          </div>
        </div>
        <div class="between wrap details-title">
          <b>逐股影响 · {{ item.currency }}</b>
          <button class="link" @click="exportParts(data, view, item.currency)">
            <Download />
            导出拆解
          </button>
        </div>
        <div class="table-scroll">
          <table aria-label="历史情景逐股影响">
            <thead>
              <tr>
                <th>证券</th>
                <th>仓位</th>
                <th>占预算</th>
                <th>测算至</th>
                <th>证券涨跌</th>
                <th>期末影响</th>
                <th>{{ view === 'gap' ? '缺价日数' : '回撤段影响' }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="v in parts" :key="v.symbol">
                <td>
                  <button class="link" @click="openStock(item.market, v.symbol, 'chart')">
                    {{ v.pick.name }}
                    <ChevronRight />
                  </button>
                  <small>{{ v.symbol }}</small>
                </td>
                <td data-key="仓位">{{ kinds[v.pick.kind] }}</td>
                <td data-key="占预算">{{ pct(v.pick.amount / data.budget, 2, false, false) }}</td>
                <td data-key="测算至">{{ v.exit }}</td>
                <td data-key="证券涨跌" :class="tone(v.move)">{{ pct(v.move) }}</td>
                <td data-key="期末影响" :class="tone(v.pnl)">{{ num(v.pnl, 2, true) }}</td>
                <td v-if="view === 'gap'" data-key="缺价日数">{{ v.absent }} 日</td>
                <td v-else data-key="回撤段影响" :class="tone(v.fall)">{{ num(v.fall, 2, true) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <details v-if="data.total" class="coverage">
        <summary>核对样本与缺价 · 完整 {{ num(data.count, 0) }} / 候选 {{ num(data.total, 0) }}</summary>
        <p>
          以{{ data.benchmark }} {{ data.start }} 至 {{ data.end }} 的交易日为准。先排除
          {{ num(data.early, 0) }} 个尚未有齐全证券档案的起点，再排除日历异常
          {{ num(data.calendar, 0) }} 个、价格跳变 {{ num(data.jumps, 0) }} 个、持有期间缺价
          {{ num(data.missing, 0) }} 个。
        </p>
        <p v-if="data.separate">
          从最早完整窗口开始，依次取前一段结束当日或之后的首个可用起点。共
          {{ data.distinct }} 段，最后一段截至 {{ data.separate.last }}，期末中位数
          {{ pct(data.separate.median) }}，最弱 {{ pct(data.separate.lowest) }}。不重叠也不表示统计独立。
        </p>
        <ul>
          <li v-for="p in data.picks" :key="p.symbol">
            <b>{{ p.name }} · {{ p.symbol }}</b>
            <small>{{ p.first }} 起 · {{ p.source }}</small>
            <span v-if="p.affected != null">
              缺价影响 {{ num(p.affected, 0) }} 个窗口，其中 {{ num(p.endsMissing, 0) }} 个缺起点或终点
            </span>
          </li>
        </ul>
        <p>
          同一窗口可能有多只证券缺价，逐股计数会重叠。缺价可能来自停牌、没有成交或数据不完整。只核对起止价时仍会排除异常日历和明显跳变。
        </p>
      </details>
      <footer>
        <CircleHelp />
        <p>
          以登记持仓收盘价、模拟计划观察上沿计算当前金额。假设从每个起点按相同金额持有，短期在第 5
          日转为现金，其他仓位持有至窗口终点。对照指数采用相同投入和退出日。股价含档案复权调整，指数采用价格点位。现金不计息，未模拟交易成本、触线离场或成交限制。滚动窗口重叠且选股包含事后信息，结果不能代表当时的计划成绩，也不构成损失上限。
        </p>
      </footer>
    </div>
  </section>
</template>
<style scoped src="./pressure.css"></style>
