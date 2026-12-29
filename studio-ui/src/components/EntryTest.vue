<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Download, Info } from '@lucide/vue'
import { horizon, market } from '../state'
import { csv } from '../data'
import { pct, num, tone } from '../format'
import { scopeNames, type Scope, type Results } from '../sorting'
import { entryLabels, entryNotes, type Arm, type TestArm } from '../opening'

const props = defineProps<{ report: Results }>()
const scope = ref<Scope>('full')
const ranking = ref(false)
const selected = ref<TestArm>('later')
const keys = computed<TestArm[]>(() =>
  ranking.value
    ? ['leader', 'direct', 'second', 'third', 'fourth']
    : ['direct', 'window', 'ceiling', 'later', 'confirm'],
)
const cases = Object.keys(scopeNames) as Scope[]
const read = (k: Scope) => props.report.scopes[k]?.entryReview?.[horizon.value]
const study = computed(() => read(scope.value))
watch(
  [() => props.report, horizon],
  () => {
    if (!read(scope.value)) scope.value = cases.find((k) => read(k)) ?? 'full'
  },
  { immediate: true },
)
function mode(rank: boolean) {
  if (rank !== ranking.value) selected.value = rank ? 'leader' : 'later'
  ranking.value = rank
}
const metric = computed(() => study.value?.arms[selected.value])
const caption = computed(() => (study.value?.annualized ? '年化' : '累计'))
const label = (key: Arm) => (key === 'direct' && ranking.value ? '第 1–5 名' : entryLabels[key])
const points = (n: number) => num(100 * n, 2, true)
const scale = computed(() => {
  const r = study.value
  if (!r) return { min: 0, span: 1 }
  const values = keys.value.map((k) => r.arms[k].stress).concat(r.hold)
  const min = Math.min(0, ...values)
  return { min, span: Math.max(0.000001, Math.max(0, ...values) - min) }
})
function style(n: number) {
  const { min, span } = scale.value
  return {
    '--left': (100 * (Math.min(0, n) - min)) / span + '%',
    '--width': (100 * Math.abs(n)) / span + '%',
    '--zero': (-100 * min) / span + '%',
  }
}
function exportStudy() {
  const r = study.value
  if (!r) return
  csv(
    '入场与排名-' + market.value + '-' + horizon.value + '日-' + scopeNames[scope.value],
    [
      '市场',
      '量价信号日数',
      '范围',
      '最早信号',
      '最晚退出',
      '比较组',
      '期间',
      '起点数',
      '常规往返基点',
      '加压另加基点',
      '常规收益',
      '加压收益',
      '滞留按零加压收益',
      '最深常规回撤',
      '相对前五首日开盘的配对差',
      '领先首日组数',
      '持有价格指数',
      '领先指数组数',
      '入场数',
      '预定名额数',
      '最大期末未售数',
    ],
    (Object.keys(r.arms) as Arm[]).map((k) => {
      const x = r.arms[k]
      return [
        market.value,
        horizon.value,
        scopeNames[scope.value],
        r.start,
        r.end,
        k === 'direct' ? '前五首日开盘' : entryLabels[k],
        caption.value,
        r.n,
        props.report.cost,
        props.report.extra,
        x.regular,
        x.stress,
        x.hard,
        x.worst,
        x.edge,
        x.better,
        r.hold,
        x.beats,
        x.count,
        x.offered,
        x.locked,
      ]
    }),
  )
}
</script>

