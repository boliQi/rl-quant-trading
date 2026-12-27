<script setup lang="ts">
import { ref, shallowRef, watch, computed } from 'vue'
import { Bookmark, ArrowUpRight, ArrowRight, LoaderCircle, CircleAlert } from '@lucide/vue'
import { api } from '../api'
import type { Plan, Detail } from '../types'
import { market, horizon, openStock, save, savedPlan, active, viewQuote } from '../state'
import { pct, price, planDate, tone, num } from '../format'
import PriceLine from './PriceLine.vue'
import WatchButton from './WatchButton.vue'
const props = defineProps<{ plan: Plan }>()
const detail = shallowRef<Detail>(),
  pending = ref(false)
const chartDays = ref(60)
const note = computed(
  () => props.plan.sizing.reason || (props.plan.alert ? '公告或新闻待复核' : '开盘进入区间后观察'),
)
const rangeMove = computed(() => {
  const bars = detail.value?.chart
  if (!bars || bars.length < chartDays.value) return null
  return bars.at(-1)![4] / bars[bars.length - chartDays.value][4] - 1
})
watch(
  () => [props.plan.symbol, props.plan.market, active.value.id],
  async (_, __, onCleanup) => {
    const ctrl = new AbortController()
    onCleanup(() => ctrl.abort())
    detail.value = undefined
    pending.value = true
    try {
      const res = await api.stock(props.plan.market, props.plan.symbol, ctrl.signal)
      if (!ctrl.signal.aborted) detail.value = res
    } catch {
      /* Full stock detail remains accessible in a separate view. */
    } finally {
      if (!ctrl.signal.aborted) pending.value = false
    }
  },
  { immediate: true },
)
</script>

<template>
  <aside class="card plan-preview">
    <div class="between">
      <button class="stock-name left" @click="openStock(plan.market, plan.symbol)" :title="plan.name">
        <span class="rows">
          <h2 class="ellipsis">{{ plan.name }}</h2>
          <ArrowUpRight />
        </span>
        <small class="ellipsis">
          {{ plan.symbol }}
          <i>·</i>
          {{ plan.sector }}
        </small>
      </button>
      <WatchButton :m="plan.market" :symbol="plan.symbol" large />
    </div>
    <div class="between preview-quote">
      <div class="rows price-line">
        <strong>{{ price(plan.price, market) }}</strong>
        <span :class="tone(plan.change)">{{ pct(plan.change, 2, true) }}</span>
      </div>
      <div class="chart-time rows">
        <button class="open-k" title="打开行情中心" @click="viewQuote(plan.market, plan.symbol)">K 线</button>
        <button
          v-for="n in [20, 60, 120]"
          :key="n"
          :class="{ on: chartDays === n }"
          :aria-pressed="chartDays === n"
          @click="chartDays = n"
        >
          {{ n }}日
        </button>
      </div>
    </div>
    <PriceLine
      v-if="detail?.chart.length"
      :m="market"
      :values="detail.chart"
      :days="chartDays"
      class="preview-graph"
      :title="chartDays + ' 个交易日内 ' + pct(rangeMove)"
    />
    <div v-else class="preview-graph placeholder">
      <LoaderCircle class="spin" v-if="pending" />
      <span v-else>暂无走势</span>
    </div>
    <div class="levels">
      <div>
        <small>开盘观察区间</small>
        <b class="brand">{{ price(plan.levels.low, market) }} – {{ price(plan.levels.high, market) }}</b>
      </div>
      <div>
        <small>失效线</small>
        <b>{{ price(plan.levels.invalid, market) }}</b>
      </div>
      <div>
        <small>上方复核</small>
        <b>{{ price(plan.levels.review, market) }}</b>
      </div>
    </div>
    <div class="thesis">
      <div class="between">
        <h4>{{ horizon === '5' ? '短期观察' : '长期观察' }}</h4>
        <small>{{ planDate(plan.entry, plan.asOf) }} – {{ planDate(plan.expires, plan.asOf) }}</small>
      </div>
      <p>{{ plan.reason[horizon === '63' ? 1 : 0] || plan.reason[0] }}</p>
      <button
        class="rows review-line"
        :class="{ warn: plan.alert || plan.sizing.reason }"
        @click="openStock(market, plan.symbol, plan.alert ? 'news' : 'plan')"
      >
        <CircleAlert />
        {{ note }}
      </button>
    </div>
    <div class="preview-actions">
      <button class="btn primary" @click="openStock(market, plan.symbol, 'plan')">
        查看完整计划
        <ArrowRight />
      </button>
      <button
        class="btn"
        :class="{ tint: savedPlan(plan) }"
        @click="save(plan)"
        :title="'模拟上限 ' + num(plan.sizing.shares, 0) + ' 股'"
      >
        <Bookmark :fill="savedPlan(plan) ? 'currentColor' : 'none'" />
        {{ savedPlan(plan) ? '已保存' : '保存计划' }}
      </button>
    </div>
  </aside>
