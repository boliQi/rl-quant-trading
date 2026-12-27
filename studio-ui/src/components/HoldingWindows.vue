<script setup lang="ts">
import { ref, shallowRef, computed, watch } from 'vue'
import { ChevronDown, ChevronRight, ChevronLeft, ChartColumn, Download, LoaderCircle } from '@lucide/vue'
import { api } from '../api'
import { distribution, exportWindows, states } from '../windows'
import type { Windows } from '../windows'
import type { Market } from '../types'
import { message } from '../state'
import { paginate } from '../data'
import { pct, tone } from '../format'

const props = defineProps<{ market: Market; symbol: string; id: number; horizon: number }>()
const expanded = ref(false)
const h = ref(props.horizon)
const years = ref(0)
const band = ref(true)
const similar = ref(false)
const retry = ref(0)
const issue = ref('')
const report = shallowRef<Windows>()
const stats = computed(() => report.value?.stats)
const groups = computed(() => (report.value ? distribution(report.value) : []))
const selected = ref(-1)
const hover = ref(-1)
const group = computed(() => groups.value[selected.value])
const hint = computed(() => groups.value[hover.value] || group.value)
const filter = ref('')
const reveal = ref(false)
const filtered = computed(() => {
  const items = report.value?.items || []
  if (group.value) return group.value.items
  return filter.value ? items.filter((i) => i.state === filter.value) : items
})
const { page, count, subset } = paginate(() => filtered.value, 8)
const missed = computed(() => (report.value?.status.locked || 0) + (report.value?.status.missing || 0))
function selectGroup(i: number) {
  selected.value = selected.value === i ? -1 : i
  filter.value = ''
  reveal.value = true
}
function selectState(state: string) {
  selected.value = -1
  filter.value = filter.value === state ? '' : state
  reveal.value = true
}
watch(
  () => props.horizon,
  (n) => {
    h.value = n
  },
)
watch(
  () => [
    expanded.value,
    props.market,
    props.symbol,
    props.id,
    h.value,
    years.value,
    band.value,
    similar.value,
    retry.value,
  ],
  async (_, __, cleanup) => {
    report.value = undefined
    issue.value = filter.value = ''
    selected.value = hover.value = -1
    reveal.value = false
    if (!expanded.value) return
    const ctl = new AbortController()
    cleanup(() => ctl.abort())
    try {
      const result = await api.windows(
        {
          m: props.market,
          symbol: props.symbol,
          h: String(h.value),
          years: String(years.value),
          band: band.value ? '1' : '0',
          similar: similar.value ? '1' : '0',
        },
        ctl.signal,
      )
      if (ctl.signal.aborted) return
      if (result.id !== props.id || result.market !== props.market || result.symbol !== props.symbol)
        throw new Error('行情已切换，请重新打开股票')
      report.value = result
    } catch (e) {
      if (!ctl.signal.aborted) issue.value = message(e)
    }
  },
)
</script>

