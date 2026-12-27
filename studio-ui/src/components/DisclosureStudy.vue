<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChartNoAxesCombined, ChevronDown, Download, ArrowRight } from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { num, pct, tone } from '../format'
import { market as m, active } from '../state'
import type { Direction, ReactionStats } from '../disclosures'
const { value: record } = resource(api.eventStudy)
const data = computed(() =>
  record.value?.id === active.value.id && record.value?.report?.paired ? record.value.report : null,
)
const h = ref<'5' | '63'>('5')
const groups: Direction[] = ['plus', 'minus', 'mixed']
const direction = ref<Direction>('plus')
const labels = computed(
  () =>
    ({
      cn: { plus: '净额为正', minus: '净额为负', mixed: '方向不一或为零' },
      hk: { plus: '持股增加', minus: '持股减少', mixed: '持股未变' },
      us: { plus: '仅申报买入', minus: '仅申报卖出', mixed: '买卖均有' },
    })[m.value],
)
const set = computed(() => data.value?.windows[h.value])
const chosen = computed(() => set.value?.[direction.value])
const paired = computed(() => data.value?.paired[h.value])
const totals = computed(() => chosen.value?.counts)
const basis = (x: number | undefined) => (x == null ? '—' : num(x * 100, 2, true) + ' 点')
const rate = (x: number | undefined) => pct(x, 1, false, false)
const axis = computed(() =>
  Math.max(0.01, ...(chosen.value?.years || []).map((s) => Math.abs(s.excess || 0))),
)
function fill(r: ReactionStats) {
  const width = Math.min(49.5, (Math.abs(r.excess || 0) * 49.5) / axis.value)
  return { width: width + '%', left: ((r.excess || 0) < 0 ? 50 - width : 50) + '%' }
}
function download() {
  const x = data.value
  if (!x) return
  csv(
    '知衡-' + x.market + '-披露后表现-' + x.asOf,
    [
      '记录分组',
      '记录年份',
      '滞后交易日',
      '观察交易日',
      '首记录日',
      '末记录日',
      '匹配股票日',
      '有效日期',
      '涨跌中位数',
      '基准',
      '相对基准(百分点)',
      '上涨日占比',
      '跑赢日占比',
      '第10百分位',
      '第90百分位',
      '同日对照天数',
      '前两组同日差(百分点)',
      '第一组领先日占比',
      '行情截至',
    ],
    groups.flatMap((key) => {
      const arm = x.windows[h.value][key]
      return [arm.summary, ...arm.years].map((row) => {
        const side = x.paired[h.value]
        const diff = row.year ? side.years[String(row.year)] : side.summary
        return [
          labels.value[key],
          row.year || '全部',
          x.delay,
          Number(h.value),
          row.first,
          row.last,
          row.count,
          row.days,
          pct(row.median),
          x.benchmark,
          row.excess == null ? null : row.excess * 100,
          rate(row.positive),
          rate(row.beat),
          pct(row.low),
          pct(row.high),
          diff?.days,
          diff?.gap == null ? null : diff.gap * 100,
          rate(diff?.win),
          x.asOf,
        ]
      })
    }),
  )
}
</script>
<template>
  <details class="reaction" v-if="data && set && chosen && totals && paired" :key="m">
    <summary>
      <ChartNoAxesCombined />
      <strong>披露后表现</strong>
      <span>5 日 / 63 日 · 全档案分组统计</span>
      <small :class="{ warn: data.asOf !== active.asOf }">行情截至 {{ data.asOf }}</small>
      <ChevronDown class="fold" />
    </summary>
    <div class="study">
      <div class="between wrap heading">
        <div class="rows wrap controls">
          <div class="segment compact" aria-label="披露后观察期">
            <button
              v-for="days in ['5', '63'] as const"
              :key="days"
              :class="{ on: h === days }"
              @click="h = days"
            >
              {{ days }} 日
            </button>
          </div>
          <span>记录日</span>
          <ArrowRight />
          <span>后第 {{ data.delay }} 个交易日收盘</span>
          <ArrowRight />
          <span>再过 {{ h }} 日收盘</span>
        </div>
        <button class="btn sm" @click="download">
          <Download />
          导出统计
        </button>
      </div>
      <div class="compare-groups" aria-label="披露方向">
        <button v-for="key in groups" :key="key" @click="direction = key" :aria-pressed="direction === key">
          <span class="between wrap">
            <strong>{{ labels[key] }}</strong>
            <small>{{ num(set[key].summary.days, 0) }} 个记录日</small>
          </span>
          <span class="stats">
            <span>
              <small>涨跌中位</small>
              <b :class="tone(set[key].summary.median)">{{ pct(set[key].summary.median) }}</b>
            </span>
            <span>
              <small>相对{{ data.benchmark }}</small>
              <b :class="tone(set[key].summary.excess)">{{ basis(set[key].summary.excess) }}</b>
            </span>
            <span>
              <small>跑赢日占比</small>
              <b>{{ rate(set[key].summary.beat) }}</b>
            </span>
          </span>
        </button>
      </div>
      <p class="paired">
        <strong>同日比较</strong>
        同时出现「{{ labels.plus }}」与「{{ labels.minus }}」的 {{ num(paired.summary.days, 0) }} 天里，
        <template v-if="paired.summary.gap != null">
          两组涨跌中位数相减，差值的中位数为
          <b :class="tone(paired.summary.gap)">{{ basis(paired.summary.gap) }}</b>
          ，前者领先的日期占 {{ rate(paired.summary.win) }}。
        </template>
        <template v-else>可用日期太少，暂不比较。</template>
        <span>差值单位为百分点。</span>
      </p>
      <div class="between wrap line">
        <strong>{{ labels[direction] }} · 按记录年拆分</strong>
        <span v-if="chosen.summary.first">
          {{ chosen.summary.first }} 至 {{ chosen.summary.last }} ·
          {{ num(chosen.summary.count, 0) }} 个股票日
        </span>
      </div>
      <div class="table-scroll measured">
        <table>
          <thead>
            <tr>
              <th>记录年</th>
              <th>股票日</th>
              <th>记录日</th>
              <th>涨跌中位</th>
              <th>相对基准</th>
              <th>上涨日占比</th>
              <th>跑赢日占比</th>
              <th>涨跌分布 P10 至 P90</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in [chosen.summary, ...chosen.years]" :key="s.year || 0">
              <td>{{ s.year || '全部' }}</td>
              <td>{{ num(s.count, 0) }}</td>
              <td>{{ num(s.days, 0) }}</td>
              <td :class="tone(s.median)">{{ pct(s.median) }}</td>
              <td>
                <div class="bar" :class="tone(s.excess)">
                  <i v-if="s.year && s.excess != null" aria-hidden="true"><em :style="fill(s)"></em></i>
                  {{ basis(s.excess) }}
                </div>
              </td>
              <td>{{ rate(s.positive) }}</td>
              <td>{{ rate(s.beat) }}</td>
              <td>{{ s.low == null ? '—' : pct(s.low) + ' 至 ' + pct(s.high) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="explain">
        <p>
          本组另有 {{ num(totals.pending, 0) }} 个股票日观察期未满，{{ num(totals.before, 0) }} 个早于基准，{{
            num(totals.missing, 0)
          }}
          个无起点行情，{{ num(totals.missingEnd, 0) }} 个无终点行情，{{ num(totals.jump, 0) }}
          个有待核对的极端跳变。以上均未纳入涨跌统计。
        </p>
        <p>
          同一股票同一天只计一次，先在同组同日取个股复权涨跌中位数，再按日期取中位数。相对基准为各日扣除{{
            data.benchmark
          }}同期价格涨跌后再取中位数。少于
          {{ data.minimum }} 个日期不显示比例或涨跌。股票与指数的分红口径可能不同。
        </p>
        <p>
          统计使用 {{ data.from }} 至 {{ data.to }} 的全部档案，独立于上方所选日期。合计
          {{ num(data.records, 0) }} 个股票日，{{ num(data.unmatched, 0) }} 个证券身份或范围未匹配，{{
            num(data.unclassified, 0)
          }}
          个缺方向。{{ num(data.matched, 0) }} / {{ num(data.symbols, 0) }} 只匹配到图表
          <template v-if="data.retired">，含 {{ data.retired }} 只退市股</template>
          。
          <template v-if="m === 'hk'">持仓日期有结算时差，持股变化也可能来自公司行动。</template>
          记录时点不等同于首次公开时点，窗口可能重叠且有幸存者偏差。未计手续费、停牌或涨跌停的成交限制，仅供回顾，不参与评分。
        </p>
      </div>
    </div>
  </details>
</template>
<style scoped>
.reaction {
  font-size: 12px;
  border-bottom: 1px solid var(--line);
  font-variant-numeric: tabular-nums;
  color: var(--sub);
}
summary {
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 17px;
  background: var(--flat);
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
summary small {
  margin-left: auto;
}
summary svg,
.controls svg {
  width: 15px;
  height: 15px;
  color: var(--brand);
}
summary strong {
  color: var(--brand);
  font-size: 13px;
}
.reaction[open] .fold {
  transform: rotate(180deg);
}
.study {
  padding: 14px 17px;
  border-top: 1px solid var(--line);
}
.heading,
.line {
  gap: 8px;
}
.controls {
  gap: 6px;
}
.controls .segment {
  margin-right: 10px;
}
.compare-groups {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 14px 0 10px;
}
.compare-groups button {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 12px;
  text-align: left;
  color: inherit;
}
.compare-groups button[aria-pressed='true'] {
  border-color: var(--brand);
  background: var(--brand-bg);
}
.compare-groups button:hover {
  border-color: var(--brand);
}
strong {
  font-size: 13px;
  color: var(--ink);
}
small {
  font-size: 11.5px;
}
.stats {
  display: grid;
  grid-template-columns: 1fr 1.25fr 1fr;
  gap: 5px;
  margin-top: 10px;
}
.stats b {
  display: block;
  margin-top: 3px;
  font-weight: 650;
  font-size: 14px;
}
.paired {
  line-height: 1.9;
  margin: 0 0 15px;
}
.paired strong {
  margin-right: 4px;
}
.measured {
  margin-top: 9px;
  max-height: 247px;
}
.measured td,
.measured th {
  font-size: 12px;
  padding: 8px 12px;
}
.measured td:first-child {
  font-weight: 600;
}
.measured tbody tr:first-child {
  background: var(--flat);
  font-weight: 620;
}
.bar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: flex-end;
}
.bar i {
  position: relative;
  display: block;
  width: 100px;
  height: 9px;
  background: var(--soft);
  margin-right: auto;
}
.bar i::before,
.bar em {
  position: absolute;
  top: 0;
  height: 100%;
}
.bar i::before {
  content: '';
  left: 50%;
  width: 1px;
  background: var(--muted);
}
.bar em {
  background: currentColor;
  opacity: 0.77;
  border-radius: 2px;
}
.explain {
  margin: 12px 0 0;
  line-height: 1.75;
  font-size: 12px;
  color: var(--sub);
}
.explain p {
  margin: 4px 0;
}
@media (max-width: 1150px) {
  .stats b {
    font-size: 12px;
  }
  .stats {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .stats > span {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
}
@media (max-width: 730px) {
  .study {
    padding: 12px;
  }
  summary span {
    display: none;
  }
  .compare-groups {
    grid-template-columns: 1fr;
    gap: 6px;
  }
  .compare-groups button {
    padding: 10px;
  }
  .stats {
    display: grid;
    grid-template-columns: 1fr 1.3fr 1fr;
    margin-top: 7px;
  }
  .stats > span {
    display: block;
  }
  .bar i {
    display: none;
  }
}
</style>
