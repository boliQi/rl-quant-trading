<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { horizon } from '../state'
import { num, pct } from '../format'
import { scopeNames, type Results, type Scope } from '../sorting'
const props = defineProps<{ report: Results }>()
const scope = ref<Scope>('full')
const cases = computed(() => Object.keys(scopeNames) as Scope[])
const at = (k: Scope) => props.report.scopes[k]?.exitReview?.[horizon.value]
watch(
  [() => props.report, horizon],
  () => {
    if (!at(scope.value)) scope.value = cases.value.find((k) => at(k)) ?? 'full'
  },
  { immediate: true },
)
const focus = computed(() => at(scope.value))
const ev = computed(() => focus.value?.events)
const percent = (count: number, total: number) => (total ? pct(count / total, 1, false, false) : '—')
const points = (a: number) => num(a * 100, 2, true) + ' 个百分点'
const table = computed(() => {
  const r = focus.value
  if (!r) return []
  return [
    { label: '加压年化中位', a: r.before, b: r.after },
    { label: '最深常规回撤', a: r.baseDrawdown, b: r.drawdown },
    { label: '未售归零年化', a: r.baseHard, b: r.hard },
  ]
})
</script>

<template>
  <section class="exit-study" aria-label="提前退出检验">
    <div class="hint caution" v-if="!focus || !ev">上次检验没有记录失效线。可在本机重算排序对照。</div>
    <template v-else>
      <p>
        只在收盘跌破时触发，最早下一个开盘尝试卖出。两组都按开盘区间决定是否买入，卖出后现金留到下轮。每次往返按
        {{ report.cost }} 基点并额外加压 {{ report.extra }} 基点。
      </p>
      <div class="exit-scopes" role="group" aria-label="失效线对照范围">
        <button v-for="k in cases" :key="k" :aria-pressed="k === scope" :disabled="!at(k)" @click="scope = k">
          <span>{{ scopeNames[k] }}</span>
          <template v-if="at(k)">
            <strong>{{ points(at(k)!.edge) }}</strong>
            <small>加压后 {{ at(k)!.better }} / {{ at(k)!.n }} 组胜到期退出</small>
          </template>
          <small v-else>缺少记录</small>
        </button>
      </div>
      <p class="explain">
        上方为逐起点年化差的中位数。正值代表提前退出占优。起点相互重叠，不能按独立胜率理解。
      </p>
      <div class="exit-detail">
        <section>
          <header>{{ scopeNames[scope] }} · 收益与回撤</header>
          <div class="row header-row">
            <span>比较项</span>
            <span>到期退出</span>
            <span>提前退出</span>
          </div>
          <div class="row" v-for="line in table" :key="line.label">
            <span>{{ line.label }}</span>
            <b>{{ pct(line.a) }}</b>
            <b>{{ pct(line.b) }}</b>
          </div>
          <p>
            提前退出有 {{ focus.beats }} / {{ focus.n }} 组超过持有指数。同期指数年化中位
            {{ pct(focus.hold) }}。未售归零按加压后仍被占用的期末持仓价值为零计算。
          </p>
        </section>
        <section>
          <header>跌破后发生了什么</header>
          <div class="events">
            <div>
              <b>{{ num(ev.broken, 0) }}</b>
              <small>收盘跌破</small>
            </div>
            <div>
              <b>{{ num(ev.sold, 0) }}</b>
              <small>提前退出</small>
            </div>
            <div>
              <b>{{ percent(ev.below, ev.sold) }}</b>
              <small>退出价低于线</small>
            </div>
          </div>
          <p>
            合计 {{ num(ev.entries, 0) }} 笔入场。触发后首次开盘受阻
            {{ num(ev.blocked, 0) }} 笔。到期前未能按开盘价卖出的，继续按原到期规则处理。
          </p>
          <template v-if="ev.paired">
            <div class="paired" aria-hidden="true">
              <i :style="{ width: (ev.avoided / ev.paired) * 100 + '%' }" />
              <i :style="{ width: (ev.recovered / ev.paired) * 100 + '%' }" />
            </div>
            <div class="legend">
              <span>退出价更高 {{ percent(ev.avoided, ev.paired) }}</span>
              <span>到期价更高 {{ percent(ev.recovered, ev.paired) }}</span>
            </div>
            <p>
              提前退出且到期收盘可成交的 {{ num(ev.paired, 0) }} 笔中，{{ num(ev.recovered, 0) }}
              笔后续回升。灰色表示同价。
            </p>
          </template>
        </section>
      </div>
      <p class="hint caution" v-if="scope === 'wide' || focus.minCycles < 12">
        {{ scope === 'wide' ? '按当前股票池回看，存在幸存者偏差。' : '' }}每个起点最少
        {{ focus.minCycles }} 轮，短区间年化波动较大。
      </p>
      <p class="explain">
        截至 {{ report.scopes[scope]?.asOf }}。复用模型融合前五，资金等额预留，失效线按开盘区间下沿再减
        {{ horizon === '5' ? '1.25' : '2' }} 倍 ATR。
        连续复权近似，未模拟个人持仓、交易单位与后续选股调整。此结果不改变计划或触发交易。
      </p>
    </template>
  </section>
