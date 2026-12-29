<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpDown, ArrowUp, ArrowDown, ChevronRight, LoaderCircle, Info, RotateCcw } from '@lucide/vue'
import { sortValue } from '../data'
import { leadState, type ReadingEntry } from '../reading'
import { pct, shortDate, tone } from '../format'
import type { Plan, ReferenceLead, Num } from '../types'
import type { Lens, RiskRow, Response } from '../candidateRisk'
import { basis, fundingValue, type FundingTable } from '../candidateActivity'

const props = defineProps<{
  items: Plan[]
  lens: Lens
  selected: number
  risk: RiskRow[]
  readings: ReadingEntry[]
  response?: Response
  funding?: FundingTable
  pending: boolean
  error: string
  paired: boolean
  stress: boolean
}>()
const emit = defineEmits<{ select: [index: number]; retry: []; open: [index: number] }>()
const isRisk = computed(() => props.lens === 'risk')
const isFlow = computed(() => props.lens === 'activity')
const meta = computed(() => basis[props.funding?.market || 'cn'])
const headers = computed(() =>
  isFlow.value
    ? meta.value.heading
    : isRisk.value
      ? ['年化波动', '中位盈亏', '最弱一期', '净赚且跑赢']
      : ['财报期末', '公告', '新闻', '资料核查'],
)
const sortBy = ref(-1),
  desc = ref(true)
function sort(i: number) {
  if (i < 0) {
    sortBy.value = -1
    desc.value = true
    return
  }
  desc.value = i === sortBy.value ? !desc.value : true
  sortBy.value = i
}
watch(
  [
    () => props.lens,
    () => props.items[0]?.market,
    () => props.items[0]?.horizon,
    () => props.items[0]?.asOf,
    () => props.items.map((p) => p.symbol).join(','),
  ],
  () => sort(-1),
)
const display = computed(() => {
  const rows = props.items.map((item, i) => {
    const r = props.risk[i]
    const e = props.readings[i]
    const a = props.funding?.items[i]
    const period = e?.report?.period
    const values: (Num | undefined)[] = isFlow.value
      ? [a?.latest, a?.short, a?.long, a?.percentile]
      : isRisk.value
        ? [r?.vol, r?.median, r?.adverse, r?.rate]
        : [
            period ? Number(period.replaceAll('-', '')) : null,
            e?.refs?.filing?.status === 'checked' ? e?.refs?.filing?.count : null,
            e?.refs?.news?.status === 'checked' ? e?.refs?.news?.count : null,
            e?.priority ? 3 : e?.gap ? 2 : e?.appointment ? 1 : 0,
          ]
    return { item, i, r, e, a, values }
  })
  if (sortBy.value >= 0)
    rows.sort((a, b) => sortValue(a.values[sortBy.value], b.values[sortBy.value], desc.value) || a.i - b.i)
  return rows
})
function shift(event: KeyboardEvent, dy: number) {
  const row = event.currentTarget as HTMLElement
  const next = dy > 0 ? row.nextElementSibling : row.previousElementSibling
  if (next instanceof HTMLButtonElement) {
    next.focus()
    emit('select', Number(next.dataset.index))
  }
}
function label(r?: ReferenceLead) {
  if (!r || r.status === 'unchecked') return '未查'
  if (r.status === 'partial') return '不全'
  return r.count ? r.count + ' 条' : '无匹配'
}
const sampleNote = computed(() => {
  if (props.paired) {
    const n = props.response?.common.length || 0
    return n ? '共 ' + n + ' 期' + (n < 12 ? ' · 样本少' : '') : '无共同区间'
  }
  return '各股日期可不同'
})
const tip = computed(() =>
  props.response
    ? '按近 20 日年化波动在本市场 ' +
      props.response.rated +
      ' 只可核的已评分股票中计算分位。圆点越靠右，波动越大。'
    : '近 20 日年化波动',
)
</script>

