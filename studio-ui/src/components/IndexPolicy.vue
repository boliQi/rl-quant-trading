<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, ShieldCheck } from '@lucide/vue'
import { csv } from '../data'
import { num, pct, tone } from '../format'
import type { Horizon } from '../types'
import { policyNames, type Policy, type PolicyComparison } from '../long'

const props = defineProps<{ data: PolicyComparison; name: string; horizon: Horizon }>()
const methods = Object.keys(policyNames) as Policy[]
const scores = computed(() => props.data.scores)
const phase = computed(() => props.data.phases[0])
const detail = ref<Exclude<Policy, 'hold'>>('risk')
const rows = computed(() => props.data.years.slice().reverse())
function exportPhases() {
  csv(
    props.name + '-指数仓位-' + props.horizon + '日',
    [
      '调仓交易日间隔',
      '起点平移天数',
      '首次信号',
      '首次成交',
      '最后退出',
      '完整周期',
      '仓位方案',
      '累计收益',
      '年化收益',
      '最大回撤',
      '压力年化收益',
      '平均目标仓位',
      '年换手倍数',
      '往返成本bp',
      '额外往返成本bp',
    ],
    props.data.phases.flatMap((x) =>
      methods.map((k) => {
        const s = x.stats[k]
        return [
          props.horizon,
          x.offset,
          x.signal,
          x.first,
          x.end,
          x.cycles,
          policyNames[k],
          s.net,
          s.annual,
          s.drawdown,
          s.stressAnnual,
          s.target ?? 1,
          s.turnover,
          k === 'hold' ? 0 : props.data.cost,
          k === 'hold' ? 0 : props.data.extra,
        ]
      }),
    ),
  )
}
function exportYears() {
  csv(
    props.name + '-指数仓位-' + props.horizon + '日-首组分年',
    ['首组年份', '开始', '结束', '交易日', '仓位方案', '年内收益', '年内最大回撤'],
    props.data.years.flatMap((y) =>
      methods.map((k) => [y.year, y.from, y.through, y.days, policyNames[k], y[k].net, y[k].drawdown]),
    ),
  )
}
</script>

<template>
  <section class="card card-pad policy">
    <header class="between wrap">
      <div>
        <h3 class="title-icon">
          <ShieldCheck class="brand" />
          指数仓位对照 · 每 {{ horizon }} 个交易日调整
        </h3>
        <p>
          首组 {{ phase.first }} 至 {{ phase.end }}，{{ num(phase.cycles, 0) }} 个完整周期。共
          {{ data.phases.length }} 个错开起点，组间有重叠。
        </p>
      </div>
      <button class="btn" @click="exportPhases">
        <Download />
        导出各组
      </button>
    </header>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>仓位方案</th>
            <th>年化中位数</th>
            <th>压力年化</th>
            <th>平均目标仓位</th>
            <th>最深回撤</th>
            <th>回撤下降组数</th>
            <th>收益更高组数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="k in methods" :key="k">
            <td>
              <strong>{{ policyNames[k] }}</strong>
            </td>
            <td :class="tone(scores[k].annual)">
              <b>{{ pct(scores[k].annual) }}</b>
            </td>
            <td>{{ pct(scores[k].stressAnnual) }}</td>
            <td>{{ pct(scores[k].target ?? 1, 1, false, false) }}</td>
            <td class="down">
              <span class="depth">
                <i :style="{ width: -scores[k].worst * 100 + '%' }" />
                {{ pct(scores[k].worst, 1) }}
              </span>
            </td>
            <td>{{ k === 'hold' ? '基准' : scores[k].reduced + ' / ' + data.phases.length }}</td>
            <td>{{ k === 'hold' ? '基准' : scores[k].beat + ' / ' + data.phases.length }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>
      只用{{ name }}收盘价，信号在下一交易日收盘执行。按实际买卖金额单边计往返成本
      {{ data.cost }} 个基点的一半，压力情景往返另加
      {{ data.extra }} 个基点。与同期持有价格指数比较，基准免成本，现金零利息。仓位与压力年化取各组中位数。
    </p>
    <details>
      <summary>查看仓位规则与首组分年回撤</summary>
      <p>
        指数低于 {{ data.warmup }} 日均线、20 日均线低于 60 日均线，各降低仓位 50 个百分点。波动控制用
        {{ pct(data.target, 0, false, false) }} 除以近
        {{ data.lookback }}
        个交易日的年化波动，最高满仓，无法估算时持有现金。两者取低会选择当天较低的目标仓位。每次调仓前允许仓位随价格自然变化。
      </p>
      <p>
        这是探索性指数模拟，使用连续收盘价计算回撤。指数本身无法直接交易，未计入股息、税差或跟踪误差。首尾年份可能不完整。年内回撤从上年末重算，不等同于整段回撤。
      </p>
      <div class="between wrap">
        <div class="segment compact" role="group" aria-label="分年仓位对照">
          <button
            v-for="k in ['trend', 'risk', 'both'] as const"
            :key="k"
            :aria-pressed="detail === k"
            :class="{ on: detail === k }"
            @click="detail = k"
          >
            {{ policyNames[k] }}
          </button>
        </div>
        <button class="btn" @click="exportYears">
          <Download />
          导出分年
        </button>
      </div>
      <div class="table-scroll years">
        <table>
          <thead>
            <tr>
              <th>年份</th>
              <th>覆盖区间</th>
              <th>持有收益</th>
              <th>{{ policyNames[detail] }}收益</th>
              <th>持有回撤</th>
              <th>{{ policyNames[detail] }}回撤</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="y in rows" :key="y.year">
              <td>{{ y.year }}</td>
              <td>{{ y.from }} 至 {{ y.through }}</td>
              <td :class="tone(y.hold.net)">{{ pct(y.hold.net) }}</td>
              <td :class="tone(y[detail].net)">{{ pct(y[detail].net) }}</td>
              <td class="down">{{ pct(y.hold.drawdown) }}</td>
              <td class="down">{{ pct(y[detail].drawdown) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </section>
</template>
<style scoped>
.policy {
  min-width: 0;
  overflow: hidden;
}
.policy p {
  margin: 7px 0 0;
  color: var(--sub);
  font-size: 12px;
  line-height: 1.75;
}
.policy .between {
  gap: 10px;
}
.policy table {
  min-width: 720px;
}
.policy .table-scroll {
  margin: 14px 0 10px;
}
.depth {
  position: relative;
  display: inline-block;
  min-width: 108px;
  padding: 0 5px;
  isolation: isolate;
}
.depth i {
  position: absolute;
  inset: 0 0 0 auto;
  border-radius: 2px;
  background: currentColor;
  opacity: 0.13;
  z-index: -1;
}
.policy details {
  margin-top: 12px;
  border-top: 1px solid var(--line);
  padding-top: 12px;
}
.policy summary {
  font-size: 13px;
  cursor: pointer;
  font-weight: 600;
}
.policy details .between {
  margin-top: 15px;
}
.years {
  max-height: 354px;
}
</style>