</template>

<style scoped>
.exit-study {
  container-type: inline-size;
  display: grid;
  gap: 14px;
  line-height: 1.65;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  margin-top: 18px;
}
.exit-study p {
  margin: 0;
  color: var(--sub);
}
.exit-scopes,
.events {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.exit-scopes button {
  border-radius: 12px;
  border: 1px solid var(--edge);
  text-align: left;
  padding: 14px 16px;
}
.exit-scopes button[aria-pressed='true'] {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
  color: var(--brand-strong);
}
.exit-scopes button:enabled:hover {
  border-color: var(--brand);
}
.exit-scopes strong {
  display: block;
  font-size: 20px;
  line-height: 1.45;
  margin: 4px 0;
}
.exit-scopes span {
  font-weight: 600;
}
.explain,
.exit-detail p,
.legend {
  font-size: 12px;
}
.exit-detail {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.exit-detail section {
  padding: 16px;
  border-radius: 12px;
  background: var(--soft);
  min-width: 0;
}
.exit-detail header {
  font-size: 14px;
  font-weight: 650;
  color: var(--ink);
  margin-bottom: 12px;
}
.row {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 4px;
  padding: 10px 0;
  border-bottom: 1px solid var(--edge);
  text-align: right;
}
.row span:first-child {
  text-align: left;
}
.row b {
  overflow-wrap: anywhere;
}
.header-row {
  font-size: 12px;
  color: var(--sub);
  padding-top: 0;
}
.events {
  gap: 5px;
}
.events b,
.events small {
  display: block;
}
.events b {
  font-size: 18px;
  line-height: 1.4;
  color: var(--ink);
}
.exit-detail p {
  margin-top: 10px;
}
.paired {
  display: flex;
  background: var(--edge);
  border-radius: 4px;
  overflow: hidden;
  height: 7px;
  margin: 14px 0 5px;
}
.paired i:first-child {
  background: var(--brand);
}
.paired i:last-child {
  background: var(--gold);
}
.legend {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  color: var(--brand);
}
.legend span:last-child {
  color: var(--gold);
}
@container (max-width:735px) {
  .exit-detail {
    grid-template-columns: 1fr;
  }
  .exit-scopes button {
    padding: 10px;
  }
  .exit-scopes strong {
    font-size: 16px;
  }
}
@container (max-width:520px) {
  .exit-scopes {
    grid-template-columns: 1fr;
    gap: 6px;
  }
  .exit-scopes button {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: center;
    gap: 0 8px;
    padding: 9px 12px;
  }
  .exit-scopes strong {
    margin: 0;
    text-align: right;
    font-size: 14px;
  }
  .exit-scopes small {
    grid-column: span 2;
  }
  .exit-detail section {
    padding: 12px;
  }
  .row {
    font-size: 12px;
  }
  .events b {
    font-size: 16px;
  }
}
@container (max-width:300px) {
  .row {
    grid-template-columns: minmax(76px, 1.2fr) 1fr 1fr;
  }
  .events small {
    font-size: 11px;
  }
  .exit-detail section {
    padding: 9px;
  }
  .row b {
    font-size: 11px;
  }
}
</style>
