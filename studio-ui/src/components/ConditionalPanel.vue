<script setup lang="ts">
import { computed, ref } from 'vue'
import { CircleHelp, ChevronDown, Scale, TriangleAlert } from '@lucide/vue'
import { names, pct, num } from '../format'
import type { Study } from '../types'
const props = defineProps<{ study: Study }>()
const trial = computed(() => props.study.conditional!)
const expanded = ref(false)
const finding = computed(() => {
  const sample = trial.value
  if (!sample.interval) return '完整开仓批次有限'
  if (sample.interval.hi < 0) return '历史区间低于基准'
  if (sample.interval.lo > 0) return '历史区间高于基准'
  return '历史区间跨零，优势未确定'
})
</script>
<template>
  <section class="card conditional">
    <header class="card-heading between wrap">
      <h2 class="title-icon">
        <Scale />
        按开盘条件检验
      </h2>
      <span class="pill" :class="{ caution: !trial.interval || trial.interval.lo <= 0 }">{{ finding }}</span>
    </header>
    <p>
      2025 年起的首组不重叠周期 · {{ names[study.selected] }} 取前
      {{ study.picks }}
      只等额分配。仅当次日开盘落在波动区间时纳入，未触发的部分保留现金。基准按相同日期和投入比例计算。
    </p>
    <div class="summary-row">
      <div>
        <small>有触发 / 总期数</small>
        <b>{{ trial.active }} / {{ trial.count }}</b>
      </div>
      <div>
        <small>平均投入比例</small>
        <b>{{ pct(trial.fill, 1, false, false) }}</b>
      </div>
      <div>
        <small>累计净回报</small>
        <b>{{ pct(trial.table[0].net) }}</b>
      </div>
      <div>
        <small>同投入基准累计</small>
        <b>{{ pct(trial.index) }}</b>
      </div>
      <div>
        <small>平均单期超额</small>
        <b>{{ pct(trial.extra, 3) }}</b>
      </div>
      <div>
        <small>剔除最佳一期后</small>
        <b>{{ pct(trial.withoutBest, 3) }}</b>
      </div>
    </div>
    <div class="hint">
      <CircleHelp />
      <div v-if="trial.interval">
        平均单期超额的 90% 重抽样区间为
        <b>{{ pct(trial.interval.lo, 3) }} 至 {{ pct(trial.interval.hi, 3) }}</b>
        。每块 {{ trial.interval.block }} 个连续周期，重抽
        {{ num(trial.interval.draws, 0) }} 次。区间只体现本段历史内的抽样波动。
      </div>
      <div v-else>
        至少需要 {{ trial.minimum }} 个发生过模拟开仓的不重叠周期，才展示平均单期超额的重抽样区间。目前只有
        {{ trial.active }} 期。
      </div>
    </div>
    <div class="hint caution" v-if="trial.blocked">
      <TriangleAlert />
      {{ trial.positions }} 个模拟持仓中，有
      {{ trial.blocked }} 个到期时缺少可靠成交条件。使用可用收盘价估值，实际退出可能更晚。
    </div>
    <button class="between expand" @click="expanded = !expanded" :aria-expanded="expanded">
      <span>交易成本变化会怎样影响结果</span>
      <ChevronDown :class="{ turn: expanded }" />
    </button>
    <div v-if="expanded">
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>每次往返成本</th>
              <th>净回报</th>
              <th>平均单期超额</th>
              <th>胜过基准的期数</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in trial.table" :key="r.add">
              <td>{{ study.costBps + r.add }} 个基点{{ r.add ? '' : ' · 默认' }}</td>
              <td>{{ pct(r.net) }}</td>
              <td>{{ pct(r.average, 3) }}</td>
              <td>{{ r.positive }} / {{ trial.count }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        单期最差净回报 {{ pct(trial.worst) }}。剔除最佳一期时，去掉信号日为
        {{ trial.bestSignal }} 的最高超额周期，再计算各期超额的算术平均。同期指数未计跟踪成本。
      </p>
    </div>
    <footer>
      只衡量量价排序和开盘区间的组合效果。未加入今日财报、公告、行业和个人预算，仍受当前股票池与历史缺价影响。
    </footer>
  </section>
</template>
<style scoped>
.conditional {
  overflow: hidden;
}
p,
footer {
  font-size: 13px;
  line-height: 1.75;
  color: var(--sub);
  margin: 0 21px 15px;
}
.conditional .hint {
  margin: 10px 21px 14px;
}
.summary-row {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  padding: 5px 21px 13px;
}
.summary-row b {
  display: block;
  font-size: clamp(16px, 1.45vw, 23px);
  font-weight: 580;
  color: var(--ink);
}
.expand {
  border-top: 1px solid var(--line);
  padding: 14px 21px;
  width: 100%;
  font-weight: 550;
  color: var(--brand);
}
.expand:hover {
  background: var(--flat);
}
.turn {
  transform: rotate(180deg);
}
table {
  margin-bottom: 14px;
}
footer {
  font-size: 12px;
}
@media (max-width: 1220px) {
  .summary-row {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (max-width: 600px) {
  .summary-row {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
