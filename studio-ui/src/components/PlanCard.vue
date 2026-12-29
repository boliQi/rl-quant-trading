<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import type { Lens, RiskRow, Response } from '../candidateRisk'
import CandidateRiskPlot from './CandidateRiskPlot.vue'
import CandidateActivityPlot from './CandidateActivityPlot.vue'
import { basis, type Funding, type FundingTable } from '../candidateActivity'
import { Bookmark, ArrowUpRight, ArrowRight, LoaderCircle, CircleAlert } from '@lucide/vue'
import type { Plan, PlanChange } from '../types'
import type { Close } from '../trends'
import { readingEntry } from '../reading'
import { market, horizon, openStock, save, savedPlan, active, home, viewQuote } from '../state'
import { pct, price, planDate, tone, num } from '../format'
import PriceLine from './PriceLine.vue'
import WatchButton from './WatchButton.vue'
import RankProfile from './RankProfile.vue'
import CandidateCheck from './CandidateCheck.vue'
import OpeningScenario from './OpeningScenario.vue'
const trial = ref<InstanceType<typeof OpeningScenario>>()
const props = defineProps<{
  plan: Plan
  closes: Close[]
  pending: boolean
  error: boolean
  previous?: PlanChange
  lens?: Lens
  funding?: FundingTable
  fundingItem?: Funding
  fundingPending?: boolean
  fundingError?: string
  riskRow?: RiskRow
  riskResponse?: Response
  riskCost?: number
  riskPending?: boolean
  riskError?: string
  riskPaired?: boolean
}>()
defineEmits<{ retry: []; back: [] }>()
const chartDays = ref(60)
const panel = ref<'price' | 'ranks' | 'check'>('price')
const risk = computed(() => props.lens === 'risk')
const flow = computed(() => props.lens === 'activity')
watch(
  () => props.lens,
  (mode) => {
    panel.value = mode === 'evidence' ? 'check' : 'price'
  },
  { immediate: true },
)
watch(
  () => props.plan.symbol,
  () => {
    if (props.lens === 'evidence') panel.value = 'check'
  },
)
const reading = computed(() => (home.value ? readingEntry(props.plan, home.value) : undefined))
const ranks = computed(() => !!props.plan.comparison && panel.value === 'ranks')
const checking = computed(() => !!reading.value && panel.value === 'check')
const note = computed(
  () => props.plan.sizing.reason || (props.plan.alert ? '公告或新闻待复核' : '开盘进入区间后观察'),
)
</script>

