<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronDown } from '@lucide/vue'
import { num } from '../format'
import { gateMetric, reasonCounts } from '../eligibility'
import type { MarketData, Stock } from '../types'

const props = defineProps<{ rows: Stock[]; data: MarketData; reason: string }>()
defineEmits<{ select: [reason: string] }>()
const open = ref(false)
const breakdown = computed(() => reasonCounts(props.rows))
const total = computed(() => breakdown.value.reduce((sum, [_, n]) => sum + n, 0))
const visible = computed(() => {
  const items = breakdown.value
  if (open.value || items.length <= 4) return items
  const found = items.findIndex(([r]) => r === props.reason)
  return found < 4 ? items.slice(0, 4) : [...items.slice(0, 3), items[found]]
})
const gate = computed(() => gateMetric(props.reason, props.data))
</script>
<template>
  <section v-if="total || reason" class="exclusions" aria-label="未评分分布">
    <div class="between wrap">
      <span>
        当前条件下有
        <b>{{ num(total, 0) }}</b>
        只未评分，按首个未通过条件分组
      </span>
      <button v-if="breakdown.length > 4" class="link" :aria-expanded="open" @click="open = !open">
        {{ open ? '收起分类' : '全部 ' + breakdown.length + ' 类' }}
        <ChevronDown />
      </button>
    </div>
    <div class="breakdown">
      <button
        v-for="[key, n] of visible"
        :key="key"
        :aria-pressed="key === reason"
        @click="$emit('select', key === reason ? '' : key)"
      >
        <span>{{ key }}</span>
        <b>{{ num(n, 0) }}</b>
        <i><em :style="{ width: (100 * n) / breakdown[0][1] + '%' }"></em></i>
      </button>
    </div>
    <div v-if="reason" class="between wrap explanation">
      <span v-if="gate">
        {{ gate.name }}门槛
        <b>{{ gate.threshold }}</b>
        。差距按缺口占门槛的比例计算，其他条件仍需核对。
      </span>
      <span v-else>当前分类 · {{ reason }}</span>
      <button class="link" @click="$emit('select', '')">不限原因</button>
    </div>
  </section>
</template>
<style scoped>
.exclusions {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--edge);
  container-type: inline-size;
}
.exclusions .link {
  font-size: 12px;
}
.link svg {
  height: 14px;
  width: 14px;
}
.link[aria-expanded='true'] svg {
  transform: rotate(180deg);
}
.exclusions b {
  color: var(--ink);
  font-weight: 590;
  font-variant-numeric: tabular-nums;
}
.breakdown {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 8px;
}
.breakdown button {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.5;
  text-align: left;
  color: var(--text);
  border: 1px solid var(--edge);
  background: var(--surface);
  border-radius: 6px;
}
.breakdown i {
  grid-column: 1/-1;
  display: block;
  overflow: hidden;
  height: 4px;
  border-radius: 2px;
  background: var(--line);
}
.breakdown em {
  display: block;
  background: var(--blue);
  height: 100%;
  border-radius: 2px;
  min-width: 2px;
  opacity: 0.78;
}
.breakdown button:is(:hover, [aria-pressed='true']) {
  color: var(--brand);
  border-color: var(--brand-edge);
  background: var(--brand-bg);
}
.breakdown button[aria-pressed='true'] em {
  background: var(--brand);
  opacity: 1;
}
.explanation {
  margin-top: 10px;
  gap: 4px;
}
@container (max-width: 870px) {
  .breakdown {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width: 415px) {
  .breakdown {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .breakdown button {
    padding: 5px 8px;
    gap: 3px;
  }
  .breakdown i {
    height: 3px;
  }
}
</style>
