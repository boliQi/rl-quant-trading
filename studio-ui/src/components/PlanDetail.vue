<script setup lang="ts">
import { computed, ref } from 'vue'
import OpeningScenario from './OpeningScenario.vue'
import IndustryNotes from './IndustryNotes.vue'
import MethodCheck from './MethodCheck.vue'
import RankProfile from './RankProfile.vue'
import HoldingWindows from './HoldingWindows.vue'
import {
  CalendarRange,
  ShieldAlert,
  ListChecks,
  Landmark,
  Settings2,
  ArrowUpRight,
  Lightbulb,
  TriangleAlert,
  ChartNoAxesCombined,
  Info,
} from '@lucide/vue'
import { num, pct, price, shortDate, safeLink, parts, horizonName, dt } from '../format'
import { go, home } from '../state'
import type { Plan, Horizon } from '../types'
const props = defineProps<{ plan: Plan; historical?: boolean }>()
const trial = ref<InstanceType<typeof OpeningScenario>>()
const m = computed(() => props.plan.market)
const data = computed(() => home.value!.markets[m.value])
const weights = computed(() => data.value.weights[String(props.plan.horizon) as Horizon])
const diagnostic = computed(() => data.value.plans[String(props.plan.horizon) as Horizon]?.diagnostic)
const detailText = computed(() => {
  const p = props.plan
  if (p.sizing.reason) return p.sizing.reason + '，该计划仅作观察。'
  if (p.status === 'paper') return '量价验证仍有局限，已下调模拟风险额度。'
  return '区间根据近期波动计算，需自行核对公告、价格和交易规则。'
})
</script>
<template>
  <div class="plan-detail">
    <section v-if="!historical && !plan.member" class="hint">
      <Info />
      此股不在当前组合中，以下为独立测算，未扣除组合已用额度。
    </section>
    <div class="hint" :class="plan.sizing.reason ? 'caution' : 'positive'">
      <TriangleAlert v-if="plan.sizing.reason" />
      <ShieldAlert v-else />
      <div>
        {{ detailText }}
        <span v-if="plan.blockers.length > 1">{{ plan.blockers.slice(1).join('、') }}。</span>
      </div>
    </div>
    <div class="levels">
      <div class="band">
        <small>开盘观察区间 · {{ plan.currency }}</small>
        <strong>{{ price(plan.levels.low, m) }} – {{ price(plan.levels.high, m) }}</strong>
      </div>
      <div>
        <small>失效线</small>
        <strong>{{ price(plan.levels.invalid, m) }}</strong>
      </div>
      <div>
        <small>上方复核线</small>
        <strong>{{ price(plan.levels.review, m) }}</strong>
      </div>
      <div>
        <small>每股风险估算</small>
        <strong>{{ price(plan.levels.lossPerShare, m) }}</strong>
      </div>
    </div>
    <section>
      <div class="between">
        <h3 class="title-icon">
          <CalendarRange />
          {{ horizonName(plan.horizon) }}节奏
        </h3>
        <small>按市场当地交易日 · {{ plan.horizon }} 日</small>
      </div>
      <div class="timeline">
        <div
          v-for="p in [
            [plan.asOf, '收盘基准'],
            [plan.entry, '开盘观察'],
            [plan.midReview, plan.secondReview ? '首次复核' : '过程复核'],
            ...(plan.secondReview ? [[plan.secondReview, '二次复核']] : []),
            [plan.expires, '到期复盘'],
          ]"
          :key="p[0]"
          :title="p[0]"
        >
          <div><span class="dot"></span></div>
          <b>
            <span v-if="plan.expires.slice(0, 4) !== plan.asOf.slice(0, 4)" class="scope-year">
              {{ p[0].slice(0, 4) }}
            </span>
            <time :datetime="p[0]">{{ shortDate(p[0]) }}</time>
          </b>
          <small>{{ p[1] }}</small>
        </div>
      </div>
      <p>开盘北京时间 {{ dt(plan.opening, true) }}。{{ plan.condition }}</p>
      <p>{{ plan.exit }}</p>
      <div class="agenda-box" v-if="plan.events?.length">
        <small>跟踪期内日程 · 日期按来源所在地</small>
        <a
          v-for="e in plan.events"
          :key="e.day + e.title"
          class="rows"
          :href="safeLink(e.url)"
          target="_blank"
          rel="noopener noreferrer"
        >
          <span>{{ e.day }}</span>
          <b>{{ e.title }}</b>
          <ArrowUpRight />
        </a>
      </div>
    </section>
    <section>
      <div class="between">
        <h3 class="title-icon">
          <ListChecks />
          模拟仓位
        </h3>
        <OpeningScenario v-if="!historical" ref="trial" :plan="plan" />
        <div class="rows wrap">
          <button v-if="!historical" class="link" aria-haspopup="dialog" @click="trial?.show()">
            开盘试算
          </button>
          <button v-if="!historical" class="link" @click="go('settings', m)">
            <Settings2 />
            预算设置
          </button>
        </div>
      </div>
      <div class="stats-grid">
        <div>
          <small>股数上限</small>
          <b>{{ num(plan.sizing.shares, 0) }} 股</b>
        </div>
        <div>
          <small>占用资金</small>
          <b>{{ num(plan.sizing.cost) }}</b>
        </div>
        <div>
          <small>占本市场预算</small>
          <b>{{ pct(plan.sizing.exposure, 2, false, false) }}</b>
        </div>
        <div>
          <small>至失效线估损</small>
          <b>{{ num(plan.sizing.loss) }}</b>
        </div>
        <div>
          <small>单笔风险额度</small>
          <b>{{ num(plan.sizing.riskBudget) }}</b>
        </div>
        <div>
          <small>最小股数 / 步长</small>
          <b>{{ num(plan.lot, 0) }} / {{ plan.sizing.step }}</b>
        </div>
        <div>
          <small>最小股数所需</small>
          <b>{{ num(plan.sizing.oneLot) }}</b>
        </div>
        <div>
          <small>风险额度系数</small>
          <b>{{ pct(plan.scale, 1, false, false) }}</b>
        </div>
      </div>
      <small class="note">
        按观察上沿与
        {{ plan.costBps }}
        个基点往返成本预留资金。失效线只触发复核，跳空、停牌、汇率与实际费用都可能扩大损失。
      </small>
    </section>
    <section>
      <h3 class="title-icon">
        <Lightbulb />
        入选依据
      </h3>
      <ul>
        <li v-for="line in plan.reason" :key="line">{{ line }}</li>
      </ul>
      <div class="between score-head">
        <span>
          综合分
          <b>{{ num(plan.score, 1) }}</b>
        </span>
        <span v-if="!historical">本市场排名 {{ plan.rank }} / {{ num(data.coverage.rated, 0) }}</span>
      </div>
      <div class="score-grid">
        <div v-for="(val, key) in plan.parts" :key="key" class="score-row">
          <span>
            {{ parts[key] }}
            <small v-if="!historical">{{ weights[key] }}%</small>
          </span>
          <i><i :style="{ width: val + '%' }"></i></i>
          <b>{{ num(val, 1) }}</b>
        </div>
      </div>
      <p class="deductions" v-if="Object.keys(plan.deductions).length">
        扣分项
        <span class="pill caution" v-for="(d, label) in plan.deductions" :key="label">
          {{ label }} −{{ d }}
        </span>
      </p>
      <small class="note">
        因子按同市场可用样本比较。缺值可按中性分 50 计，财报、估值缺失另有扣分。综合分不能解读成上涨概率。
      </small>
    </section>
    <section>
      <h3 class="title-icon">
        <ShieldAlert />
        风险与反向证据
      </h3>
      <a
        v-if="plan.alert"
        class="flag-story"
        :href="safeLink(plan.alert.url)"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span>{{ plan.alert.day }} · {{ plan.alert.title }}</span>
        <ArrowUpRight />
      </a>
      <ul>
        <li v-for="line in plan.warnings" :key="line">{{ line }}</li>
      </ul>
      <div class="hint caution" v-if="!historical && diagnostic?.notes.length">
        <ChartNoAxesCombined />
        <div class="grow">量价历史验证中，{{ diagnostic.notes.join('，') }}。</div>
        <button class="link" @click="go('validation', m)">查看验证</button>
      </div>
    </section>
    <section v-if="!historical && plan.comparison">
      <RankProfile :data="plan.comparison" :market="m" :horizon="plan.horizon" />
    </section>
    <MethodCheck v-if="!historical" :market="m" :h="String(plan.horizon) as Horizon" />
    <HoldingWindows
      v-if="!historical"
      :key="m + plan.symbol"
      :market="m"
      :symbol="plan.symbol"
      :id="data.id"
      :horizon="plan.horizon"
    />
    <IndustryNotes
      v-if="plan.industry?.question"
      :market="m"
      :sector="plan.sector"
      :records="plan.industry.items"
      :question="plan.industry.question"
      :historical="historical"
    />
    <section v-if="plan.policy.length">
      <h3 class="title-icon">
        <Landmark />
        相关政策与数据
      </h3>
      <a
        v-for="story in plan.policy"
        :key="story.url"
        class="flag-story policy"
        :href="safeLink(story.url)"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span>{{ story.source }} · {{ story.title }}</span>
        <ArrowUpRight />
      </a>
      <small class="note">按行业关键词匹配，仅提示可能的关联。实际影响请核对原文。</small>
    </section>
  </div>