<template>
  <aside class="card plan-preview">
    <div class="between">
      <button class="stock-name left" @click="openStock(plan.market, plan.symbol)" :title="plan.name">
        <span class="rows">
          <h2 class="ellipsis">{{ plan.name }}</h2>
          <ArrowUpRight />
        </span>
        <small class="ellipsis">
          {{ plan.symbol }}
          <i>·</i>
          {{ plan.sector }}
        </small>
      </button>
      <span v-if="risk" class="risk-period">历史 {{ plan.horizon }} 日区间</span>
      <span v-else-if="flow" class="risk-period">{{ basis[plan.market].title }}</span>
      <div v-else class="profile-pick" role="group" aria-label="候选详情">
        <button :aria-pressed="!ranks && !checking" @click="panel = 'price'">走势</button>
        <button v-if="plan.comparison" :aria-pressed="ranks" @click="panel = 'ranks'">排名</button>
        <button
          v-if="reading"
          :aria-pressed="checking"
          @click="panel = 'check'"
          :class="{ flag: reading.priority }"
          :title="reading.priority ? '有公告或新闻标题待核查' : '核查财报、公告与新闻'"
        >
          核查
        </button>
      </div>
      <WatchButton :m="plan.market" :symbol="plan.symbol" large />
    </div>
    <div class="between preview-quote">
      <div class="rows price-line">
        <strong>{{ price(plan.price, market) }}</strong>
        <span :class="tone(plan.change)">{{ pct(plan.change, 2, true) }}</span>
      </div>
      <small v-if="risk" class="risk-basis" :class="{ warn: riskRow && riskRow.n < 12 }">
        <template v-if="riskRow">
          {{ riskPaired ? '共同' : '各自' }} {{ riskRow.n }} 期 · 可核 {{ riskRow.total }} 期
        </template>
        <template v-else>历史对照</template>
      </small>
      <small v-else-if="flow">收盘 {{ plan.asOf }}</small>
      <small v-else-if="ranks">综合第 {{ num(plan.rank, 0) }} 名</small>
      <small v-else-if="checking" :class="{ warn: reading?.gap || reading?.priority }">
        {{ reading?.priority ? '有待核查标题' : reading?.gap ? '有资料缺口' : '已匹配三类资料' }}
      </small>
      <div v-else class="chart-time rows">
        <button class="open-k" title="打开行情中心" @click="viewQuote(plan.market, plan.symbol)">K 线</button>
        <button
          v-for="n in [20, 60, 120]"
          :key="n"
          :class="{ on: chartDays === n }"
          :aria-pressed="chartDays === n"
          @click="chartDays = n"
        >
          {{ n }}日
        </button>
      </div>
    </div>
    <template v-if="flow">
      <CandidateActivityPlot v-if="funding?.days.length && fundingItem" :book="funding" :item="fundingItem" />
      <div class="preview-graph placeholder" v-else>
        <LoaderCircle class="spin" v-if="fundingPending" />
        <span v-else>{{ fundingError ? '资金资料载入异常' : '本期没有资金统计' }}</span>
      </div>
    </template>
    <template v-else-if="risk">
      <CandidateRiskPlot
        v-if="riskRow?.n && riskResponse"
        :item="riskRow"
        :period="plan.horizon"
        :benchmark="riskResponse.benchmark"
        :cost="riskCost ?? riskResponse.cost"
      />
      <div v-else class="preview-graph placeholder risk-message">
        <LoaderCircle class="spin" v-if="riskPending" />
        <span v-else>
          {{
            riskError
              ? '暂未取得区间，请从风险表重试'
              : riskRow?.reason || (riskPaired ? '无共同区间，可取消同日对照' : '暂无完整区间')
          }}
        </span>
      </div>
    </template>
    <RankProfile
      v-else-if="plan.comparison && ranks"
      :data="plan.comparison"
      :market="plan.market"
      :horizon="plan.horizon"
      compact
    />
    <CandidateCheck v-else-if="checking && reading" :item="reading" :previous="previous" />
    <PriceLine
      v-else-if="closes.length > 1"
      :m="market"
      :values="closes"
      :benchmark="active.index.series"
      :index-name="active.index.name"
      :days="chartDays"
      class="preview-graph"
    />
    <div v-else class="preview-graph placeholder">
      <LoaderCircle class="spin" v-if="pending" />
      <button v-else-if="error" class="link" @click="$emit('retry')">重试加载走势</button>
      <span v-else>暂无走势</span>
    </div>
    <OpeningScenario :plan="plan" ref="trial" />
    <button
      class="levels"
      @click="trial?.show()"
      aria-label="开盘试算"
      aria-haspopup="dialog"
      title="输入开盘价，查看费用与跳空情景"
    >
      <span>
        <small>
          开盘观察区间
          <em>试算</em>
        </small>
        <b class="brand">{{ price(plan.levels.low, market) }} – {{ price(plan.levels.high, market) }}</b>
      </span>
      <span>
        <small>失效线</small>
        <b>{{ price(plan.levels.invalid, market) }}</b>
      </span>
      <span>
        <small>上方复核</small>
        <b>{{ price(plan.levels.review, market) }}</b>
      </span>
    </button>
    <div class="thesis" v-if="!risk && !flow">
      <div class="between">
        <h4>{{ horizon === '5' ? '短期观察' : '长期观察' }}</h4>
        <small>{{ planDate(plan.entry, plan.asOf) }} – {{ planDate(plan.expires, plan.asOf) }}</small>
      </div>
      <p>{{ plan.reason[horizon === '63' ? 1 : 0] || plan.reason[0] }}</p>
      <button
        class="rows review-line"
        :class="{ warn: plan.alert || plan.sizing.reason }"
        @click="openStock(market, plan.symbol, plan.alert ? 'news' : 'plan')"
      >
        <CircleAlert />
        {{ note }}
      </button>
    </div>
    <div class="preview-actions">
      <button class="btn primary" @click="openStock(market, plan.symbol, 'plan')">
        查看完整计划
        <ArrowRight />
      </button>
      <button
        class="btn"
        :class="{ tint: savedPlan(plan) }"
        @click="save(plan)"
        :title="'模拟上限 ' + num(plan.sizing.shares, 0) + ' 股'"
      >
        <Bookmark :fill="savedPlan(plan) ? 'currentColor' : 'none'" />
        {{ savedPlan(plan) ? '已保存' : '保存计划' }}
      </button>
    </div>
    <button v-if="lens && lens !== 'price'" class="link return-table" @click="$emit('back')">
      返回候选表
    </button>
  </aside>
</template>

