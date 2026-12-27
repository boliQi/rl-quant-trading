<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, ListChecks } from '@lucide/vue'
import { csv } from '../data'
import { num, pct, tone } from '../format'
import type { Arm, OrderTotals } from '../joint'

const props = defineProps<{
  arm: Arm
  short: number
  method: string
  sample: string
  market: string
}>()
const lag = ref('0')
const weight = (v: number | null | undefined) => pct(v, 2, false, false)
const part = (v: number, total: number) => (total ? weight(v / total) : '—')
function bar(c: OrderTotals) {
  return [
    { text: '已成交', n: c.fills, color: 'var(--brand)' },
    { text: '另一周期已持有', n: c.other, color: 'var(--blue)' },
    { text: '本周期已持有', n: c.conflicts - c.other, color: 'var(--muted)' },
    { text: '无空位', n: c.full, color: 'var(--gold)' },
    { text: '资金或额度不足', n: c.unfunded, color: 'var(--red)' },
    { text: '开盘拦截', n: c.blocked, color: 'var(--sub)' },
  ]
}
const rows = computed(() => {
  const arm = props.arm
  const cases = [
    { lag: '0', matched: 0, label: '保留末次估值', splits: arm.splits, execution: arm.execution! },
    ...Object.entries(arm.settlements ?? {}).map(([key, v]) => ({
      ...v,
      lag: key,
      label: '完成后 ' + key + ' 日入账',
    })),
  ]
  return cases.map((v) => {
    const pairs: { name: string; data: OrderTotals }[] = []
    const { mixedShort, mixedLong, onlyShort, onlyLong } = v.execution
    if (props.short > 0) pairs.push({ name: '短期', data: props.short === 100 ? onlyShort : mixedShort })
    if (props.short < 100) pairs.push({ name: '长期', data: props.short === 0 ? onlyLong : mixedLong })
    const metrics = v.splits[props.short]
    const receipts = pairs.reduce((n, row) => n + row.data.received, 0)
    return { ...v, pairs, metrics, receipts }
  })
})
const active = computed(() => rows.value.find((v) => v.lag === lag.value) ?? rows.value[0])
const comparing = computed(() => rows.value.length > 1)
const accounts = computed(
  () =>
    (props.short === 0 ? '纯长期' : props.short === 100 ? '纯短期' : '混合账户') +
    ' · ' +
    active.value.metrics.phases +
    ' 组',
)
function save() {
  csv(
    props.market +
      '-成交与结算-' +
      props.sample +
      '-' +
      props.method +
      '-短' +
      props.short +
      '-' +
      props.arm.end,
    [
      '档案',
      '方法',
      '开始',
      '截至',
      '初始短期占比',
      '起点组数',
      '期末估值或结算',
      '核对通过宗数',
      '年化中位',
      '压力年化中位',
      '最大回撤中位',
      '期末未售比例中位',
      '指数年化',
      '跑赢组数',
      '账户',
      '候选笔数合计',
      '成交笔数合计',
      '成交率',
      '另一周期持有',
      '本周期持有',
      '无空位',
      '资金或额度不足',
      '开盘拦截',
      '收购入账笔数合计',
    ],
    rows.value.flatMap((v) =>
      v.pairs.map(({ name, data: d }) => [
        props.sample,
        props.method,
        props.arm.start,
        props.arm.end,
        props.short / 100,
        v.metrics.phases,
        v.label,
        v.matched,
        v.metrics.annual,
        v.metrics.pressure,
        v.metrics.draw,
        v.metrics.unreleased,
        props.arm.hold,
        v.metrics.beat,
        name,
        d.attempts,
        d.fills,
        d.attempts ? d.fills / d.attempts : null,
        d.other,
        d.conflicts - d.other,
        d.full,
        d.unfunded,
        d.blocked,
        d.received,
      ]),
    ),
  )
}
</script>
<template>
  <section class="card card-pad fills" aria-label="组合成交与结算">
    <header class="between wrap">
      <div>
        <h2 class="title-icon">
          <ListChecks />
          候选订单去了哪里
        </h2>
        <small>{{ accounts }} · {{ method }}</small>
      </div>
      <div class="rows wrap tools">
        <select v-if="comparing" v-model="lag" aria-label="组合收购处理">
          <option v-for="row in rows" :key="row.lag" :value="row.lag">{{ row.label }}</option>
        </select>
        <button class="btn" @click="save">
          <Download />
          导出成交核算
        </button>
      </div>
    </header>
    <div class="sides" aria-live="polite">
      <div v-for="{ name, data: d } in active.pairs" :key="name" class="side">
        <div class="between wrap">
          <span>
            {{ name }}成交率
            <b>{{ part(d.fills, d.attempts) }}</b>
          </span>
          <small>{{ num(d.fills, 0) }} / {{ num(d.attempts, 0) }} 笔</small>
        </div>
        <div class="track" aria-hidden="true">
          <span
            v-for="item in bar(d)"
            :key="item.text"
            :style="{ width: d.attempts ? (100 * item.n) / d.attempts + '%' : '0%', background: item.color }"
          ></span>
        </div>
        <div class="legends">
          <template v-for="item in bar(d).slice(1)" :key="item.text">
            <span v-if="item.n" :title="num(item.n, 0) + ' 笔'">
              <i :style="{ background: item.color }" />
              {{ item.text }}
              <strong>{{ part(item.n, d.attempts) }}</strong>
            </span>
          </template>
          <span v-if="d.attempts === 0">没有符合条件的候选订单</span>
          <span v-else-if="d.attempts === d.fills">全部成交</span>
        </div>
      </div>
    </div>
    <p>
      各起点有信号且目标仓位大于零时，合计每笔候选的首次执行结果。开盘受限、已持有、无空位、可用资金或风险额度不足依次判断，每笔只算一次。各组日期重叠。
    </p>
    <template v-if="comparing">
      <div class="between wrap subtitle">
        <h3>现金收购对照</h3>
        <small>同期持有指数 {{ pct(arm.hold) }} · 收益、回撤与未售比例取起点中位数</small>
      </div>
      <div class="table-scroll">
        <table aria-label="组合结算对照">
          <thead>
            <tr>
              <th>模拟处理</th>
              <th>年化</th>
              <th>压力年化</th>
              <th>最大回撤</th>
              <th>期末未售</th>
              <th>跑赢组数</th>
              <th>每组平均入账</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.lag" :class="{ selected: row.lag === active.lag }">
              <td>
                <button class="link" :aria-pressed="row.lag === active.lag" @click="lag = row.lag">
                  {{ row.label }}
                </button>
              </td>
              <td :class="tone(row.metrics.annual)">{{ pct(row.metrics.annual) }}</td>
              <td :class="tone(row.metrics.pressure)">{{ pct(row.metrics.pressure) }}</td>
              <td>{{ pct(row.metrics.draw) }}</td>
              <td>{{ weight(row.metrics.unreleased) }}</td>
              <td>{{ row.metrics.beat }} / {{ row.metrics.phases }}</td>
              <td>{{ row.lag === '0' ? '—' : num(row.receipts / row.metrics.phases, 1) + ' 笔' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        选择处理方式可核对上方成交率。按事后整理的固定现金收购清单，在完成后的指定指数交易日收盘入账，此后方可使用。剩余未售仓位在压力情景下按零回收。逐宗披露见「换手检验
        → 标普增强档案」。仅这张卡切换假设，页面其余图表保留原估值。
      </p>
    </template>
    <p v-else>
      按末次估值，期末仍未售出部分占净值的中位数为 {{ weight(active.metrics.unreleased) }}。压力情景按零回收。
    </p>
  </section>
</template>
<style scoped>
.fills {
  container-type: inline-size;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  min-width: 0;
  overflow: hidden;
}
header,
.tools,
.between {
  gap: 10px;
}
header small {
  display: block;
  margin-top: 5px;
}
.sides {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 12px;
  margin: 16px 0 11px;
}
.side {
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px;
  min-width: 0;
}
.side b {
  font-size: 20px;
  color: var(--brand);
  margin-left: 5px;
}
.track {
  height: 9px;
  display: flex;
  border-radius: 5px;
  overflow: hidden;
  margin: 10px 0 12px;
  background: var(--edge);
}
.legends {
  display: flex;
  align-items: center;
  gap: 8px 14px;
  flex-wrap: wrap;
}
.legends span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--sub);
  font-size: 12px;
}
.legends i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
}
.legends strong {
  color: var(--text);
  font-weight: 550;
}
p {
  margin: 9px 0 0;
  color: var(--sub);
  line-height: 1.8;
  font-size: 12px;
}
.subtitle {
  margin: 14px 0 9px;
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
h3 {
  font-size: 14px;
  margin: 0;
}
.selected td {
  background: var(--brand-faint);
}
.table-scroll {
  max-width: 100%;
}
td button {
  font-size: 13px;
}
@container (max-width:700px) {
  .sides {
    grid-auto-flow: row;
  }
  .side {
    padding: 11px;
  }
}
</style>