<template>
  <section class="holding-windows">
    <button class="window-heading" :aria-expanded="expanded" @click="expanded = !expanded">
      <ChartColumn />
      <b>个股持有期对照</b>
      <span>{{ symbol }} · {{ h }} 个交易日</span>
      <span>收益分布与期间下探</span>
      <ChevronDown />
    </button>
    <div class="window-body" v-if="expanded">
      <div class="options">
        <div class="segment">
          <button
            v-for="n in [5, 63]"
            :key="n"
            :class="{ on: h === n }"
            :aria-pressed="h === n"
            @click="h = n"
          >
            {{ n }} 日
          </button>
        </div>
        <select v-model="years" aria-label="持有期回看范围">
          <option :value="0">全部历史</option>
          <option v-for="n in [1, 3, 5, 10]" :key="n" :value="n">近 {{ n }} 年</option>
        </select>
        <label>
          <input v-model="band" type="checkbox" />
          限开盘区间
        </label>
        <label>
          <input v-model="similar" type="checkbox" />
          限相同趋势
        </label>
        <button v-if="report?.items.length" class="link" @click="exportWindows(report)">
          <Download />
          全部明细
        </button>
      </div>
      <div v-if="issue" class="warn" role="alert">
        {{ issue }}
        <button class="link" @click="retry++">重试</button>
      </div>
      <div v-else-if="!report" role="status">
        <LoaderCircle class="spin" />
        正在核对历史成交日
      </div>
      <template v-else>
        <div class="between wrap period-summary">
          <span v-if="report.items.length">{{ report.items.at(-1)!.day }} 至 {{ report.items[0].end }}</span>
          <span v-else>{{ report.first }} 至 {{ report.last }}</span>
          <span>
            按期完成
            <b>{{ report.count }} / {{ report.items.length }}</b>
            组
          </span>
        </div>
        <p v-if="similar && report.trend">
          按 {{ report.cutoff }} 的趋势筛选，个股{{
            report.trend.stock ? '在 20 日均线或以上' : '低于 20 日均线'
          }}，{{ report.benchmark }}{{ report.trend.market ? '在 60 日均线或以上' : '低于 60 日均线' }}。
        </p>
        <div v-if="stats" class="window-stats">
          <div>
            单期收益中位数
            <b :class="tone(stats.quantiles[2])">{{ pct(stats.quantiles[2]) }}</b>
            <small>加压后 {{ pct(stats.medianStress) }}</small>
          </div>
          <div>
            正收益占比
            <b>{{ pct(stats.positive / report.count, 1, false, false) }}</b>
            <small>{{ stats.positive }} / {{ report.count }} 组</small>
          </div>
          <div>
            超额中位数
            <b :class="tone(stats.medianSpread)">{{ pct(stats.medianSpread) }}</b>
            <small>跑赢基准 {{ stats.above }} 组</small>
          </div>
          <div>
            最深下探
            <b :class="tone(report.adverse)">{{ pct(report.adverse) }}</b>
            <small>{{ report.adverseStart || '缺完整路径' }}{{ report.adverseStart ? ' 起' : '' }}</small>
          </div>
        </div>
        <p v-else class="warn">
          {{
            report.items.length
              ? '当前条件下没有可按期完成的样本，可放宽条件对照。'
              : '历史日期不足以组成一个完整持有期。'
          }}
        </p>
        <p class="warn" v-if="missed">{{ missed }} 组到期缺价或受限，未计入收益，结果可能偏高。</p>
        <p class="warn" v-if="stats && report.count < report.sensitivity.minimum">
          完成样本少于 {{ report.sensitivity.minimum }} 组，个别结果影响较大。
        </p>
        <div class="window-chart" v-if="stats">
          <div class="between wrap">
            <b>扣费后单期收益</b>
            <span v-if="hint">
              {{ hint.label }} · {{ hint.items.length }} 组 ·
              {{ pct(hint.items.length / report.count, 1, false, false) }}
            </span>
            <span v-else>选择柱形查看对应日期</span>
          </div>
          <div class="bins" @mouseleave="hover = -1">
            <button
              v-for="(g, i) in groups"
              :key="i"
              :aria-label="g.label + '，' + g.items.length + ' 组'"
              :aria-pressed="i === selected"
              :class="{ active: i === selected }"
              :disabled="!g.items.length"
              @mouseenter="hover = i"
              @focus="hover = i"
              @blur="hover = -1"
              @click="selectGroup(i)"
            >
              <span class="column" :class="i < 6 ? 'down' : 'up'" :style="{ height: g.height }">
                <small v-if="g.items.length">{{ g.items.length }}</small>
              </span>
              <span v-if="g.tick" class="tick">{{ g.tick }}</span>
            </button>
          </div>
          <div class="quantiles">
            <span v-for="(v, i) of stats.quantiles" :key="i">
              P{{ [10, 25, 50, 75, 90][i] }}
              <b :class="tone(v)">{{ pct(v) }}</b>
            </span>
          </div>
        </div>
        <div v-if="report.items.length" class="outcomes">
          <button
            v-for="(n, k) of report.status"
            :key="k"
            :aria-pressed="filter === k"
            @click="selectState(k)"
          >
            {{ states[k] }} {{ n }}
          </button>
        </div>
        <div v-if="report.items.length" class="between wrap">
          <button class="link" :aria-expanded="reveal" @click="reveal = !reveal">
            逐期明细 · {{ filtered.length }} 组
            <ChevronDown />
          </button>
          <button v-if="filter || group" class="link" @click="selectState('')">显示全部</button>
          <div v-if="reveal && count > 1" class="pager-buttons">
            <button :disabled="page <= 1" @click="page--" aria-label="上一页样本"><ChevronLeft /></button>
            {{ page }} / {{ count }}
            <button :disabled="page >= count" @click="page++" aria-label="下一页样本">
              <ChevronRight />
            </button>
          </div>
        </div>
        <div class="window-scroll" v-if="reveal">
          <table>
            <thead>
              <tr>
                <th>观察日</th>
                <th>开盘至到期</th>
                <th>状态</th>
                <th>扣费后</th>
                <th>基准</th>
                <th>下探</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row of subset" :key="row.day">
                <td>{{ row.day }}</td>
                <td>
                  {{ row.open }}
                  <br />
                  {{ row.end }}
                </td>
                <td>{{ states[row.state] }}</td>
                <td :class="tone(row.net)">{{ pct(row.net) }}</td>
                <td :class="tone(row.benchmark)">{{ pct(row.benchmark) }}</td>
                <td :class="tone(row.adverse)">{{ pct(row.adverse) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="report.sensitivity.phases > 1">
          错开起点重算，有 {{ report.sensitivity.phases }} / {{ h }} 个起点各完成至少
          {{ report.sensitivity.minimum }} 组。单期中位数从 {{ pct(report.sensitivity.min) }} 到
          {{ pct(report.sensitivity.max) }}，各起点的样本彼此重叠。
        </p>
        <p>
          取 {{ symbol }} 历史日线，次日开盘至第 {{ h }} 个交易日收盘。每组扣
          {{ report.cost }} 个基点，压力情景另扣 {{ report.extra }} 个基点。基准为同期{{
            report.benchmark
          }}。只描述过去的价格变化，不代表历史推荐或未来胜率。
        </p>
        <details>
          <summary>样本口径与数据缺口</summary>
          <p>
            {{ report.source }} · 交易记录 {{ report.first }} 至 {{ report.last }}。以截至
            {{ report.cutoff }} 的基准交易日倒推，每隔 {{ h }} 日一组。先定日期再筛选，持有期不重叠。
          </p>
          <p>
            开盘区间用观察日收盘及近 14
            日真实波幅均值近似，未按报价单位取整。相同趋势同时比较观察日和最新日期时个股与 20 日均线、基准与
            60 日均线的位置。
          </p>
          <p>
            收益仅统计可按期进出的组，假设能按复权开收盘价成交。{{
              market === 'cn' ? '按板块估计涨跌停，前收盘缺失也视作到期受限。' : ''
            }}超额指每组扣费后收益减去同期基准，P10 至 P90
            为收益分位数。柱形含左不含右，首尾合并两端样本，零收益计入非负侧。
          </p>
          <p>
            最差单期
            {{
              stats ? pct(stats.minimum) + '（观察日 ' + stats.worst + '）' : '—'
            }}。下探按期间最低价相对开盘价计算，不扣费用。共
            {{ report.paths }} 组有完整低价记录，含到期受限组。{{
              report.paths < report.count + missed ? '缺少任一日最低价的组不计下探。' : ''
            }}
          </p>
        </details>
      </template>
    </div>
  </section>
</template>
<style scoped src="./holding-windows.css"></style>
