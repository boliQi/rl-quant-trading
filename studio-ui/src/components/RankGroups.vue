<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ArrowDownToLine, ChartNoAxesCombined, Clock3, Layers, RotateCcw } from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { dt, num, pct, tone } from '../format'
import { active, horizon, market, message, version } from '../state'
import { titles } from '../sorting'
import {
  columns,
  issues,
  labels,
  paths,
  spans,
  tableRows,
  times,
  type Observation,
  type RankKey,
  type RankReport,
  type Decimal,
} from '../rankGroups'

const props = defineProps<{ initialDay?: string }>()
const day = ref(props.initialDay ?? ''),
  cycle = ref(0)
const report = shallowRef<RankReport | null>()
const error = ref('')
const pending = ref(false)
const span = ref<Observation>('session')
const adjusted = ref(false)
const selected = ref(0)
const movement = computed(() => report.value?.values[span.value])
const state = computed(() =>
  report.value?.values.holding ? '已到期' : report.value?.values.session ? '已核对首日' : '等待首日收盘',
)
const problems = computed(() =>
  Object.entries(report.value?.issues ?? {})
    .map(([key, n]) => (issues[key] ?? key) + ' ' + n + ' 只')
    .join('、'),
)
const averaging = computed(() => (adjusted.value ? '相对行业' : '等权均值'))
const explanation: Record<Observation, string> = {
  gap: '从信号日收盘到下一交易日开盘。这部分变动在开盘前已发生。',
  session: '从首日开盘到当天收盘。只观察首日，无法判断完整持有期的表现。',
  holding: '从首日开盘到到期收盘，按复权价格计算并要求持有期交易日齐全。',
}
const decile = (path: RankKey, i: number) => movement.value?.[path].groups[i]
function mean(path: RankKey, i: number) {
  const bin = decile(path, i)
  return (adjusted.value ? bin?.residual : bin?.mean) ?? null
}
function diff(path: RankKey) {
  const result = movement.value?.[path]
  return (adjusted.value ? result?.relative : result?.spread) ?? null
}
function corr(path: RankKey) {
  const result = movement.value?.[path]
  return (adjusted.value ? result?.neutralCorrelation : result?.correlation) ?? null
}
const extent = computed(() =>
  Math.max(
    0.00001,
    ...paths.flatMap((key) => Array.from({ length: 10 }, (_, i) => Math.abs(mean(key, i) ?? 0))),
  ),
)
function size(x: Decimal) {
  return {
    width: (Math.abs(x || 0) / extent.value) * 49 + '%',
    left: (x ?? 0) < 0 ? 'auto' : '50%',
    right: (x ?? 0) < 0 ? '50%' : 'auto',
  }
}
function badge(n: Decimal) {
  return n === null ? '—' : num(100 * n, 2, true) + ' 个百分点'
}
function exportGroups() {
  const r = report.value
  if (r)
    csv('全池分组-' + active.value.name + '-' + r.day + '-' + r.horizon + '日.csv', columns, tableRows(r))
}
function retry() {
  day.value = ''
  cycle.value++
}
watch([market, horizon], () => {
  day.value = ''
  adjusted.value = false
})
watch(
  [market, horizon, version, day, cycle],
  async ([m, h, id, d], _, invalidate) => {
    const ctl = new AbortController()
    invalidate(() => ctl.abort())
    report.value = undefined
    error.value = ''
    pending.value = !!id
    selected.value = 0
    if (!id) return
    try {
      const data = await api.rankGroups(m, h, d, ctl.signal)
      if (ctl.signal.aborted) return
      if (data.id !== version.value) throw Error('数据已更新，请重新读取')
      const r = data.report
      report.value = r
      span.value = r?.values.holding ? 'holding' : 'session'
    } catch (e) {
      if (!ctl.signal.aborted) error.value = message(e)
    } finally {
      if (!ctl.signal.aborted) pending.value = false
    }
  },
  { immediate: true },
)
</script>
<template>
  <article v-if="pending" class="card empty" role="status">正在核对全池名次与本地日线</article>
  <article v-else-if="error" class="card empty">
    <h3>{{ error }}</h3>
    <button class="btn sm" @click="retry">
      <RotateCcw />
      {{ day ? '查看可用日期' : '重新读取' }}
    </button>
  </article>
  <article v-else-if="!report" class="card empty">
    <Layers />
    <h3>还没有盘前保存的全池排名</h3>
    <p>收盘数据确认后、下次开盘前更新研究，可以保存当前评分池。没有留存的日期不会用后来的资料回填。</p>
  </article>
  <article v-else class="card rank-groups">
    <header class="between wrap">
      <div class="rows wrap">
        <h2 class="title-icon">
          <ChartNoAxesCombined />
          排名靠前的股票表现如何
        </h2>
        <span class="phase">{{ state }}</span>
      </div>
      <div class="rows wrap">
        <select
          aria-label="全池信号日"
          :value="report.day"
          @change="day = ($event.target as HTMLSelectElement).value"
        >
          <option v-for="d in report.days" :key="d" :value="d">
            {{ d }} · {{ d === report.days[0] ? '最新记录' : '信号日' }}
          </option>
        </select>
        <button v-if="movement" class="btn sm" @click="exportGroups">
          <ArrowDownToLine />
          导出各组
        </button>
      </div>
    </header>
    <p>
      {{ active.name }} · {{ horizon }} 日 ·
      {{ num(report.size, 0) }} 只已评分股票。其中包括风控拦截项，按当时的综合排名和{{
        titles[report.method] ?? '量价'
      }}排名各分十组。
    </p>
    <div class="timeline">
      <div>
        <small>记录时间 · 北京</small>
        <b>{{ dt(report.created, true) }}</b>
      </div>
      <div>
        <small>首个交易日</small>
        <b>{{ report.entry }}</b>
      </div>
      <div>
        <small>到期日</small>
        <b>{{ report.expires }}</b>
      </div>
      <div>
        <small>本地行情截至</small>
        <b>{{ report.through }}</b>
      </div>
    </div>
    <div v-if="!movement" class="expect">
      <Clock3 />
      <div>
        <strong>首日收盘核定后显示分组结果</strong>
        <p>当前只保留了原始名次。盘中价格不参与计算，缺少行情的股票也会保留原来的位置。</p>
      </div>
    </div>
    <template v-else>
      <div class="between wrap controls">
        <div class="rows wrap" role="group" aria-label="观察时段">
          <button
            v-for="key in spans"
            :key="key"
            class="btn sm"
            :disabled="!report.values[key]"
            :aria-pressed="span === key"
            @click="span = key"
          >
            {{ times[key] }}
          </button>
        </div>
        <button class="btn sm" :aria-pressed="adjusted" @click="adjusted = !adjusted">扣除行业平均</button>
      </div>
      <p>
        {{ explanation[span] }}有效 {{ num(movement.count, 0) }} /
        {{ num(report.size, 0) }} 只，未调整全池均值 {{ pct(movement.mean) }}。
      </p>
      <p v-if="adjusted" class="adjust-note">
        每只股票减去同行业有效股票的等权均值。行业未知或有效样本不足 5 只时，保留原组位置，剔除该条调整值。
      </p>
      <div class="pair">
        <section v-for="path in paths" :key="path">
          <div>
            <small>{{ labels[path] }} · 第 1 组减第 10 组</small>
            <b :class="tone(diff(path))">{{ badge(diff(path)) }}</b>
          </div>
          <div>
            <small>排名 IC</small>
            <b>{{ num(corr(path), 3, true) }}</b>
          </div>
        </section>
      </div>
      <div class="columns">
        <div class="bars" role="group" aria-label="十组涨跌对照">
          <div class="line head">
            <span>名次</span>
            <span v-for="key in paths" :key="key">{{ labels[key] }} · {{ averaging }}</span>
          </div>
          <button
            v-for="(row, i) in movement.combined.groups"
            :key="row.group"
            class="line"
            :aria-pressed="i === selected"
            @click="selected = i"
          >
            <span>第 {{ row.group }} 组</span>
            <span v-for="path in paths" :key="path" class="reading" :class="tone(mean(path, i))">
              <i aria-hidden="true"><em :style="size(mean(path, i))" /></i>
              <b>{{ pct(mean(path, i)) }}</b>
            </span>
          </button>
        </div>
        <aside aria-live="polite">
          <div class="between wrap">
            <h3>第 {{ selected + 1 }} 组</h3>
            <small>{{ selected === 0 ? '排名最前' : selected === 9 ? '排名最后' : '按原名次分组' }}</small>
          </div>
          <div class="stats">
            <div class="head">
              <span></span>
              <b v-for="key in paths" :key="key">{{ labels[key] }}</b>
            </div>
            <div>
              <small>有效 / 原组</small>
              <b v-for="key in paths" :key="key">
                {{ decile(key, selected)?.observed }} / {{ decile(key, selected)?.size }}
              </b>
            </div>
            <div>
              <small>等权均值</small>
              <b v-for="key in paths" :key="key">{{ pct(decile(key, selected)?.mean) }}</b>
            </div>
            <div>
              <small>中位数</small>
              <b v-for="key in paths" :key="key">{{ pct(decile(key, selected)?.median) }}</b>
            </div>
            <div>
              <small>上涨占比</small>
              <b v-for="key in paths" :key="key">
                {{ pct(decile(key, selected)?.positive, 1, false, false) }}
              </b>
            </div>
            <div>
              <small>同行可比</small>
              <b v-for="key in paths" :key="key">{{ decile(key, selected)?.adjusted }} 只</b>
            </div>
            <div>
              <small>扣除行业后</small>
              <b v-for="key in paths" :key="key">{{ pct(decile(key, selected)?.residual) }}</b>
            </div>
          </div>
          <p>两列的股票可能不同。选中其他组可查看该组明细。</p>
        </aside>
      </div>
      <p v-if="diff('combined') == null || diff('price') == null" class="warn">
        首组或末组的可比比例不足 90%，对应的首尾差暂不显示。
      </p>
      <p class="quality">
        另有首日收盘报价可核对 {{ num(report.entryQuotes, 0) }} 只
        <template v-if="report.exitQuotes !== null">，到期报价 {{ num(report.exitQuotes, 0) }} 只</template>
        。
        <template v-if="problems">分段待核包括{{ problems }}。</template>
      </p>
      <details>
        <summary>如何理解分组与排名 IC</summary>
        <p>
          第 1 组约为排名前 10%，第 10 组约为最后
          10%。两种排名在同一批股票中分别重排后固定，缺失值不补位。首尾差为第 1 组的均值减第 10 组的均值。
        </p>
        <p>
          排名 IC 是名次与后续涨跌之间的秩相关。正值表示排名靠前的股票总体表现更强。有效覆盖不足 90%
          或变动没有差异时留空。行业调整按信号日行业进行。
        </p>
        <p>
          采用本机日线，开盘参考价不一致、价格口径变化或缺失时暂停相关计算。未计成交限制、税费与滑点。这是单期选股观察，不代表组合收益。相邻信号的持有期可能重叠。
        </p>
      </details>
    </template>
  </article>