<style scoped>
.plan-preview {
  scroll-margin-block: 66px 60px;
  container: preview / inline-size;
  display: flex;
  flex-direction: column;
  padding: 21px 23px 20px;
  gap: 14px;
  min-width: 0;
}
.risk-period {
  color: var(--sub);
  background: var(--flat);
  border-radius: 6px;
  padding: 5px 8px;
  white-space: nowrap;
  font-size: 12px;
}
.risk-message {
  line-height: 1.55;
  text-align: center;
}
.risk-basis {
  white-space: nowrap;
}
.return-table {
  display: none;
}
@media (max-width: 900px) {
  .return-table {
    display: flex;
    align-self: center;
  }
}
.profile-pick {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-inline: 6px;
  padding: 3px;
  border-radius: 8px;
  background: var(--soft);
}
.profile-pick button {
  position: relative;
  color: var(--sub);
  font-size: 12px;
  padding: 5px 8px;
  white-space: nowrap;
  border-radius: 6px;
}
.profile-pick .flag::after {
  content: '';
  position: absolute;
  right: 1px;
  top: 2px;
  width: 5px;
  height: 5px;
  background: var(--gold);
  border-radius: 50%;
}
@container preview (max-width:300px) {
  .profile-pick button {
    padding: 5px 6px;
  }
  .plan-preview .stock-name h2 {
    font-size: 16px;
  }
  .plan-preview .stock-name .lucide {
    display: none;
  }
  .profile-pick {
    margin-inline: 4px;
  }
  .plan-preview .preview-quote .price-line {
    gap: 5px;
  }
  .plan-preview .preview-quote .price-line strong {
    font-size: 21px;
  }
}
.profile-pick [aria-pressed='true'] {
  color: var(--brand);
  font-weight: 600;
  background: var(--surface);
  box-shadow: 0 0 0 1px var(--edge);
}
.stock-name {
  flex: 1;
  min-width: 0;
}
.stock-name .lucide {
  color: var(--muted);
  width: 16px;
  height: 16px;
}
.stock-name h2 {
  font-size: 19px;
  line-height: 1.35;
}
.stock-name:hover h2,
.stock-name:hover .lucide {
  color: var(--brand);
}
.stock-name small {
  display: block;
  margin-top: 3px;
}
.stock-name small i {
  font-style: normal;
  margin: 0 3px;
}
.preview-quote {
  gap: 6px;
  flex-wrap: wrap;
}
.price-line {
  align-items: baseline;
  gap: 9px;
  line-height: 1.25;
}
.price-line strong {
  font-size: 25px;
  font-weight: 645;
  letter-spacing: -0.8px;
}
.price-line span {
  font-weight: 600;
  font-size: 13px;
}
.chart-time {
  gap: 2px;
}
.chart-time button {
  padding: 4px 7px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 500;
  line-height: 16px;
  color: var(--sub);
  white-space: nowrap;
}
.chart-time button.on {
  background: var(--brand-bg);
  color: var(--brand);
  font-weight: 620;
}
.chart-time button:hover {
  color: var(--brand);
}
.preview-graph {
  flex: 1;
  min-height: 120px;
  margin-bottom: 4px;
}
.placeholder {
  display: grid;
  place-items: center;
  color: var(--muted);
}
.levels {
  display: flex;
  width: 100%;
  text-align: left;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 13px 16px;
  background: var(--flat);
  border-radius: 10px;
  border: 1px solid var(--line);
}
.levels b {
  display: block;
  font-size: 14px;
  margin-top: 3px;
  letter-spacing: -0.2px;
  white-space: nowrap;
}
.levels small {
  display: block;
  white-space: nowrap;
}
.levels:hover,
.levels:focus-visible {
  border-color: var(--brand-edge);
  background: var(--brand-faint);
}
.levels em {
  border-radius: 4px;
  background: var(--brand-bg);
  color: var(--brand-strong);
  font-size: 11px;
  padding: 1px 4px;
  font-style: normal;
}
.levels > span:nth-child(n + 2) {
  text-align: right;
}
.thesis h4 {
  font-size: 13px;
}
.thesis p {
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--sub);
  margin: 5px 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.review-line {
  font-size: 12px;
  gap: 5px;
  color: var(--brand);
}
.review-line .lucide {
  width: 14px;
  height: 14px;
}
.review-line:hover {
  text-decoration: underline;
}
.preview-actions {
  display: flex;
  gap: 10px;
  margin-top: 1px;
}
.preview-actions .btn {
  flex: 1;
}
.preview-actions .primary {
  flex: 1.45;
}
@media (max-width: 1360px) {
  .plan-preview {
    gap: 12px;
    padding: 18px;
  }
  .levels {
    padding: 12px;
  }
  .levels b {
    font-size: 13px;
  }
  .chart-time button {
    padding-inline: 5px;
  }
  .preview-actions .btn {
    padding-inline: 10px;
  }
}
@media (max-width: 1150px) {
  .price-line strong {
    font-size: 23px;
  }
  .chart-time button {
    padding-inline: 4px;
  }
  .levels b {
    font-size: 12px;
  }
  .levels small {
    font-size: 11px;
  }
  .plan-preview {
    padding: 16px;
  }
  .preview-actions .btn {
    padding-inline: 7px;
  }
}
@media (max-width: 380px) {
  .profile-pick button {
    padding-inline: 6px;
  }
  .preview-actions .btn {
    font-size: 12px;
    padding-inline: 5px;
  }
  .levels {
    padding: 10px 8px;
    gap: 4px;
    flex-wrap: wrap;
  }
}
@media (max-width: 900px) {
  .preview-graph {
    min-height: 153px;
  }
  .levels b {
    font-size: 15px;
  }
  .levels small {
    font-size: 12px;
  }
  .levels {
    justify-content: space-around;
  }
}
</style>
