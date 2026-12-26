<script setup lang="ts">
import { computed, ref } from 'vue'
import { CircleHelp, Clock3, Download, ListChecks, Scale, TriangleAlert } from '@lucide/vue'
import type { Edition, Forward, Num } from '../types'
import { labels, names, num, pct, price, shortDate, tone } from '../format'
import { csv, paginate } from '../data'
import { openStock, horizon } from '../state'
import Pager from './Pager.vue'

const props = defineProps<{ result: Forward }>()
const stats = computed(() => props.result.signals)
const mode = ref<'all' | 'watch' | 'missing' | 'due'>('all')
const onlyGrid = ref(false)
const next = computed(() =>
  [...props.result.rows].reverse().find((r) => r.independent && !r.due && r.items.length),
)
const allRows = computed(() =>
  props.result.rows.flatMap((period) =>
    period.items.map((item) => ({ period, item, obs: item.observation })),
  ),
)
const listed = computed(() =>
  allRows.value.filter(({ period, item, obs }) => {
    if (onlyGrid.value && !period.independent) return false
    if (mode.value === 'watch') return !item.shares
    if (mode.value === 'missing') return period.due && (obs.state !== 'complete' || obs.index == null)
    return mode.value !== 'due' || period.due
  }),
)
const { page, size, count, subset } = paginate(() => listed.value, 15)
const comparison = computed(() => [
  {
    title: '全部候选',
    net: stats.value.all,
    stress: stats.value.allStressed,
    ref: stats.value.index,
    note: '全部按首次开盘价观察',
  },
  {
    title: '开盘在区间内',
    net: stats.value.band,
    stress: stats.value.bandStressed,
    ref: stats.value.bandIndex,
    note: '落在区间外的名额保留现金',
  },
])
function spread(a?: Num, b?: Num) {
  return a == null || b == null ? null : a - b
}
function inBand(v?: boolean) {
  return v == null ? '—' : v ? '区间内' : '区间外'
}
type Obs = Edition['items'][number]['observation']
function status(obs: Obs) {
  return obs.state === 'complete' && obs.index == null ? '指数待补' : obs.label
}
function save() {
  const r = props.result
  csv(
    '候选检验-' + r.market + '-' + r.horizon + '日',
    [
      '市场',
      '周期',
      '首版日期',
      '首次发布时间',
      '开盘日',
      '到期日',
      '不重叠组',
      '方法',
      '模型版本',
      '股票代码',
      '名称',
      '初始分数',
      '原模拟股数',
      '模拟限制',
      '区间下沿',
      '区间上沿',
      '开盘价',
      '开盘是否在区间内',
      '观察状态',
      '截至日期',
      '往返成本（基点）',
      '候选净回报',
      '同期指数',
      '相对指数差额',
      '额外成本（基点）',
      '加压回报',
      '按区间观察的名额回报',
      '按区间观察的同投入指数',
      '首次触及失效线',
      '首次触及上方复核线',
    ],
    listed.value.map(({ period: p, item: v, obs: o }) => [
      labels[r.market],
      r.horizon,
      p.day,
      p.created,
      p.entry,
      p.expires,
      p.independent ? '是' : '否',
      names[p.method],
      p.revision,
      v.symbol,
      v.name,
      v.score,
      v.shares,
      v.why,
      v.low,
      v.high,
      o.opening,
      o.inside == null ? '' : inBand(o.inside),
      status(o),
      o.last,
      v.costBps,
      o.return,
      o.index,
      spread(o.return, o.index),
      stats.value.stressBps,
      o.stressed,
      o.inside === false ? 0 : o.return,
      o.inside === false ? 0 : o.index,
      o.invalidOn,
      o.reviewOn,
    ]),
  )
}
</script>