<template>
  <section
    :class="['candidate-lens', { evidence: lens === 'evidence', funding: isFlow }]"
    :aria-label="isRisk ? '候选风险对照' : isFlow ? '候选资金对照' : '资料覆盖对照'"
  >
    <template
      v-if="(isRisk && (pending || error || !response)) || (isFlow && (pending || error || !funding))"
    >
      <div class="lens-status" role="status">
        <template v-if="error">
          <span>{{ error }}</span>
          <button class="link" @click="$emit('retry')">{{ isFlow ? '重试加载资金' : '重试加载风险' }}</button>
        </template>
        <template v-else>
          <LoaderCircle class="spin" />
          {{ isFlow ? '正在读取本期资金资料' : '正在核对可比较的区间' }}
        </template>
      </div>
    </template>
    <template v-else>
      <header class="lens-row headings">
        <button
          @click="sort(-1)"
          :class="{ restoring: sortBy !== -1 }"
          :title="sortBy >= 0 ? '恢复原候选顺序' : '原候选顺序'"
        >
          <template v-if="sortBy >= 0">
            <RotateCcw />
            还原顺序
          </template>
          <template v-else>候选股票</template>
        </button>
        <button
          v-for="(s, j) in headers"
          :key="s"
          :class="{ sorting: sortBy === j }"
          :aria-label="'按' + s + '排序' + (sortBy === j ? (desc ? '，当前降序' : '，当前升序') : '')"
          @click="sort(j)"
        >
          <span>{{ s }}</span>
          <component :is="sortBy === j ? (desc ? ArrowDown : ArrowUp) : ArrowUpDown" />
        </button>
        <span></span>
      </header>
      <button
        v-for="{ item, i, r, e, a } in display"
        :key="item.symbol"
        :data-index="i"
        :aria-pressed="selected === i"
        :class="['lens-row', 'lens-stock', { chosen: selected === i }]"
        @click="$emit('select', i)"
        @dblclick="$emit('open', i)"
        @keydown.enter.prevent="$emit('open', i)"
        @keydown.up.prevent="shift($event, -1)"
        @keydown.down.prevent="shift($event, 1)"
      >
        <span class="ticker" :title="item.name + ' · ' + item.symbol">
          <span class="origin">{{ String(i + 1).padStart(2, '0') }}</span>
          <span>
            <b class="ellipsis">{{ item.name }}</b>
            <small class="ellipsis">{{ item.symbol }}</small>
          </span>
        </span>
        <template v-if="isRisk && r">
          <span
            class="vol"
            :title="tip + (r.percentile == null ? '' : ' 本股 ' + pct(r.percentile, 0, false, false))"
          >
            <b>{{ pct(r.vol, 1, false, false) }}</b>
            <span class="vol-scale" aria-hidden="true" v-if="r.percentile != null">
              <i :style="{ left: r.percentile * 100 + '%' }"></i>
            </span>
          </span>
          <span>
            <b :class="tone(r.median)">{{ pct(r.median) }}</b>
          </span>
          <span :title="r.worst ? r.worst[1] + ' 至 ' + r.worst[2] : undefined">
            <b :class="tone(r.adverse)">{{ pct(r.adverse) }}</b>
          </span>
          <span :title="r.reason || '可核 ' + r.total + ' 期 / 原有 ' + r.planned + ' 期'">
            <b v-if="r.n">{{ r.both }} / {{ r.n }}</b>
            <small v-if="r.reason" class="warn">待核对</small>
            <small v-else-if="!r.n || r.n < 12" class="warn">{{ r.n ? '样本少' : '不可比' }}</small>
            <small v-else-if="!paired">各自日期</small>
          </span>
        </template>
        <template v-else-if="isFlow && a && funding">
          <span
            v-for="(x, k) in [a.latest, a.short, a.long]"
            :key="k"
            :title="meta.heading[k] + ' · ' + fundingValue(funding.market, k, x, 2)"
          >
            <b :class="{ muted: x == null }">
              <span class="full-number">{{ fundingValue(funding.market, k, x, 2) }}</span>
              <span class="small-number">{{ fundingValue(funding.market, k, x) }}</span>
            </b>
            <small v-if="!k && x == null" class="warn">无记录</small>
          </span>
          <span class="vol" :title="'本股历史分位 · 有记录 ' + a.n + ' / ' + funding.days.length + ' 期'">
            <b>{{ fundingValue(funding.market, 3, a.percentile) }}</b>
            <span class="vol-scale" aria-hidden="true" v-if="a.percentile != null">
              <i :style="{ left: a.percentile * 100 + '%' }"></i>
            </span>
            <small v-else-if="a.n < meta.minimum">样本少</small>
          </span>
        </template>
        <template v-else-if="lens === 'evidence' && e">
          <span
            :class="{ warn: !e.refs?.recent }"
            :title="e.report?.published ? '披露 ' + e.report.published : '披露日待核'"
          >
            <b>{{ e.report?.period?.slice(0, 7) || '—' }}</b>
            <small>
              {{ !e.report?.period ? '缺财报' : e.refs?.recent ? e.report?.kind || '近期' : '较早' }}
            </small>
          </span>
          <span
            v-for="lead in e.sources"
            :key="lead.key"
            :class="{ warn: lead.record?.priority || lead.record?.status !== 'checked' }"
            :title="leadState(lead.record) + (lead.record?.lead ? ' · ' + lead.record.lead.title : '')"
          >
            <b>{{ label(lead.record) }}</b>
            <small>{{ lead.record?.lead ? shortDate(lead.record.lead.day) : '—' }}</small>
          </span>
          <span :title="e.gaps.join('，') || undefined">
            <b :class="['read-badge', { warn: e.priority || e.gap }]">
              {{ e.priority ? '标题待核' : e.gap ? '有缺口' : '已匹配' }}
            </b>
            <small v-if="e.companies[0]">{{ shortDate(e.companies[0].day) }} 日程</small>
          </span>
        </template>
        <ChevronRight />
      </button>
      <div class="lens-note">
        <template v-if="isRisk && response">
          <div class="lens-explain">
            <b :class="{ warn: !paired || response.common.length < 12 }">{{ sampleNote }}</b>
            <span>往返 {{ response.cost + (stress ? response.extra : 0) }} 基点</span>
            <span>波动中位 {{ pct(response.medianVol, 1, false, false) }}</span>
            <details>
              <summary aria-label="查看风险口径">
                <Info />
                口径
              </summary>
              <p>
                {{ tip }} 横线中点为市场中位。自最近收盘向前每
                {{ response.h }}
                个交易日一段，首日开盘到期末收盘，复权计价并扣费，未筛开盘区间。「净赚且跑赢」统计扣费后为正且超过同期{{
                  response.benchmark
                }}价格涨幅的次数，分母为参与统计的期数。缺少入场价、离场价或不满足模拟交易条件的区间不计。同日对照要求所有候选的观察日、开盘日和到期日均相同。样本少于
                12 期单独标注。历史区间与入选计划的表现分开。
              </p>
            </details>
          </div>
          <p v-if="paired && !response.common.length" class="warn">
            本组没有共同完整区间，取消“同日对照”可分股查看。
          </p>
          <p v-if="risk.some((row) => row.reason)" class="warn">
            {{
              risk
                .filter((row) => row.reason)
                .map((row) => row.symbol + ' ' + row.reason)
                .join(' · ')
            }}
          </p>
        </template>
        <template v-else-if="isFlow && funding">
          <div class="lens-explain">
            <b>{{ meta.title }}</b>
            <span>
              {{ funding.market === 'us' ? '仅场外成交' : funding.market === 'hk' ? '按周申报' : '人民币' }}
            </span>
            <span>未计入评分</span>
            <details>
              <summary aria-label="查看资金口径">
                <Info />
                口径
              </summary>
              <p>
                {{ meta.detail }} 按本股最近 {{ meta.periods[2] }} 期有记录的样本计算，至少需要
                {{ meta.minimum }} 期。圆点居中为第 50
                分位，靠右表示数值较高。统计日可能早于发布日期，缺失不计零。
              </p>
            </details>
          </div>
          <p class="warn" v-if="funding.partial">
            最新 {{ funding.partial }} 仅有部分市场数据。{{
              funding.day !== funding.partial ? '表中沿用较早的完整统计。' : ''
            }}
          </p>
          <p class="warn" v-if="funding.old">统计日期较早，需核查更新。</p>
          <p class="warn" v-if="funding.breaks">有 {{ funding.breaks }} 处数据不连续，跨越缺口的变化留空。</p>
        </template>
        <template v-else>日期对应所展示的标题，需复核的标题优先。条数仅含已匹配的公司资料。</template>
      </div>
    </template>
  </section>
</template>
<style scoped src="./candidate-lens.css"></style>