</template>
<style scoped>
.rank-groups {
  padding: 20px 24px;
  min-width: 0;
  container-type: inline-size;
  font-variant-numeric: tabular-nums;
}
h2 {
  margin: 0;
}
small,
.head,
p,
summary {
  font-size: 12px;
  color: var(--sub);
}
p {
  line-height: 1.72;
  margin: 10px 0;
}
select {
  max-width: 100%;
}
header,
.controls {
  gap: 12px;
}
.phase,
.expect,
.adjust-note {
  color: var(--brand);
  background: var(--brand-faint);
  border-radius: 7px;
}
.phase {
  font-size: 12px;
  padding: 4px 9px;
}
.timeline {
  display: grid;
  grid-template-columns: 1.18fr repeat(3, 1fr);
  border-block: 1px solid var(--line);
  padding: 16px 0;
  gap: 14px;
}
.timeline div,
.pair section > div {
  display: grid;
  gap: 5px;
}
.timeline b {
  font-weight: 600;
  font-size: 14px;
}
.expect {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 18px;
  margin-top: 18px;
}
.expect svg {
  flex: none;
  width: 19px;
}
.expect p {
  margin: 5px 0 0;
}
.adjust-note {
  padding: 8px 12px;
}
.controls {
  margin-top: 18px;
}
.controls [aria-pressed='true'] {
  color: var(--brand);
  background: var(--brand-faint);
  border-color: var(--brand);
}
.pair,
.columns {
  display: grid;
  gap: 16px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.pair section {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 13px 16px;
  border: 1px solid var(--line);
  border-radius: 9px;
}
.pair b {
  font-size: 19px;
  font-weight: 630;
}
.pair section > div:last-child {
  text-align: right;
}
.columns {
  grid-template-columns: minmax(0, 1.7fr) minmax(300px, 1fr);
  margin-block: 18px;
}
.line {
  display: grid;
  align-items: center;
  grid-template-columns: 60px repeat(2, minmax(0, 1fr));
  width: 100%;
  text-align: left;
  gap: 11px;
  min-height: 34px;
  padding: 4px 8px;
  border: 0;
  border-radius: 4px;
  color: var(--text);
  background: transparent;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.line.head {
  font-size: 12px;
  color: var(--sub);
  border-bottom: 1px solid var(--line);
}
.line:hover {
  background: var(--hover);
}
.line[aria-pressed='true'] {
  background: var(--brand-faint);
  color: var(--brand);
  box-shadow: inset 3px 0 var(--brand);
}
.reading {
  display: flex;
  align-items: center;
  gap: 6px;
}
.reading b {
  flex: none;
  font-weight: 560;
  width: 69px;
  text-align: right;
}
.reading i {
  display: block;
  flex: auto;
  height: 14px;
  position: relative;
  background: var(--flat);
}
.reading i:before {
  content: '';
  position: absolute;
  left: 50%;
  height: 100%;
  width: 1px;
  background: var(--muted);
}
.reading em {
  position: absolute;
  height: 8px;
  top: 3px;
  background: currentColor;
  border-radius: 2px;
}
aside {
  align-self: start;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--flat);
}
aside h3 {
  font-size: 15px;
  margin: 0;
}
.stats {
  margin-top: 12px;
  font-size: 13px;
}
.stats > div {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
  align-items: center;
  padding: 9px 0;
  border-bottom: 1px solid var(--line);
}
.stats b {
  text-align: right;
  font-weight: 570;
}
aside p {
  margin: 12px 0 0;
}
.quality {
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
.warn {
  color: var(--gold);
}
summary {
  cursor: pointer;
  color: var(--brand);
}
@container (max-width:820px) {
  .columns {
    grid-template-columns: 1fr;
  }
  .timeline {
    grid-template-columns: repeat(2, 1fr);
  }
}
@container (max-width:600px) {
  .pair {
    grid-template-columns: 1fr;
    gap: 8px;
  }
  .pair b {
    font-size: 16px;
  }
  .line {
    gap: 6px;
    grid-template-columns: 53px repeat(2, minmax(0, 1fr));
    padding: 7px;
  }
  .line.head span:not(:first-child) {
    text-align: right;
  }
  .reading b {
    font-size: 12px;
    width: 62px;
  }
}
@container (max-width:398px) {
  .reading {
    flex-direction: column-reverse;
    gap: 2px;
    align-items: stretch;
  }
  .reading b {
    width: auto;
  }
  .reading i {
    flex: none;
    height: 8px;
  }
  .reading em {
    top: 1px;
    height: 6px;
  }
  .timeline b,
  .stats {
    font-size: 12px;
  }
  aside {
    padding: 10px;
  }
}
@media (max-width: 720px) {
  .rank-groups {
    padding: 15px 13px;
  }
}
</style>