</template>

<style scoped>
.plan-preview {
  display: flex;
  flex-direction: column;
  padding: 21px 23px 20px;
  gap: 14px;
  min-width: 0;
}
.stock-name {
  flex: 1;
  min-width: 0;
}
.stock-name .lucide {
  color: var(--muted);
  width: 16px;
  height: 16px;
}
.stock-name h2 {
  font-size: 19px;
  line-height: 1.35;
}
.stock-name:hover h2,
.stock-name:hover .lucide {
  color: var(--brand);
}
.stock-name small {
  display: block;
  margin-top: 3px;
}
.stock-name small i {
  font-style: normal;
  margin: 0 3px;
}
.preview-quote {
  gap: 6px;
  flex-wrap: wrap;
}
.price-line {
  align-items: baseline;
  gap: 9px;
  line-height: 1.25;
}
.price-line strong {
  font-size: 25px;
  font-weight: 645;
  letter-spacing: -0.8px;
}
.price-line span {
  font-weight: 600;
  font-size: 13px;
}
.chart-time {
  gap: 2px;
}
.chart-time button {
  padding: 4px 7px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 500;
  line-height: 16px;
  color: var(--sub);
  white-space: nowrap;
}
.chart-time button.on {
  background: var(--brand-bg);
  color: var(--brand);
  font-weight: 620;
}
.chart-time button:hover {
  color: var(--brand);
}
.preview-graph {
  flex: 1;
  min-height: 120px;
  margin-bottom: 4px;
}
.placeholder {
  display: grid;
  place-items: center;
  color: var(--muted);
}
.levels {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 13px 16px;
  background: var(--flat);
  border-radius: 10px;
  border: 1px solid var(--line);
}
.levels b {
  display: block;
  font-size: 14px;
  margin-top: 3px;
  letter-spacing: -0.2px;
  white-space: nowrap;
}
.levels small {
  display: block;
  white-space: nowrap;
}
.levels > div:nth-child(n + 2) {
  text-align: right;
}
.thesis h4 {
  font-size: 13px;
}
.thesis p {
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--sub);
  margin: 5px 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.review-line {
  font-size: 12px;
  gap: 5px;
  color: var(--brand);
}
.review-line .lucide {
  width: 14px;
  height: 14px;
}
.review-line:hover {
  text-decoration: underline;
}
.preview-actions {
  display: flex;
  gap: 10px;
  margin-top: 1px;
}
.preview-actions .btn {
  flex: 1;
}
.preview-actions .primary {
  flex: 1.45;
}
@media (max-width: 1360px) {
  .plan-preview {
    gap: 12px;
    padding: 18px;
  }
  .levels {
    padding: 12px;
  }
  .levels b {
    font-size: 13px;
  }
  .chart-time button {
    padding-inline: 5px;
  }
  .preview-actions .btn {
    padding-inline: 10px;
  }
}
@media (max-width: 1150px) {
  .price-line strong {
    font-size: 23px;
  }
  .chart-time button {
    padding-inline: 4px;
  }
  .levels b {
    font-size: 12px;
  }
  .levels small {
    font-size: 11px;
  }
  .plan-preview {
    padding: 16px;
  }
  .preview-actions .btn {
    padding-inline: 7px;
  }
}
@media (max-width: 900px) {
  .preview-graph {
    min-height: 153px;
  }
  .levels b {
    font-size: 15px;
  }
  .levels small {
    font-size: 12px;
  }
  .levels {
    justify-content: space-around;
  }
}
</style>
