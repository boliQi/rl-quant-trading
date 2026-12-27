<script setup lang="ts">
import { ChartNoAxesCombined, ChevronDown, ArrowUpRight } from '@lucide/vue'
import { computed } from 'vue'
import type { Market, Horizon } from '../types'
import { armNames } from '../long'
import { home, inspectHistory } from '../state'
import { num, pct, tone } from '../format'

const props = defineProps<{ market: Market; h: Horizon; compact?: boolean }>()
const data = computed(() => home.value?.markets[props.market])
const check = computed(() => data.value?.plans[props.h].history)
</script>

<template>
  <details v-if="check" class="method-check" :class="{ compact }" :key="market + h">
    <summary>
      <ChartNoAxesCombined />
      <b>{{ armNames[check.method] }} · 历史成分对照</b>
      <span>{{ check.start.slice(0, 4) }} – {{ check.end.slice(0, 4) }}</span>
      <span>高于持有指数 {{ check.beat }} / {{ check.phases }} 组</span>
      <span>
        最深回撤
        <em class="down">{{ pct(check.drawdown, 1) }}</em>
      </span>
      <ChevronDown />
    </summary>
    <div class="evidence">
      <div class="numbers">
        <div>
          方法年化中位数
          <b :class="tone(check.annual)">{{ pct(check.annual) }}</b>
        </div>
        <div>
          指数年化中位数
          <b>{{ pct(check.hold) }}</b>
        </div>
        <div>
          加压后年化
          <b :class="tone(check.pressure)">{{ pct(check.pressure) }}</b>
        </div>
        <div v-if="check.range">
          限开盘区间并加压
          <b :class="tone(check.range.hard)">{{ pct(check.range.hard) }}</b>
        </div>
      </div>
      <p>
        把当前量价方法放在{{ check.benchmark }}历史成分中比较。首组 {{ check.start }} 到
        {{ check.end }}，各组共
        {{ num(check.samples, 0) }}
        次有效选股日，起始组之间重叠。年化与压力年化均取各组中位数，最深回撤取最差组。
      </p>
      <p v-if="check.range">
        若只模拟开盘在观察区间内的候选，买入比例中位数为 {{ pct(check.range.fill, 1, false, false) }}，压力下
        {{ check.range.positive }} / {{ check.range.groups }} 组盈利，最深回撤
        {{ pct(check.range.worst, 1) }}。按开盘价成交是假设。
      </p>
      <div class="extra-record" v-if="check.expanded">
        <b>标普增强档案 · {{ check.expanded.start }} 至 {{ check.expanded.end }}</b>
        <p>
          同方法年化中位数
          <b :class="tone(check.expanded.annual)">{{ pct(check.expanded.annual) }}</b>
          ，持有指数 {{ pct(check.expanded.hold) }}，加压后 {{ pct(check.expanded.pressure) }}。
          <template v-if="check.expanded.coverage">
            报价覆盖中位数 {{ pct(check.expanded.coverage.median, 1, false, false) }}。
          </template>
          <span
            class="warn"
            v-if="(check.annual - check.hold) * (check.expanded.annual - check.expanded.hold) < 0"
          >
            换用增强档案后，年化中位数与持有指数的高低关系发生反转。
          </span>
          两份档案对已退市证券的收录不同，缺失的退出结算仍会影响结果。
        </p>
      </div>
      <p>
        <span v-if="check.coverage" :class="{ warn: check.coverage.median < 0.8 }">
          <template v-if="check.coverage.unverifiedDays">
            有 {{ num(check.coverage.unverifiedDays, 0) }} 日无法核实完整名单。自
            {{ check.coverage.from }} 起，
          </template>
          历史成分行情覆盖中位数 {{ pct(check.coverage.median, 1, false, false) }}，{{
            num(check.coverage.low, 0)
          }}
          个交易日低于 80%。缺失成员可能扭曲收益与风险。
        </span>
        <span v-else>部分历史成分可能缺失。</span>
        此处只看量价排序。当前计划还会核对公司资料、仓位和风险，个股与实际计划表现可能不同。
      </p>
      <div class="between wrap">
        <small :class="{ warn: data?.asOf !== check.asOf }">
          历史档案 {{ check.asOf }}{{ data?.asOf !== check.asOf ? ' · 与最新行情日期不同' : '' }}
        </small>
        <button class="link" @click="inspectHistory(market, h)">
          打开跨年代检验
          <ArrowUpRight />
        </button>
      </div>
    </div>
  </details>
</template>

<style scoped>
.method-check {
  margin-top: 14px;
  min-width: 0;
  background: var(--flat);
  font-size: 12px;
  border-radius: 8px;
  line-height: 1.6;
  color: var(--sub);
}
.method-check.compact {
  margin: 0 20px 15px;
}
summary {
  cursor: pointer;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 16px;
  padding: 11px 14px;
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
summary svg {
  width: 15px;
  height: 15px;
}
summary svg:first-child {
  color: var(--brand);
  margin-right: -9px;
}
summary svg:last-child {
  margin-left: auto;
}
[open] summary svg:last-child {
  transform: rotate(180deg);
}
summary b {
  font-weight: 580;
}
em {
  font-style: normal;
  font-weight: 600;
}
.evidence {
  padding: 0 15px 12px;
}
.numbers {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  border-top: 1px solid var(--line);
  padding-top: 12px;
}
.numbers b {
  display: block;
  font-size: 16px;
  line-height: 1.8;
}
.evidence p {
  font-size: 12px;
  line-height: 1.7;
  margin: 4px 0;
}
.extra-record {
  padding: 10px 12px 6px;
  margin: 8px 0;
  border-left: 3px solid var(--brand);
  background: var(--surface);
}
.extra-record > b {
  font-weight: 600;
  color: var(--ink);
}
.between {
  margin-top: 8px;
}
small {
  font-size: 11px;
}
@media (max-width: 820px) {
  .numbers {
    grid-template-columns: 1fr 1fr;
  }
  .method-check.compact {
    margin: 0 10px 10px;
  }
}
@media print {
  .method-check.compact {
    display: none;
  }
}
</style>