<template>
  <section class="entry-study" aria-label="入场与名次检验">
    <p class="hint caution" v-if="!study || !metric">上次对照尚无入场和名次记录。可在本机重算排序对照。</p>
    <template v-else>
      <div class="between wrap actions">
        <div class="tabs" role="group" aria-label="入场对照范围">
          <button
            v-for="k in cases"
            :key="k"
            :class="{ on: scope === k }"
            :disabled="!read(k)"
            :aria-pressed="scope === k"
            @click="scope = k"
          >
            {{ scopeNames[k] }}
          </button>
        </div>
        <button class="btn sm" @click="exportStudy">
          <Download />
          导出本组对照
        </button>
      </div>
      <div class="meta-line">
        <span>{{ study.start }} 至 {{ study.end }}</span>
        <span>{{ study.n }} 个错开起点 · 每组至少 {{ study.cycles }} 期</span>
        <span>往返 {{ report.cost }} 基点 · 加压至 {{ report.cost + report.extra }} 基点</span>
      </div>
      <p v-if="scope === 'wide'" class="warn">
        当前股票池从 2025 年回看，未保留所有当时上市的股票，结果可能偏乐观。
      </p>
      <p v-else-if="market === 'hk'" class="warn">早年恒指成分覆盖有限，2023 年 8 月以前缺少完整分母。</p>
      <div class="method-box">
        <section class="bars">
          <div class="between wrap">
            <div class="options" role="group" aria-label="选择入场或名次">
              <button :aria-pressed="!ranking" @click="mode(false)">入场时间</button>
              <button :aria-pressed="ranking" @click="mode(true)">名次分组</button>
            </div>
            <small>加压{{ caption }}中位数</small>
          </div>
          <div class="list" role="group" aria-label="选择方法查看风险明细">
            <button
              v-for="k in keys"
              :key="k"
              class="band-row"
              :aria-pressed="selected === k"
              @click="selected = k"
            >
              <span>{{ label(k) }}</span>
              <div class="axis" :style="style(study.arms[k].stress)" aria-hidden="true">
                <i :class="{ negative: study.arms[k].stress < 0 }" />
              </div>
              <b :class="tone(study.arms[k].stress)">{{ pct(study.arms[k].stress) }}</b>
            </button>
            <div class="band-row index">
              <span>持有价格指数</span>
              <div class="axis" :style="style(study.hold)" aria-hidden="true"><i /></div>
              <b>{{ pct(study.hold) }}</b>
            </div>
          </div>
        </section>
        <section class="facts" aria-live="polite">
          <div class="between wrap">
            <h3>{{ label(selected) }}</h3>
            <small>{{ horizon }} 日信号</small>
          </div>
          <p>{{ entryNotes[selected] }}</p>
          <div class="numbers">
            <div>
              <small>较前五首日入场 · 百分点</small>
              <strong :class="tone(metric.edge)">{{ points(metric.edge) }}</strong>
            </div>
            <div>
              <small>最深常规回撤</small>
              <strong class="down">{{ pct(metric.worst) }}</strong>
            </div>
          </div>
          <div class="stats">
            <div>
              <span>常规{{ caption }}</span>
              <b>{{ pct(metric.regular) }}</b>
            </div>
            <div>
              <span>未售按零计 · 加压{{ caption }}</span>
              <b>{{ pct(metric.hard) }}</b>
            </div>
            <div>
              <span>超过持有指数</span>
              <b>{{ metric.beats }} / {{ study.n }} 组</b>
            </div>
            <div>
              <span>模拟入场比例</span>
              <b>{{ pct(metric.fill, 1, false, false) }}</b>
            </div>
          </div>
        </section>
      </div>
      <div class="insights">
        <template v-if="ranking">
          <p>
            把前二十名每五只分为一组，加压{{ caption }}从第一组到第四组依次降低的起点有
            <b>{{ study.ordered }} / {{ study.n }} 组</b>
            。只选榜首最深回撤 {{ pct(study.arms.leader.worst) }}，分散到前五为
            {{ pct(study.arms.direct.worst) }}。
          </p>
          <p>这里固定按量价融合排序。工作台的综合分还结合财报、事件、行业和风险限制，分数不代表盈利概率。</p>
        </template>
        <template v-else>
          <p>
            同样推迟一天，按首日收盘位置筛选后，加压{{ caption }}变动
            <b>{{ points(study.confirmation) }} 个百分点</b>
            ，{{ study.confirmWins }} / {{ study.n }} 组改善。
          </p>
          <p>
            保持预选数量，按名次把入选标记循环移动一至四位。原确认组较四种轮换的中位数变动
            <b>{{ points(study.matched) }} 个百分点</b>
            ，{{ study.matchedWins }} / {{ study.n }} 组改善。实际成交数量仍可能不同。
          </p>
        </template>
      </div>
      <div class="limits">
        <Info />
        <span>
          差值逐起点相减后取中位数。各组日期大量重叠，不能按独立胜率理解。未入场的名额留作现金。指数未计分红，日线不能保证按开盘价成交。本试验不会延长已过期的计划。
        </span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.entry-study {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  padding: 20px 22px;
  color: var(--text);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.actions {
  gap: 10px;
}
.meta-line {
  display: flex;
  gap: 7px 21px;
  flex-wrap: wrap;
}
small,
.meta-line,
.limits {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.6;
}
.warn {
  color: var(--gold);
  font-size: 12px;
  line-height: 1.65;
}
.method-box {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1.37fr) minmax(295px, 1fr);
}
.bars,
.facts {
  padding: 17px 18px;
  border-radius: 12px;
  border: 1px solid var(--edge);
  display: grid;
  gap: 14px;
  min-width: 0;
}
.bars {
  grid-template-rows: auto 1fr;
}
.bars > .between,
.facts > .between {
  gap: 7px;
}
.options {
  display: flex;
  align-items: center;
  padding: 3px;
  gap: 3px;
  background: var(--soft);
  border-radius: 8px;
}
.options button {
  font-size: 12px;
  padding: 6px 11px;
  border-radius: 6px;
}
.options button[aria-pressed='true'] {
  box-shadow: 0 1px 5px #1f42551a;
  color: var(--brand);
  background: var(--surface);
  font-weight: 640;
}
.list {
  display: grid;
  gap: 3px;
  grid-template-columns: minmax(0, 1fr);
}
.band-row {
  display: grid;
  align-items: center;
  grid-template-columns: 96px minmax(36px, 1fr) 79px;
  gap: 7px;
  min-height: 40px;
  text-align: left;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid transparent;
}
.band-row span {
  font-size: 13px;
}
.band-row b {
  font-weight: 600;
  text-align: right;
}
button.band-row:hover {
  background: var(--soft);
}
button.band-row[aria-pressed='true'] {
  border-color: var(--brand-edge);
  background: var(--brand-faint);
  color: var(--brand-strong);
  font-weight: 600;
}
.axis {
  height: 16px;
  position: relative;
}
.axis::before {
  content: '';
  display: block;
  position: absolute;
  top: -3px;
  bottom: -3px;
  left: var(--zero);
  border-left: 1px solid var(--edge);
}
.axis i {
  display: block;
  margin-top: 2px;
  height: 12px;
  position: absolute;
  left: var(--left);
  width: var(--width);
  border-radius: 3px;
  background: var(--up);
  opacity: 0.77;
}
.axis i.negative {
  background: var(--down);
}
.index {
  color: var(--blue);
  background: var(--flat);
}
.index i {
  background: var(--blue);
}
.facts {
  background: var(--flat);
  gap: 12px;
}
.facts h3 {
  font-size: 16px;
}
.facts p {
  line-height: 1.7;
  color: var(--sub);
}
.numbers {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 9px;
}
.numbers strong {
  display: block;
  font-size: clamp(19px, 1.7vw, 25px);
  font-weight: 640;
  letter-spacing: -0.02em;
  margin-top: 5px;
  line-height: 1.25;
}
.stats {
  display: grid;
  gap: 8px;
  border-top: 1px solid var(--edge);
  padding-top: 12px;
}
.stats div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--sub);
}
.stats b {
  font-size: 13px;
  font-weight: 570;
  color: var(--text);
}
.insights {
  display: grid;
  gap: 4px;
  line-height: 1.75;
  padding: 13px 16px;
  border: 1px solid var(--brand-edge);
  background: var(--brand-faint);
  border-radius: 10px;
}
.insights b {
  color: var(--brand-strong);
}
.limits {
  display: flex;
  gap: 8px;
}
.limits svg {
  width: 15px;
  height: 15px;
  margin-top: 2px;
  flex: none;
}
@media (max-width: 1090px) {
  .method-box {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 650px) {
  .entry-study {
    gap: 13px;
    padding: 15px 13px;
  }
  .actions .tabs {
    display: flex;
    width: 100%;
    justify-content: space-between;
  }
  .actions .tabs button {
    flex: 1;
    padding-inline: 3px;
    font-size: 12px;
  }
  .actions .btn {
    margin-left: auto;
  }
  .bars,
  .facts {
    padding: 13px 10px;
  }
  .band-row {
    grid-template-columns: 80px minmax(20px, 1fr) 65px;
    gap: 3px;
    padding: 6px;
    font-size: 12px;
  }
  .band-row span {
    font-size: 12px;
  }
  .options button {
    padding: 6px 8px;
  }
  .insights {
    padding: 10px 12px;
  }
  .numbers small {
    display: block;
    line-height: 1.5;
  }
  .numbers div {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
}
</style>
