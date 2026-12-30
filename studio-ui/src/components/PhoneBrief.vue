<script setup lang="ts">
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import type { Horizon } from '../types'
import { reviewDates, downloadCalendar } from '../reviewCalendar'
import PriceLine from './PriceLine.vue'
import PhoneChecks from './PhoneChecks.vue'
import { names } from '../format'
import {
  type BriefReport,
  type Note,
  gate,
  px,
  signed,
  timestamp,
  tint,
  trace,
  windows,
  tenor,
} from '../pocket'

const props = defineProps<{ report: BriefReport; preview?: boolean }>()
const index = ref(0),
  h = ref<Horizon>('63')
const selected = ref('')
const chartDays = ref(60)
const labels: Record<string, string> = names
const m = computed(() => props.report.markets[index.value] || props.report.markets[0])
const group = computed(() => m.value.groups[h.value])
const schedule = computed(() => reviewDates(props.report, m.value.market, h.value))
const now = ref(Date.now())
const breadth = computed(() => {
  const b = m.value.breadth,
    n = Math.max(1, b.up + b.flat + b.down)
  return { hot: (100 * b.up) / n, cool: (100 * b.down) / n }
})
function sync() {
  now.value = Date.now()
}
let timer: ReturnType<typeof setInterval>
onMounted(() => {
  timer = setInterval(sync, 30000)
  document.addEventListener('visibilitychange', sync)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', sync)
})
watch([m, h], () => {
  sync()
  selected.value = ''
})
const messages = computed(() => [...m.value.risk.reasons, ...group.value.notes])
const compact = ref(false)
const summaryRoot = ref<HTMLElement>()
const status = (p: Note) => gate(p, now.value, m.value)
const ready = computed(() => group.value.items.filter((p) => status(p) === '模拟候选').length)
const closed = computed(() => group.value.items.every((p) => status(p) === '开盘已过'))
const checkTime = computed(() => group.value.items.some((p) => status(p) === '时间待核'))
const withNews = computed(() => group.value.items.filter((p) => p.checks?.news.count).length)
const dated = computed(
  () => group.value.items.filter((p) => p.financial?.published || p.financial?.noticeDay).length,
)
const reportLabel = (p: Note) => {
  const f = p.financial
  if (!f) return '缺资料'
  if (!f.recent) return '已过期'
  return f.published ? '披露日' : f.noticeDay ? '公告日' : f.observed ? '采集日' : '日期待核'
}
async function expandCard(symbol: string) {
  compact.value = false
  selected.value = symbol
  await nextTick()
  const btn = summaryRoot.value?.querySelector<HTMLButtonElement>('.summary[aria-expanded="true"]')
  btn?.focus({ preventScroll: true })
  btn?.scrollIntoView({ block: 'start' })
}
async function compareList(symbol = '') {
  selected.value = ''
  compact.value = true
  await nextTick()
  const list = summaryRoot.value?.querySelector<HTMLElement>('.brief-compare')
  const rows = list?.querySelectorAll<HTMLButtonElement>('button')
  const active = group.value.items.findIndex((p) => p.symbol === symbol)
  rows?.[Math.max(active, 0)]?.focus({ preventScroll: true })
  list?.scrollIntoView({ block: 'nearest' })
}
</script>
<template>
  <div class="folio" :class="{ preview }" aria-label="三地随身简报">
    <header class="folio-head">
      <div class="brand-line">
        <b>
          <i></i>
          知衡投研
        </b>
        <span>随身简报</span>
        <time>{{ timestamp(report.created).slice(5) }}</time>
      </div>
      <nav aria-label="简报市场">
        <button
          v-for="(v, i) in report.markets"
          :key="v.market"
          @click="index = i"
          :aria-pressed="i === index"
        >
          {{ v.name }}
        </button>
      </nav>
      <div class="intro">
        <span>{{ m.index.name }}</span>
        <b>
          {{ m.index.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}
        </b>
        <strong :class="tint(m.index.r1)">{{ signed(m.index.r1 == null ? null : m.index.r1 * 100) }}</strong>
        <i>{{ m.risk.state }}</i>
      </div>
      <svg
        class="breadth"
        width="100%"
        height="4"
        preserveAspectRatio="none"
        viewBox="0 0 100 4"
        aria-hidden="true"
      >
        <rect x="0" y="0" height="4" width="100" fill="#91a4b0" />
        <rect x="0" y="0" height="4" :width="breadth.hot" fill="#ff8784" />
        <rect :x="100 - breadth.cool" y="0" height="4" :width="breadth.cool" fill="#57d3bd" />
      </svg>
      <div class="width-label">
        <span class="hot">涨 {{ m.breadth.up }}</span>
        <span>平 {{ m.breadth.flat }}</span>
        <span class="cool">跌 {{ m.breadth.down }}</span>
      </div>
      <div class="cut">
        {{ m.asOf }} {{ m.provisional ? '待核对' : '收盘' }} · {{ m.currency }}
        <span>{{ m.rated.toLocaleString() }} 只评分</span>
      </div>
    </header>
    <div ref="summaryRoot" class="paper">
      <div v-if="m.provisional" class="past">收盘报价尚未核定，暂停观察日程。请在电脑核对后重新领取。</div>
      <div v-else-if="m.stale" class="past">收盘快照已过期，请在电脑更新后重新领取。</div>
      <nav aria-label="简报周期">
        <button v-for="t in windows" :key="t" :aria-pressed="t === h" @click="h = t">{{ tenor(t) }}</button>
      </nav>
      <div v-if="group.items.length" class="check-strip" aria-label="当期覆盖">
        <span>
          <b v-if="m.stale || m.provisional">待更新</b>
          <b v-else-if="closed">开盘已过</b>
          <b v-else-if="!ready">{{ checkTime ? '时间待核' : '仅观察' }}</b>
          <b v-else>模拟 {{ ready }} 只</b>
          本组状态
        </span>
        <span>
          <b>
            {{
              group.items.every((p) => p.financial !== undefined) ? dated + ' / ' + group.items.length : '—'
            }}
          </b>
          有披露或公告日
        </span>
        <span>
          <b>{{ group.items.every((p) => p.checks) ? withNews + ' / ' + group.items.length : '—' }}</b>
          匹配个股新闻
        </span>
      </div>
      <details v-if="messages.length" class="check" :key="m.market + h">
        <summary>
          {{ messages[0] }}
          <span v-if="messages.length > 1">+{{ messages.length - 1 }}</span>
        </summary>
        <p v-for="x in messages.slice(1)" :key="x">{{ x }}</p>
        <p>风险判断来自本次生成时的市场状态与历史验证，可能随行情变化。</p>
      </details>
      <div class="heading">
        <b>{{ h === '5' ? '短期观察' : '中长期观察' }} · {{ group.items.length }}</b>
        <div v-if="group.items.length" class="read-mode" role="group" aria-label="候选布局">
          <button :aria-pressed="!compact" @click="compact = false">卡片</button>
          <button :aria-pressed="compact" @click="compareList()">对照</button>
        </div>
      </div>
      <div v-if="compact && group.items.length" class="brief-compare">
        <div class="cmp-head">
          <span>公司</span>
          <span :class="{ chosen: h === '5' }">5 日</span>
          <span :class="{ chosen: h === '63' }">63 日</span>
          <span>财报时间</span>
        </div>
        <button
          v-for="p in group.items"
          :key="p.symbol"
          :aria-label="p.name + ' 展开资料'"
          @click="expandCard(p.symbol)"
        >
          <span>
            <b>{{ p.name }}</b>
            <small>{{ p.symbol }}</small>
          </span>
          <b :class="{ chosen: h === '5' }">{{ p.position?.ranks[0]?.toLocaleString() || '—' }}</b>
          <b :class="{ chosen: h === '63' }">{{ p.position?.ranks[1]?.toLocaleString() || '—' }}</b>
          <span class="cmp-date" :class="{ caution: !p.financial?.recent || !p.financial?.published }">
            {{ reportLabel(p) }}
            <small v-if="p.financial?.recent">
              {{ (p.financial.published || p.financial.noticeDay || p.financial.observed)?.slice(5) }}
            </small>
          </span>
        </button>
        <p>两列名次取自同一行情日的综合评分池。点公司看日期来源、排名复算和风险。公告日与采集日单独标记。</p>
      </div>
      <template v-else>
        <article v-for="p in group.items" :key="p.symbol">
          <button
            class="summary"
            :aria-expanded="selected === p.symbol"
            @click="selected = selected === p.symbol ? '' : p.symbol"
          >
            <div class="head-row">
              <div class="company">
                <b>{{ p.name }}</b>
                <small>{{ p.symbol }} · 排名 {{ p.rank }}</small>
              </div>
              <svg
                v-if="p.spark.length"
                viewBox="0 0 84 31"
                :aria-label="'近 ' + p.spark.length + ' 个交易日复权走势'"
                role="img"
              >
                <polyline
                  :points="trace(p.spark)"
                  :class="tint(p.spark[p.spark.length - 1] - 1)"
                  stroke="currentColor"
                  stroke-width="1.65"
                  fill="none"
                />
              </svg>
              <div class="quote">
                <b>{{ px(p.price, m.market) }}</b>
                <strong :class="tint(p.change)">{{ signed(p.change) }}</strong>
              </div>
            </div>
            <div class="badges">
              <b :class="{ stop: status(p) !== '模拟候选' }">{{ status(p) }}</b>
              <span>评分 {{ p.score.toFixed(1) }}</span>
              <span>行业 · {{ p.sector || '待核对' }}</span>
              <i aria-hidden="true">⌄</i>
            </div>
            <div class="levels">
              <span>
                开盘观察区间
                <b>{{ px(p.levels.low, m.market) }} – {{ px(p.levels.high, m.market) }}</b>
              </span>
              <span>
                失效线
                <b>{{ px(p.levels.invalid, m.market) }}</b>
              </span>
              <span>
                上方复核
                <b>{{ px(p.levels.review, m.market) }}</b>
              </span>
            </div>
          </button>
          <div v-if="selected === p.symbol" class="brief-detail">
            <div v-if="status(p) !== '模拟候选'" class="hold">
              <p v-if="status(p) === '时间待核'">开盘时间不完整，请在电脑更新后重新领取。</p>
              <p v-if="status(p) === '开盘已过' && !p.blockers.includes('本次开盘观察时间已过')">
                已过本次开盘时间，请重新核对最新研究。
              </p>
              <p v-if="status(p) === '待更新' && !p.blockers.length">请在电脑核对收盘行情后重新领取。</p>
              <p v-for="v in p.blockers" :key="v">{{ v }}</p>
            </div>
            <h3>
              观察日程
              <small>交易所当地日期</small>
            </h3>
            <div class="steps">
              <span>
                开盘
                <b>{{ p.entry }}</b>
              </span>
              <span>
                复核
                <b>{{ p.midReview }}</b>
              </span>
              <span v-if="p.secondReview">
                再核
                <b>{{ p.secondReview }}</b>
              </span>
              <span>
                结束
                <b>{{ p.expires }}</b>
              </span>
            </div>
            <p v-if="status(p) === '模拟候选'">{{ p.condition }}</p>
            <p>{{ p.exit }}</p>
            <div v-if="p.closes && p.closes.length > 1" class="phone-chart">
              <div class="chart-head">
                <h3>收盘走势</h3>
                <div role="group" aria-label="走势图范围">
                  <button
                    v-for="n in [20, 60, 120]"
                    :key="n"
                    :aria-pressed="chartDays === n"
                    @click="chartDays = n"
                  >
                    {{ n }}日
                  </button>
                </div>
              </div>
              <PriceLine
                :values="p.closes"
                :benchmark="m.index.series || []"
                :index-name="m.index.name"
                :days="chartDays"
                :m="m.market"
              />
              <small>横向滑动查看前复权收盘价，点指数对比同期涨跌幅。</small>
            </div>
            <PhoneChecks :item="p" :as-of="m.asOf" :h="h" :rated="m.rated" />
            <details class="phone-ranks" v-if="p.comparison">
              <summary>
                <b>量价排名</b>
                {{ labels[p.comparison.method] }} · 第
                {{ p.comparison.places[p.comparison.method].toLocaleString() }} 名
              </summary>
              <div
                class="phone-rank"
                v-for="(n, k) in p.comparison.places"
                :key="k"
                :class="{ used: k === p.comparison.method }"
              >
                <span>{{ labels[k] }}</span>
                <i>
                  <i :style="{ width: (100 * (p.comparison.total + 1 - n)) / p.comparison.total + '%' }"></i>
                </i>
                <b>{{ n.toLocaleString() }}</b>
              </div>
              <small>
                量价池共
                {{ p.comparison.total.toLocaleString() }}
                只，数字越小越靠前。高亮方法参与本期综合评分，名次不代表收益率。
              </small>
            </details>
            <h3>研究依据</h3>
            <ul>
              <li v-for="v in p.reason" :key="v">{{ v }}</li>
            </ul>
            <h3>需复核的风险</h3>
            <ul>
              <li v-for="v in p.warnings" :key="v">{{ v }}</li>
            </ul>
            <template v-if="p.events.length">
              <h3>日历线索</h3>
              <p v-for="v in p.events" :key="v.day + v.title">
                <time>{{ v.day }}</time>
                {{ v.title }}
              </p>
            </template>
            <template v-if="p.leads.length">
              <h3>公告与资讯</h3>
              <section v-for="item in p.leads" :key="item.title + item.kind">
                <small>{{ item.kind }} · {{ item.source }} · {{ item.day }}</small>
                <a v-if="item.url" :href="item.url" rel="noreferrer noopener" target="_blank">
                  {{ item.title }} ↗
                </a>
                <p v-else>{{ item.title }}</p>
              </section>
            </template>
            <div class="fold-row">
              <button class="fold" @click="compareList(p.symbol)">返回对照</button>
              <button class="fold" @click="selected = ''">收起详情 ↑</button>
            </div>
          </div>
        </article>
      </template>
      <p v-if="!group.items.length">当前没有可展示的候选。</p>
      <footer>
        <div v-if="!preview && schedule.length" class="dates">
          <button @click="downloadCalendar(report, m.market, h)">
            导出本组复核日历 · {{ schedule.length }} 项
          </button>
          <p>含候选代码。日程为开盘和收盘后 45 分钟，静态文件不随计划更新。</p>
        </div>
        <b>只读快照 · 仅供研究与模拟</b>
        <p>
          更新于
          {{
            timestamp(m.created)
          }}，以本机时区显示。日程按交易所当地时间，周期按交易日。区间和评分均不代表收益承诺。
        </p>
        <p>默认规则未使用个人持仓或预算。开盘跳空越过区间即放弃，实际损失可能超过估计。</p>
        <p v-if="!preview">本页不自动更新。刷新可能丢失简报，请在电脑上重新生成或保存 PDF。</p>
      </footer>
    </div>
  </div>
</template>
<style scoped src="./phone.css"></style>
