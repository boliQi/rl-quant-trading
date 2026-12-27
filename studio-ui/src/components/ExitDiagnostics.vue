<script setup lang="ts">
import { ref, computed } from 'vue'
import { FileCheck2, Download, ArrowUpRight, ArrowRight } from '@lucide/vue'
import { csv } from '../data'
import { num, pct, tone, safeLink } from '../format'
import type { ExecutionMode, ExecutionCheck, CashDeal } from '../joint'
const props = defineProps<{ sample: ExecutionCheck; name: string }>()
const arm = ref<ExecutionMode>('net')
const lag = ref(Object.keys(props.sample.settlements ?? {})[0] || '')
const methods = { full: '全部重建', net: '差额调整' }
const scenario = computed(() => props.sample.settlements?.[lag.value])
const weight = (n: number) => pct(n, 2, false, false)
const period = computed(() => props.sample.phases.length)
const line = computed(() => scenario.value?.[arm.value])
const count = (security: string) => scenario.value?.credits[security]?.[arm.value] ?? 0
const missing = computed(() =>
  (scenario.value?.residual ?? props.sample.residual ?? [])
    .filter((x) => x[arm.value].phases > 0)
    .map((x) => ({ code: x.security, last: x.last, ...x[arm.value] }))
    .sort((a, b) => b.weight - a.weight),
)
const base = computed(() => props.sample[arm.value])
const book = computed(() =>
  [...(scenario.value?.deals ?? [])].sort(
    (a, b) => count(b.security) - count(a.security) || a.last.localeCompare(b.last),
  ),
)
const valid = computed(() => book.value.filter((v) => v.status === 'matched').length)
const used = computed(() => book.value.filter((x) => count(x.security) > 0).length)
const status: Record<CashDeal['status'], string> = {
  matched: '已核对',
  unmatched: '未匹配',
  pending: '尚未到账',
  conflict: '报价冲突',
}
const tag = computed(() => [props.name, methods[arm.value], period.value + '日', props.sample.end].join('-'))
function downloadDeals() {
  csv(
    '知衡-收购依据-' + tag.value,
    [
      '证券标识',
      '公司',
      '最后行情日',
      '原始收盘（美元）',
      '收购完成',
      '每股现金（美元）',
      '按第几个交易日到账',
      '假设入账日',
      '核对状态',
      '实际持有并结算的模拟起点组数',
      '起点总数',
      '披露',
      '补充披露',
    ],
    book.value.map((d) => [
      d.security,
      d.company,
      d.last,
      d.raw,
      d.completed,
      d.amount,
      lag.value,
      d.available,
      status[d.status],
      count(d.security),
      period.value,
      d.link,
      d.extra,
    ]),
  )
}
function positions() {
  csv(
    '知衡-期末未售-' + tag.value,
    [
      '历史证券',
      '起日',
      '止日',
      '模拟方法',
      '收购对照（交易日）',
      '最后报价',
      '涉及组数',
      '全部组数',
      '全起点平均占比（%）',
    ],
    missing.value.map((v) => [
      v.code,
      props.sample.start,
      props.sample.end,
      methods[arm.value],
      lag.value || '未计',
      v.last,
      v.phases,
      period.value,
      v.weight * 100,
    ]),
  )
}
function offsets() {
  const q = props.sample
  csv(
    '知衡-收购结算对照-' + tag.value,
    [
      '样本',
      '周期',
      '首日',
      '末日',
      '起点偏移',
      '假设收购完成后到账（交易日）',
      '重建年化',
      '差额年化',
      '重建压力年化',
      '差额压力年化',
      '重建年成交倍数',
      '差额年成交倍数',
      '重建最大回撤',
      '差额最大回撤',
      '持有指数年化',
    ],
    Object.entries({ '0': q, ...q.settlements }).flatMap(([delay, result]) =>
      result.phases.map((v, i) => [
        props.name,
        period.value,
        q.start,
        q.end,
        i,
        delay === '0' ? '未计' : delay,
        ...v,
        q.baseline,
      ]),
    ),
  )
}
</script>
<template>
  <section class="card card-pad exits" aria-label="期末未售核查">
    <div class="between wrap top">
      <h3 class="title-icon">
        <FileCheck2 />
        {{ line ? '现金收购结算对照' : '期末未售核查' }} · {{ period }} 日调仓
      </h3>
      <div class="rows wrap">
        <div class="segment compact" aria-label="结算调仓方式">
          <button
            v-for="(title, key) in methods"
            :key="key"
            :class="{ on: arm === key }"
            :aria-pressed="arm === key"
            @click="arm = key"
          >
            {{ title }}
          </button>
        </div>
        <button class="btn sm" v-if="line" @click="offsets">
          <Download />
          导出结算对照
        </button>
      </div>
    </div>
    <template v-if="line">
      <p>
        保留原排名、开盘时点和费用，对已核对的普通股现金收购另算一组。交易完成后的第
        <select aria-label="收购到账间隔" v-model="lag">
          <option v-for="(_, key) in sample.settlements" :value="key" :key="key">{{ key }}</option>
        </select>
        个交易日收盘记入现金，从之后的调仓起才可使用。实际到账时间未知。
      </p>
      <div class="figures">
        <div>
          <span>期末未售占比 · 起点中位数</span>
          <div class="before-after">
            <b>{{ weight(base.unreleased) }}</b>
            <ArrowRight />
            <strong>{{ weight(line.unreleased) }}</strong>
          </div>
          <div class="compare">
            <i :style="{ width: base.unreleased * 100 + '%' }"></i>
            <i :style="{ width: line.unreleased * 100 + '%' }"></i>
          </div>
        </div>
        <div>
          <span>年化收益</span>
          <div class="before-after">
            <b>{{ pct(base.annual) }}</b>
            <ArrowRight />
            <strong :class="tone(line.annual)">{{ pct(line.annual) }}</strong>
          </div>
          <small>持有指数 {{ pct(sample.baseline) }}</small>
        </div>
        <div>
          <span>压力年化</span>
          <div class="before-after">
            <b>{{ pct(base.pressure) }}</b>
            <ArrowRight />
            <strong :class="tone(line.pressure)">{{ pct(line.pressure) }}</strong>
          </div>
          <small>仍未售出的余额按零回收</small>
        </div>
        <div>
          <span>最大回撤中位数</span>
          <div class="before-after">
            <b>{{ pct(base.draw) }}</b>
            <ArrowRight />
            <strong :class="tone(line.draw)">{{ pct(line.draw) }}</strong>
          </div>
          <small>最差起点 {{ pct(line.worst) }}</small>
        </div>
      </div>
      <p>
        左值沿用最后估价，右值计入已匹配的现金收购。清单是在发现历史缺口后整理的。仅测试固定美元现金，不含换股、附条件权益或可选对价，不据此调整当前计划。
      </p>
      <details>
        <summary>
          收购依据 · {{ book.length }} 宗中匹配 {{ valid }} 宗，至少一组持有并结算 {{ used }} 宗
        </summary>
        <div class="between wrap actions">
          <span>按实际参与结算的起点组数排列。每股美元金额按最后报价日的复权比例换算，不计税费和利息。</span>
          <button class="btn sm" @click="downloadDeals">
            <Download />
            导出依据
          </button>
        </div>
        <div class="table-scroll">
          <table aria-label="普通股现金收购依据">
            <thead>
              <tr>
                <th>证券标识</th>
                <th>公司</th>
                <th>最后报价</th>
                <th>原收盘价</th>
                <th>每股现金</th>
                <th>完成日</th>
                <th>假设到账日</th>
                <th>涉及起点</th>
                <th>SEC 披露</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="v in book" :key="v.security">
                <td>{{ v.security }}</td>
                <td>{{ v.company }}</td>
                <td>{{ v.last }}</td>
                <td>{{ num(v.raw, 3) }}</td>
                <td>{{ num(v.amount) }}</td>
                <td>{{ v.completed }}</td>
                <td>{{ v.available || status[v.status] }}</td>
                <td>{{ count(v.security) }} / {{ period }}</td>
                <td>
                  <a :href="safeLink(v.link)" target="_blank" rel="noopener noreferrer">
                    原件
                    <ArrowUpRight />
                  </a>
                  <a v-if="v.extra" :href="safeLink(v.extra)" target="_blank" rel="noopener noreferrer">
                    补充
                    <ArrowUpRight />
                  </a>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </template>
    <details v-if="missing.length">
      <summary>{{ line ? '结算后仍未售出' : '期末仍未售出' }} · {{ missing.length }} 个证券标识</summary>
      <div class="between wrap actions">
        <span>按所有起点的平均期末占比排列，未持有的组计零。个股占比之和与上方的中位数可能不同。</span>
        <button class="btn sm" @click="positions">
          <Download />
          导出未售明细
        </button>
      </div>
      <div class="table-scroll">
        <table aria-label="期末仍未售出证券">
          <thead>
            <tr>
              <th>历史证券标识</th>
              <th>最后行情日</th>
              <th>涉及起点</th>
              <th>平均占比</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="v in missing" :key="v.code">
              <td>{{ v.code }}</td>
              <td>{{ v.last || '—' }}</td>
              <td>{{ v.phases }} / {{ period }}</td>
              <td>{{ weight(v.weight) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
    <p v-else class="quiet">这组调仓方式下没有期末未售余额。</p>
  </section>
</template>
<style scoped>
.exits {
  min-width: 0;
  container-type: inline-size;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.top,
.rows,
.actions {
  gap: 9px;
}
p,
.actions {
  margin: 12px 0;
  color: var(--sub);
  line-height: 1.8;
  font-size: 12px;
}
p select {
  margin: 0 4px;
  font-weight: 600;
  min-height: 28px;
  padding-block: 2px;
  font-size: 13px;
}
.figures {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 15px;
}
.figures > div {
  background: var(--flat);
  border: 1px solid var(--line);
  padding: 13px;
  border-radius: 9px;
  min-width: 0;
  color: var(--sub);
  font-size: 12px;
}
.before-after {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
  margin: 6px 0 7px;
}
.before-after b {
  font-weight: 500;
  font-size: 13px;
  color: var(--sub);
}
.before-after svg {
  align-self: center;
  width: 15px;
}
.before-after strong {
  font-size: 18px;
  font-weight: 620;
}
.compare {
  display: grid;
  gap: 3px;
  padding: 4px 0;
}
.compare i {
  height: 4px;
  border-radius: 1px;
  background: var(--muted);
}
.compare i + i {
  background: var(--brand);
}
small {
  font-size: 11px;
}
details {
  border-top: 1px solid var(--line);
  padding: 11px 0;
}
details:last-child {
  padding-bottom: 0;
}
summary {
  cursor: pointer;
  font-weight: 560;
  color: var(--brand);
  line-height: 1.75;
}
.table-scroll {
  max-height: 330px;
}
th,
td {
  padding: 10px 12px;
  font-size: 12px;
}
a {
  display: inline-flex;
  color: var(--brand);
  align-items: center;
}
a svg {
  width: 13px;
  height: 13px;
}
a + a {
  margin-left: 6px;
}
@container (max-width:900px) {
  .figures {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width:438px) {
  .figures {
    grid-template-columns: 1fr;
  }
  .figures > div {
    padding: 10px 12px;
  }
  .before-after {
    margin: 3px 0;
  }
  .before-after strong {
    font-size: 16px;
  }
}
</style>
