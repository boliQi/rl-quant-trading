<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDownToLine, ArrowRight, CalendarRange } from '@lucide/vue'
import { horizon, market } from '../state'
import { pct, tone, num } from '../format'
import { scopeNames, caseNames, difference, type Results, type Scope } from '../sorting'
import { csv } from '../data'

const props = defineProps<{ report: Results }>()
const emit = defineEmits<{ observe: [days: string] }>()
const scope = ref<Scope>('recent')
const count = ref<'five' | 'ten'>('five')
const tape = computed(() => props.report.scopes[scope.value])
const sample = computed(() => tape.value?.holding?.[horizon.value]?.[count.value])
const methods = computed(() => Object.entries(sample.value?.methods ?? {}))
const originals = computed(() => sample.value?.methods[horizon.value])
const longest = computed(() => (horizon.value === '5' ? '20' : '126'))
const pick = ref(longest.value)
watch(horizon, () => {
  pick.value = longest.value
})
watch(
  () => props.report,
  (r) => {
    if (!r.scopes[scope.value]) scope.value = r.scopes.wide ? 'wide' : 'full'
  },
  { immediate: true },
)
const selected = computed(() => sample.value?.methods[pick.value])
const effects = computed(() => (pick.value !== horizon.value ? selected.value?.effects : undefined))
const ahead = computed(() => !!sample.value && (selected.value?.indexWins ?? 0) > sample.value.count / 2)
const worse = computed(
  () => selected.value && originals.value && selected.value.worst < originals.value.worst - 1e-8,
)
const scale = computed(() =>
  Math.max(0.0001, ...methods.value.map(([, v]) => Math.abs(v.stress)), Math.abs(sample.value?.hold ?? 0)),
)
function pos(r: number) {
  const ratio = (50 * r) / scale.value
  return { width: Math.abs(ratio) + '%', left: Math.min(50, 50 + ratio) + '%' }
}
function download() {
  const s = sample.value
  if (!s) return
  csv(
    '换股间隔-' + market.value + '-' + horizon.value + '日-' + scope.value + '-' + count.value,
    [
      '市场',
      '研究范围',
      '股票数量',
      '信号周期',
      '换股间隔',
      '首个开盘',
      '最后收盘',
      '错开起点',
      '最少有效轮次',
      '最多有效轮次',
      '常规年化',
      '加压年化',
      '加压同组差',
      '领先原间隔组数',
      '领先指数组数',
      '持有指数年化',
      '最深回撤',
      '期末滞留归零年化',
      '滞留归零胜指数组数',
      '往返基点',
      '追加基点',
      '加压同组差均值',
      '费用影响均值',
      '同期指数交易间隙差均值',
      '持股及其他差均值',
      '零费用领先原间隔组数',
    ],
    methods.value.map(([key, v]) => [
      market.value,
      scopeNames[scope.value],
      caseNames[count.value],
      horizon.value,
      key,
      s.first,
      s.end,
      s.count,
      v.least,
      v.most,
      v.annual,
      v.stress,
      v.difference,
      key === horizon.value ? '' : v.wins,
      v.indexWins,
      s.hold,
      v.worst,
      v.hard,
      v.hardWins,
      props.report.cost,
      props.report.extra,
      v.effects?.total ?? '',
      v.effects?.fees ?? '',
      v.effects?.marketGaps ?? '',
      v.effects?.other ?? '',
      key === horizon.value ? '' : (v.effects?.grossWins ?? ''),
    ]),
  )
}
</script>
<template>
  <div class="holding">
    <div class="between wrap choices">
      <div class="tabs" role="group" aria-label="换股试验范围">
        <button
          v-for="(label, k) in scopeNames"
          :key="k"
          :disabled="!report.scopes[k]"
          :aria-pressed="scope === k"
          :class="{ on: scope === k }"
          @click="scope = k"
        >
          {{ label }}
        </button>
      </div>
      <div class="rows wrap">
        <select aria-label="换股试验股票数量" v-model="count" class="field">
          <option value="five">前 5 名</option>
          <option value="ten">前 10 名</option>
        </select>
        <button class="btn sm" v-if="sample" @click="download">
          <ArrowDownToLine />
          导出对照
        </button>
      </div>
    </div>
    <div v-if="!sample || !selected" class="hint caution">
      {{ tape?.holdingNote || '这份早期对照还不含换股间隔，点击上方在本机重算即可补充。' }}
    </div>
    <template v-else>
      <div class="labels">
        <span>{{ sample.first }} 至 {{ sample.end }}</span>
        <span>{{ sample.count }} 个重叠起点</span>
        <span>原信号 {{ horizon }} 日 · 固定模型融合</span>
        <span>往返 {{ report.cost }} → {{ report.cost + report.extra }} 基点</span>
      </div>
      <div class="holding-grid">
        <div class="bar-area">
          <h3>
            加压年化
            <small>点选间隔看差异</small>
          </h3>
          <button v-for="[key, v] in methods" :key="key" :aria-pressed="key === pick" @click="pick = key">
            <span>每 {{ key }} 日</span>
            <i><i :style="pos(v.stress)"></i></i>
            <b :class="tone(v.stress)">{{ pct(v.stress) }}</b>
          </button>
          <div class="hold-base">
            <span>持有指数</span>
            <i><i :style="pos(sample.hold)"></i></i>
            <b>{{ pct(sample.hold) }}</b>
          </div>
        </div>
        <div class="explain">
          <h3 class="title-icon">
            <CalendarRange />
            每 {{ pick }} 日换股
          </h3>
          <p v-if="pick !== horizon">
            相同起止日期下，{{ selected.wins }} / {{ sample.count }} 组领先原
            {{ horizon }} 日间隔，加压年化差的中位数为
            <b>{{ difference(selected.difference) }}</b>
            。
          </p>
          <p v-else>
            原信号按
            {{ horizon }} 个交易日换股。所有间隔在每个起点使用相同开盘与期末收盘，末尾不足整段的日期一起去掉。
          </p>
          <p>
            {{ selected.indexWins }} / {{ sample.count }} 组领先{{ report.index }}。{{
              ahead ? '多数起点领先，仍需跨段复核。' : '过半起点领先指数的条件未通过。'
            }}
            <span v-if="worse" class="warn">最深回撤较原间隔加大。</span>
          </p>
          <p v-if="selected.least < 8" class="warn">
            部分起点只有 {{ selected.least }} 个有效轮次，样本较短。
          </p>
          <button class="link" @click="emit('observe', pick === horizon ? '' : pick)">
            查看发布后 {{ pick }} 日观察
            <ArrowRight />
          </button>
        </div>
      </div>
      <details class="effects" v-if="effects">
        <summary>不收交易费时，{{ effects.grossWins }} / {{ sample.count }} 组领先原间隔</summary>
        <p>
          {{ pick }} 日相对 {{ horizon }} 日的加压年化差，按起点取平均为
          <b>{{ difference(effects.total) }}</b>
          。以下三项按同一起点拆分，取均值以便相加。
        </p>
        <dl>
          <div>
            <dt>费用影响</dt>
            <dd :class="tone(effects.fees)">{{ difference(effects.fees) }}</dd>
          </div>
          <div>
            <dt>指数隔夜差</dt>
            <dd :class="tone(effects.marketGaps)">{{ difference(effects.marketGaps) }}</dd>
          </div>
          <div>
            <dt>持股及其他</dt>
            <dd :class="tone(effects.other)">{{ difference(effects.other) }}</dd>
          </div>
        </dl>
        <p>
          费用影响来自加压和零费用两次重算的差异。指数只在各组持仓时段计价，衡量换股时错过的隔夜涨跌。剩余差异还包含个股隔夜波动、换股时点和无法成交的影响。各项均值与表中起点中位数口径不同。
        </p>
      </details>
      <div class="table-wrap" tabindex="0">
        <table aria-label="换股间隔比较">
          <thead>
            <tr>
              <th>换股间隔</th>
              <th>有效轮次</th>
              <th>常规年化</th>
              <th>加压年化</th>
              <th>同组差</th>
              <th>领先原间隔</th>
              <th>领先指数</th>
              <th>最深回撤</th>
              <th>滞留归零</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="[key, v] in methods" :key="key" :class="{ picked: pick === key }" @click="pick = key">
              <th>
                <button :aria-pressed="pick === key">{{ key }} 日 {{ key === horizon ? '· 原' : '' }}</button>
              </th>
              <td>{{ num(v.least, 0) }}{{ v.least === v.most ? '' : '–' + num(v.most, 0) }}</td>
              <td :class="tone(v.annual)">{{ pct(v.annual) }}</td>
              <td :class="tone(v.stress)">
                <b>{{ pct(v.stress) }}</b>
              </td>
              <td>{{ key === horizon ? '—' : num(v.difference * 100, 2, true) + ' 个百分点' }}</td>
              <td>{{ key === horizon ? '—' : v.wins + ' / ' + sample.count }}</td>
              <td>{{ v.indexWins }} / {{ sample.count }}</td>
              <td>{{ pct(v.worst) }}</td>
              <td>{{ pct(v.hard) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="warn" v-if="scope === 'wide'">当前股票池受存续偏差影响，只能用于补充检查。</p>
      <p class="warn" v-else-if="market === 'hk'">恒生指数早年历史成分覆盖有限。</p>
      <p>
        首次开盘后按固定间隔收盘退出，再取当时排名。没有使用开盘区间或按新间隔重训。少换股会改变隔夜风险，差异无法全部归因于费用。各组年化取中位数，回撤取常规费用下最差起点。起点重叠，组数不能视为独立胜率。
      </p>
      <p>发布后观察单独核对已锁定的五个名额，记录其原名单延长后的表现，不会延长实际计划。</p>
    </template>
  </div>
</template>
<style scoped>
.holding {
  margin-top: 14px;
  min-width: 0;
}
.choices {
  gap: 9px;
  margin-bottom: 15px;
}
.labels {
  display: flex;
  gap: 6px 20px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--sub);
}
.holding-grid {
  display: grid;
  grid-template-columns: 1.1fr 1fr;
  gap: 18px;
  margin-block: 18px;
}
.bar-area,
.explain {
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 18px;
  min-width: 0;
}
.explain {
  background: var(--flat);
}
.bar-area h3 {
  margin-bottom: 10px;
}
.bar-area small {
  font-weight: 400;
  font-size: 12px;
  color: var(--sub);
  padding-left: 6px;
}
.bar-area button,
.hold-base {
  display: grid;
  grid-template-columns: 72px 1fr 80px;
  align-items: center;
  gap: 6px;
  padding: 10px 7px;
  width: 100%;
  font-size: 13px;
  text-align: left;
  border-radius: 7px;
}
.bar-area button[aria-pressed='true'] {
  background: var(--brand-faint);
  color: var(--brand);
  font-weight: 600;
}
.bar-area button:hover {
  background: var(--hover);
}
.bar-area i {
  height: 13px;
  position: relative;
  display: block;
}
.bar-area i:before {
  content: '';
  position: absolute;
  left: 50%;
  height: 21px;
  top: -4px;
  border-left: 1px solid var(--edge);
}
.bar-area i i {
  position: absolute;
  border-radius: 2px;
  background: var(--brand);
}
.bar-area i i:before {
  display: none;
}
.hold-base i i {
  background: var(--muted);
}
.bar-area b {
  text-align: right;
}
.holding p {
  font-size: 13px;
  line-height: 1.75;
  margin: 9px 0;
  color: var(--sub);
}
.holding p.warn,
.holding .warn {
  color: var(--gold);
}
.explain b {
  color: var(--text);
}
.effects {
  font-size: 13px;
  margin: 0 0 14px;
  border-block: 1px solid var(--line);
  padding: 12px 4px;
}
.effects summary {
  color: var(--brand);
  cursor: pointer;
  line-height: 1.6;
  font-weight: 600;
}
.effects dl {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 155px), 1fr));
  margin: 12px 0;
  gap: 10px;
}
.effects dl div {
  padding: 10px 12px;
  background: var(--flat);
  border-radius: 6px;
}
.effects dt {
  color: var(--sub);
  font-size: 12px;
}
.effects dd {
  margin: 4px 0 0;
  font-weight: 600;
}
.table-wrap {
  overflow: auto;
}
table {
  width: 100%;
  white-space: nowrap;
  font-size: 13px;
  border-collapse: separate;
  border-spacing: 0;
}
td,
th {
  padding: 11px 12px;
  text-align: right;
  border-bottom: 1px solid var(--line);
}
thead th {
  color: var(--sub);
  font-weight: 500;
  background: var(--flat);
}
th:first-child {
  text-align: left;
  position: sticky;
  left: 0;
}
tbody th {
  background: var(--surface);
}
tbody tr {
  cursor: pointer;
}
.picked td,
.picked th {
  background: var(--brand-bg);
}
.picked th {
  color: var(--brand);
}
@media (max-width: 1150px) {
  .holding-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 600px) {
  .bar-area,
  .explain {
    padding: 12px;
  }
  .bar-area button,
  .hold-base {
    grid-template-columns: 60px 1fr 64px;
    font-size: 12px;
    padding: 11px 4px;
  }
  .tabs {
    display: grid;
    width: 100%;
    grid-template-columns: repeat(3, 1fr);
  }
  .tabs button {
    font-size: 12px;
    padding: 6px 3px;
    white-space: nowrap;
  }
  td,
  th {
    padding: 10px 8px;
  }
  .holding p {
    font-size: 12px;
  }
}
</style>