</template>
<style scoped>
.agenda-box {
  padding: 12px 14px;
  background: var(--flat);
  border-radius: 9px;
  margin-top: 13px;
}
.agenda-box a {
  font-size: 12px;
  margin-top: 7px;
  align-items: start;
}
.agenda-box a span {
  white-space: nowrap;
}
.agenda-box .lucide {
  width: 14px;
  height: 14px;
  margin-left: auto;
}
.agenda-box a:hover b {
  color: var(--brand);
}
.plan-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}
section:not(.hint) {
  border-top: 1px solid var(--line);
  padding-top: 19px;
}
h3 {
  margin-bottom: 3px;
}
.levels {
  display: grid;
  grid-template-columns: 1.55fr 1fr 1fr 1fr;
  gap: 12px;
  padding: 17px 18px;
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 11px;
}
.levels small,
.stats-grid small {
  display: block;
  margin-bottom: 3px;
}
.levels strong {
  font-size: 17px;
  letter-spacing: -0.35px;
  white-space: nowrap;
}
.levels .band strong {
  color: var(--brand);
}
.timeline {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  margin: 18px 0 14px;
}
.timeline > div {
  min-width: 0;
  text-align: center;
}
.timeline div div {
  position: relative;
  display: flex;
  justify-content: center;
  margin-bottom: 9px;
}
.timeline div div:before {
  position: absolute;
  height: 2px;
  top: 4px;
  left: 0;
  width: 100%;
  content: '';
  background: var(--brand-edge);
}
.timeline > div:first-child div:before {
  left: 50%;
  width: 50%;
}
.timeline > div:last-child div:before {
  width: 50%;
}
.timeline .dot {
  position: relative;
  height: 10px;
  width: 10px;
  border-radius: 50%;
  display: block;
  border: 2px solid var(--brand);
  background: var(--surface);
}
.timeline > div:nth-child(2) .dot {
  background: var(--brand);
  box-shadow: 0 0 0 5px var(--brand-bg);
}
.timeline b {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: center;
  font-size: 14px;
}
.scope-year:after {
  content: '/';
}
p,
ul {
  font-size: 13px;
  line-height: 1.8;
  margin: 6px 0 1px;
  color: var(--text);
}
ul {
  padding-left: 20px;
}
li {
  margin: 4px 0;
}
li::marker {
  color: var(--accent);
}
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 15px 12px;
  padding: 12px 0 3px;
}
.stats-grid b {
  font-size: 15px;
}
.note {
  display: block;
  margin-top: 11px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--sub);
}
.score-head {
  margin: 17px 0 8px;
  font-size: 12px;
  color: var(--sub);
}
.score-head b {
  font-size: 16px;
  margin-left: 5px;
  color: var(--brand);
}
.score-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px 30px;
}
.score-row {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 12px;
}
.score-row span {
  min-width: 86px;
}
.score-row small {
  font-size: 10.5px;
  color: var(--muted);
}
.score-row b {
  min-width: 36px;
  text-align: right;
}
.score-row i {
  height: 5px;
  display: block;
  flex: 1;
  background: var(--soft);
  border-radius: 3px;
}
.score-row i > i {
  background: var(--accent);
}
.deductions {
  display: flex;
  gap: 7px;
  align-items: center;
  flex-wrap: wrap;
  font-size: 12px;
  margin-top: 13px;
}
.hint {
  margin-top: 8px;
}
.hint + .hint {
  margin-top: -5px;
}
.flag-story {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 12px;
  font-size: 13px;
  background: var(--gold-bg);
  color: var(--gold);
  margin-top: 10px;
  border-radius: 8px;
}
.flag-story .lucide {
  margin-left: auto;
  width: 15px;
  height: 15px;
}
.flag-story:hover span {
  text-decoration: underline;
}
.flag-story.policy {
  color: var(--brand);
  background: var(--brand-faint);
}
@media (max-width: 640px) {
  .stats-grid,
  .levels {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .score-grid {
    grid-template-columns: 1fr;
  }
  .levels strong {
    font-size: 15px;
  }
  .timeline small {
    font-size: 11px;
  }
  .timeline b {
    font-size: 12px;
  }
  .timeline .scope-year {
    display: block;
    flex-basis: 100%;
  }
  .scope-year:after {
    content: '';
  }
}
.scope-year {
  font-weight: 500;
  color: var(--sub);
}
</style>