<template>
  <section class="card card-pad candidate-check">
    <header class="between wrap">
      <h2 class="title-icon">
        <Scale />
        首版候选表现
        <span class="pill blue">独立观察</span>
      </h2>
      <small>{{ labels[result.market] }} · {{ result.horizon }} 个交易日 · 对照{{ result.benchmark }}</small>
    </header>
    <p>
      跟踪首版清单上每只股票从下次开盘到到期收盘的表现。零股观察与模拟持仓都保留，检验结果不计入资金损益。
    </p>
    <div class="counters">
      <div>
        <small>候选次数</small>
        <b>{{ num(stats.total, 0) }}</b>
      </div>
      <div>
        <small>其中零股观察</small>
        <b>{{ num(stats.watch, 0) }}</b>
      </div>
      <div>
        <small>开盘区间内 / 外</small>
        <b>{{ stats.entered }} / {{ stats.missed }}</b>
      </div>
      <div>
        <small>不重叠到期批次</small>
        <b>{{ stats.matured }}</b>
      </div>
      <div>
        <small>可比 / 待补批次</small>
        <b>{{ stats.comparable }} / {{ stats.gaps }}</b>
      </div>
    </div>
    <div v-if="stats.gaps" class="hint caution">
      <TriangleAlert />
      有 {{ stats.gaps }} 个到期批次缺少完整的价格或指数，平均回报已暂停。下方选「到期待补」可查看明细。
    </div>
    <div v-else-if="!stats.matured" class="hint positive">
      <Clock3 />
      <span v-if="next">
        下一批在 {{ next.entry }} 开始观察，{{
          next.expires
        }}
        收盘并更新数据后可首次检验这批候选。期间表现仅在明细显示。
      </span>
      <span v-else>还没有到期的非空批次。完成开盘前的首次全市场更新后，候选会自动列入检验。</span>
    </div>
    <div class="table-scroll comparisons" v-else>
      <table>
        <thead>
          <tr>
            <th>检验口径</th>
            <th>平均单期净回报</th>
            <th>同投入指数</th>
            <th>相对指数</th>
            <th>加 {{ stats.stressBps }} 基点</th>
            <th>加压后相对指数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in comparison" :key="c.title">
            <td>
              <b>{{ c.title }}</b>
              <small>{{ c.note }}</small>
            </td>
            <td :class="tone(c.net)">{{ pct(c.net) }}</td>
            <td>{{ pct(c.ref) }}</td>
            <td :class="tone(spread(c.net, c.ref))">{{ pct(spread(c.net, c.ref)) }}</td>
            <td>{{ pct(c.stress) }}</td>
            <td :class="tone(spread(c.stress, c.ref))">{{ pct(spread(c.stress, c.ref)) }}</td>
          </tr>
        </tbody>
      </table>
      <small>
        到期样本共 {{ stats.sampleSize }} 次，其中
        {{ stats.inRange }} 次开盘落在区间。样本少时，结果可能由个别股票或时段主导。
      </small>
    </div>
    <details class="method">
      <summary>
        <CircleHelp />
        如何比较两组结果
      </summary>
      <p>
        全部候选按首次开盘价等权观察。第二组把开盘越界的名额和对应指数权重都留作现金。两组均扣除原计划的往返成本，再分别加
        {{ stats.stressBps }} 个基点复算。区间条件只在开盘后才可确认，实际成交价格可能不同。
      </p>
      <p>
        只汇总从首个批次起按计划到期日排定、不重叠、已到期且有候选的批次。每期等权，各期再取算术平均。统计最近
        {{
          result.limit
        }}
        份记录，同一股票多次入选会分别记录。筛选下方明细不改变这里的样本。相对指数为两者回报率之差。
      </p>
    </details>
  </section>
  <section class="card signals">
    <header class="card-heading wrap">
      <h2>
        <ListChecks />
        候选明细
      </h2>
      <div class="rows wrap">
        <label class="rows">
          <input type="checkbox" v-model="onlyGrid" />
          仅看不重叠批次
        </label>
        <select v-model="mode" aria-label="筛选候选记录">
          <option value="all">所有候选</option>
          <option value="watch">零股观察</option>
          <option value="due">已经到期</option>
          <option value="missing">到期待补</option>
        </select>
        <button class="btn sm" :disabled="!listed.length" @click="save">
          <Download />
          导出候选明细
        </button>
      </div>
    </header>
    <template v-if="listed.length">
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>首版 / 到期</th>
              <th>股票</th>
              <th>原评分</th>
              <th>原模拟股数</th>
              <th>开盘 / 区间</th>
              <th>观察状态</th>
              <th>候选净回报</th>
              <th>同期指数</th>
              <th>相对指数</th>
              <th>加压回报</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="{ period: p, item: v, obs: o } in subset" :key="p.id + '-' + v.symbol">
              <td>
                {{ p.day }}
                <small>{{ shortDate(p.expires) }} · {{ p.independent ? '不重叠' : '重叠' }}</small>
              </td>
              <td>
                <button
                  class="link"
                  @click="openStock(p.market, v.symbol, undefined, horizon)"
                  :title="'查看当前研究 · ' + v.symbol"
                >
                  {{ v.name }}
                </button>
                <small>{{ v.symbol }}</small>
              </td>
              <td>{{ num(v.score, 1) }}</td>
              <td :title="v.why">{{ v.shares ? num(v.shares, 0) : '零股观察' }}</td>
              <td>
                {{ price(o.opening, p.market) }}
                <span v-if="o.inside != null" :class="{ brand: o.inside }">{{ inBand(o.inside) }}</span>
                <small>{{ price(v.low, p.market) }} – {{ price(v.high, p.market) }}</small>
              </td>
              <td>
                <span
                  class="pill"
                  :class="{
                    caution: p.due && (o.state !== 'complete' || o.index == null),
                    positive: o.state === 'complete' && o.index != null,
                  }"
                >
                  {{ status(o) }}
                </span>
                <small v-if="o.last">截至 {{ shortDate(o.last) }}</small>
              </td>
              <td :class="tone(o.return)">{{ pct(o.return) }}</td>
              <td>{{ pct(o.index) }}</td>
              <td :class="tone(spread(o.return, o.index))">{{ pct(spread(o.return, o.index)) }}</td>
              <td>{{ pct(o.stressed) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <Pager v-model:page="page" v-model:size="size" :count="count" :total="listed.length" />
    </template>
    <div v-else class="empty">
      <ListChecks />
      {{ stats.total ? '当前筛选条件下没有记录' : '暂无开盘前的首版候选' }}
    </div>
  </section>
</template>

<style scoped>
.candidate-check p {
  color: var(--sub);
  line-height: 1.8;
  font-size: 13px;
}
.counters {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 16px;
  margin: 18px 0;
}
.counters b {
  font-size: clamp(18px, 1.65vw, 24px);
  display: block;
  color: var(--ink);
  font-weight: 625;
  margin-top: 4px;
}
.comparisons table {
  margin: 8px 0;
}
.comparisons td {
  font-size: 14px;
}
.method {
  margin-top: 14px;
}
.method summary {
  color: var(--brand);
  font-size: 12.5px;
  cursor: pointer;
  width: fit-content;
  display: flex;
  align-items: center;
  gap: 6px;
}
.method summary .lucide {
  width: 15px;
  height: 15px;
}
.method summary::after {
  content: '＋';
}
.method[open] summary::after {
  content: '−';
}
td small {
  display: block;
  margin-top: 3px;
  color: var(--muted);
}
.signals label {
  font-size: 13px;
  color: var(--sub);
  cursor: pointer;
}
.signals input {
  accent-color: var(--brand);
}
.signals select {
  font-size: 13px;
  padding: 6px 8px;
}
.signals td {
  padding-block: 11px;
}
.signals .link {
  max-width: 160px;
  display: block;
  text-overflow: ellipsis;
  white-space: nowrap;
  overflow: hidden;
}
@media (max-width: 940px) {
  .counters {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (max-width: 580px) {
  .counters {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
