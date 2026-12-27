<script setup lang="ts">
import { computed } from 'vue'
import { screens, describePatterns } from '../patterns'
import type { Stock } from '../types'
import { num } from '../format'

const props = defineProps<{ rows: Stock[]; expanded: boolean; shortSession?: boolean }>()
const value = defineModel<string>('value', { required: true })
const any = defineModel<boolean>('any', { required: true })
defineEmits<{ expand: [] }>()
const selected = computed(() => value.value.split(',').filter(Boolean))
const summary = computed(() => {
  let evaluated = 0
  const groups: Record<string, number> = {}
  for (const s of props.rows) {
    if (!s.patterns) continue
    evaluated++
    for (const k of s.patterns) groups[k] = (groups[k] || 0) + 1
  }
  return { evaluated, groups }
})
function toggle(k: string) {
  const all = new Set(selected.value)
  if (!all.delete(k)) all.add(k)
  value.value = [...all].sort().join(',')
}
function reset() {
  value.value = ''
  any.value = false
}
</script>
<template>
  <section class="screen-patterns" aria-label="技术条件">
    <div class="line">
      <template v-if="expanded">
        <div role="group" aria-label="条件关系" class="choice">
          <button :aria-pressed="!any" @click="any = false">全部满足</button>
          <button :aria-pressed="any" @click="any = true">满足任一</button>
        </div>
        <span>已检查 {{ num(summary.evaluated, 0) }} 只 · 各条件分别计数</span>
      </template>
      <button v-else class="link" @click="$emit('expand')">
        技术选股 · {{ any ? '任一' : '全部' }}满足 · {{ describePatterns(selected) }}
      </button>
      <button v-if="value" class="link" @click="reset">清除技术条件</button>
      <span class="warn" v-if="shortSession">当日提前收市，不比较全天成交量</span>
    </div>
    <template v-if="expanded">
      <div class="conditions">
        <div v-for="g in screens" :key="g.group" class="set">
          <strong>{{ g.group }}</strong>
          <button
            v-for="[k, t] in g.items"
            :key="k"
            :aria-label="t"
            :aria-pressed="selected.includes(k)"
            :disabled="shortSession && k.startsWith('v') && !selected.includes(k)"
            @click="toggle(k)"
          >
            <span>{{ t }}</span>
            <b>{{ shortSession && k.startsWith('v') ? '—' : num(summary.groups[k] || 0, 0) }}</b>
          </button>
        </div>
      </div>
      <details>
        <summary>条件口径与数据缺口</summary>
        <p>
          按同一市场收盘后的复权日线筛选，技术条件仅供观察，不改变评分和模拟额度。每项独立计算，所需区间缺任一天成交就不命中。切换到「有效成交」可纳入未评分股票。
        </p>
        <p>
          多头排列为收盘价 &gt; 5 日线 &gt; 20 日线 &gt; 60
          日线，空头相反。新高或新低指收盘严格高于或低于此前指定天数内的全部收盘价。距均线为收盘价相对均线的偏离幅度。
        </p>
        <p>
          量能倍数用当日股数除以前 20
          个全日交易日的平均股数，跳过日历已标出的提前收市日。连涨跌以收盘涨跌计，负值为连跌，最多列 63
          日。跑赢指数按相同两日收盘对照。振幅按当日高低差除以前收计算。
        </p>
      </details>
    </template>
  </section>
</template>
<style scoped>
.screen-patterns {
  padding: 10px 19px;
  background: var(--flat);
  border-block: 1px solid var(--edge);
  font-size: 12px;
  color: var(--sub);
}
.line,
.choice,
.set,
.set button {
  display: flex;
  align-items: center;
}
.line {
  flex-wrap: wrap;
  gap: 10px;
}
.choice {
  border: 1px solid var(--edge);
  background: var(--surface);
  padding: 2px;
  border-radius: 6px;
}
.choice button {
  border-radius: 4px;
  padding: 4px 8px;
}
.choice [aria-pressed='true'] {
  background: var(--brand);
  color: white;
}
.conditions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 18px;
  padding-top: 9px;
}
.set {
  display: grid;
  grid-template-columns: 32px repeat(4, minmax(0, 1fr));
  gap: 5px;
}
.set button {
  background: var(--surface);
  border: 1px solid var(--edge);
  padding: 5px 7px;
  gap: 5px;
  justify-content: space-between;
  border-radius: 5px;
  min-width: 0;
  line-height: 1.35;
  text-align: left;
  color: var(--text);
}
.set b {
  color: var(--sub);
  font-weight: 550;
  font-size: 11px;
}
.set button:hover,
.set [aria-pressed='true'] {
  color: var(--brand);
  background: var(--brand-bg);
  border-color: var(--brand);
}
.set [aria-pressed='true'] b {
  color: var(--brand);
}
summary {
  margin-top: 8px;
  cursor: pointer;
}
p {
  margin-top: 6px;
  line-height: 1.7;
}
@media (max-width: 1550px) {
  .conditions {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 850px) {
  .set {
    grid-template-columns: 30px repeat(2, minmax(0, 1fr));
  }
  .set strong {
    grid-row: span 2;
  }
}
@media (max-width: 500px) {
  .screen-patterns {
    padding: 10px;
  }
  .set {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .set strong {
    grid-row: auto;
    grid-column: 1/-1;
  }
  .set button {
    font-size: 11px;
  }
}
</style>
