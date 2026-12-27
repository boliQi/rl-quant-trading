<script setup lang="ts">
import { computed } from 'vue'
import { ListFilter, Download } from '@lucide/vue'
import type { Arm, EntryStudy, PriceMethod } from '../long'
import { armNames } from '../long'
import { num, pct, tone } from '../format'
import { csv } from '../data'
const props = defineProps<{ data: EntryStudy; method: Arm; filename: string; live?: PriceMethod }>()
const methods = computed(() => Object.keys(props.data.arms) as PriceMethod[])
const focus = computed(() =>
  props.method === 'guard' ? 'rule' : props.method === 'budget' ? 'blend' : props.method,
)
const rows = computed(() => methods.value.map((key) => ({ key, ...props.data.arms[key]! })))
function download() {
  csv(
    props.filename + '-开盘区间对照',
    [
      '方法',
      '起点平移天数',
      '首次信号',
      '结束日期',
      '候选名额',
      '假设买入次数',
      '入选成交比例',
      '开盘年化',
      '区间年化',
      '年化差',
      '开盘压力年化',
      '区间压力年化',
      '开盘最大回撤',
      '区间最大回撤',
      '区间期末无法卖出只数',
    ],
    rows.value.flatMap((r) =>
      r.phases.map((p) => [
        armNames[r.key],
        p.offset,
        p.start,
        p.end,
        p.slots,
        p.entries,
        p.fill,
        p.base,
        p.annual,
        p.change,
        p.baseHard,
        p.hard,
        p.baseDrawdown,
        p.drawdown,
        p.unresolved,
      ]),
    ),
  )
}
</script>
<template>
  <section class="card card-pad band-test">
    <header class="between wrap">
      <div>
        <h3 class="title-icon">
          <ListFilter class="brand" />
          开盘价落在观察区间时才模拟买入
        </h3>
        <p>
          固定同一天的同一批候选，以信号日收盘价为中心，下沿 {{ num(-data.low, 2) }} 倍、上沿
          {{ num(data.high, 2) }} 倍平均真实波幅。
        </p>
      </div>
      <button class="btn" @click="download">
        <Download />
        导出区间对照
      </button>
    </header>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>量价方法</th>
            <th>买入比例</th>
            <th>开盘年化</th>
            <th>区间年化</th>
            <th>年化改善组</th>
            <th>区间压力年化</th>
            <th>区间最深回撤</th>
            <th>回撤下降组</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.key" :class="{ focus: r.key === focus }">
            <td>
              {{ armNames[r.key] }}
              <small v-if="r.key === live" class="brand">当前方法</small>
            </td>
            <td>{{ pct(r.fill, 1, false, false) }}</td>
            <td>{{ pct(r.base) }}</td>
            <td :class="tone(r.annual)">{{ pct(r.annual) }}</td>
            <td>{{ r.improved }} / {{ r.groups }}</td>
            <td :class="tone(r.hard)">{{ pct(r.hard) }}</td>
            <td class="down">{{ pct(r.worst, 1) }}</td>
            <td>{{ r.reduced }} / {{ r.groups }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>
      各组买入比例和年化取中位数，买入比例按有信号的候选名额计算。开盘组按次日开盘尝试买入，区间组只保留开盘落在区间内的订单，空余名额保留现金。单组压力收益另扣成本，未退出部分按零计。
    </p>
    <p class="warn">
      假设能观察开盘价并以该价成交，实际可能有偏差。区间用复权价格近似，忽略最小报价单位和取整。没有使用当前新闻、仓位或财报，不代表整套计划的实绩。
    </p>
  </section>
</template>
<style scoped>
.band-test {
  min-width: 0;
  overflow: hidden;
}
.band-test header {
  gap: 10px;
}
.band-test p {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.7;
  margin: 7px 0 0;
}
.table-scroll {
  margin: 15px 0 12px;
}
table {
  min-width: 890px;
}
.focus td {
  background: var(--brand-faint);
  font-weight: 600;
}
small {
  font-size: 11px;
  margin-left: 6px;
}
</style>
