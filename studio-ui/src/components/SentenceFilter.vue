<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { ArrowRight, TextSearch, X } from '@lucide/vue'
import { flags, names, type Conditions } from '../conditions'
import { currencies, num } from '../format'
import type { Market } from '../types'

const props = defineProps<{
  rule: Conditions
  expanded: boolean
  market: Market
  before: number
  trail: { label: string; remaining: number }[]
}>()
const value = defineModel<string>({ required: true })
const emit = defineEmits<{ expand: [] }>()
const field = ref<HTMLInputElement>()
const examples = [
  ['短期与量价', '短期分 ≥ 70，5日跑赢指数，有新闻'],
  ['中长期与财报', '长期分 ≥ 70，营收同比 > 0，净利同比 > 0'],
  ['估值与盈利', '市盈率 < 25，ROE ≥ 10%，市值 ≥ 50亿'],
  ['公告与走势', '有公告，近20日涨幅 > 0，站上60日线'],
]
function remove(i: number) {
  value.value = props.rule.clauses
    .filter((_, k) => k !== i)
    .map((s) => s.raw)
    .join('，')
}
function example(text: string) {
  value.value = text
  nextTick(() => field.value?.focus())
}
watch(
  () => props.expanded,
  (on) => {
    if (on) nextTick(() => field.value?.focus())
  },
  { immediate: true },
)
</script>
<template>
  <section class="sentence" aria-label="本机条件选股">
    <template v-if="expanded">
      <div class="sentence-input">
        <TextSearch />
        <input
          ref="field"
          type="text"
          aria-label="选股条件句"
          :aria-invalid="!!rule.error"
          :value="value"
          @input="value = ($event.target as HTMLInputElement).value.replace(/　/g, ' ')"
          placeholder="长期分 ≥ 70，近20日涨幅 > 0，有新闻"
        />
        <span>{{ currencies[market] }}</span>
        <button v-if="value" @click="example('')" aria-label="清空条件句"><X /></button>
      </div>
      <div class="examples">
        <span>试一试</span>
        <button v-for="[label, sample] in examples" :key="sample" @click="example(sample)" :title="sample">
          {{ label }}
        </button>
        <details>
          <summary>支持的条件</summary>
          <div>
            <p>
              与当前范围和其他筛选条件取交集。逗号或「且」表示同时满足，最多 8
              项。只解析下列条件，全部在本机执行。
            </p>
            <p>
              <b>数值</b>
              {{ names.join('、') }}。支持 &gt;、≥、&lt;、≤、=
              或「高于」「不低于」等写法。市值和成交额需写单位，如 30 亿。未写 %
              的涨幅、同比和波动等按百分数理解，回撤按幅度正数填写。市盈率只比较正值。
            </p>
            <p>
              <b>事件和形态</b>
              {{ flags.join('、') }}。财报含业绩相关会议，未来日程可选 1 至 90 个自然日，也支持除权除息{{
                market === 'cn' ? '和解禁' : ''
              }}。新闻与公告仅指本期已收录的线索，量能倍数以收盘数据估算。
            </p>
            <p>
              所需指标缺失时不入选。股价、成交额和市值按 {{ currencies[market] }} 计。示例只演示筛选方式。
            </p>
          </div>
        </details>
      </div>
    </template>
    <div v-else class="between wrap">
      <button class="link" @click="emit('expand')">编辑条件句</button>
      <button class="link" @click="value = ''">清空条件句</button>
    </div>
    <p v-if="rule.error" role="alert" class="warn">{{ rule.error }}。请修正后查看结果。</p>
    <div v-else-if="trail.length" class="path" role="status" aria-live="polite">
      <span>筛选前 {{ num(before, 0) }} 只</span>
      <template v-for="(step, i) in trail" :key="i">
        <ArrowRight />
        <button @click="remove(i)" :aria-label="'移除条件 ' + step.label">
          <span>{{ step.label }}</span>
          <b>{{ num(step.remaining, 0) }} 只</b>
          <X />
        </button>
      </template>
    </div>
    <small v-else>用逗号分隔条件，与当前范围取交集。仅在本机筛选，无需联网。</small>
  </section>
</template>
<style scoped>
.sentence {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  border-top: 1px solid var(--line);
  padding-top: 14px;
  margin-top: 12px;
  gap: 11px;
  color: var(--sub);
  font-size: 12px;
}
.sentence-input,
.path,
.examples,
.path button,
.sentence-input button {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sentence svg {
  height: 15px;
  width: 15px;
  flex: none;
}
.sentence-input {
  border: 1px solid var(--edge);
  border-radius: 8px;
  background: var(--flat);
  padding: 0 10px;
}
.sentence-input > svg {
  color: var(--brand);
  width: 18px;
  height: 18px;
}
.sentence-input:focus-within {
  border-color: var(--brand);
  box-shadow: 0 0 0 2px var(--brand-bg);
}
.sentence-input input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: 0;
  box-shadow: none;
  color: var(--ink);
  background: transparent;
  font-size: 14px;
  line-height: 1.45;
  height: 40px;
  padding: 0;
}
.sentence-input button {
  padding: 4px;
  color: var(--sub);
}
.examples,
.path {
  flex-wrap: wrap;
}
.sentence button {
  font-size: 12px;
}
.examples button {
  padding: 2px 9px;
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 6px;
  line-height: 1.6;
  color: var(--text);
}
.examples button:hover,
.path button:hover {
  color: var(--brand);
  border-color: var(--brand-edge);
}
.examples details {
  margin-left: auto;
}
.examples details[open] {
  flex-basis: 100%;
  min-width: 0;
}
.examples summary {
  cursor: pointer;
  color: var(--brand);
  width: fit-content;
}
.examples details div {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--flat);
  border-radius: 6px;
  line-height: 1.75;
}
.sentence p {
  font-size: 12px;
  margin: 4px 0;
  overflow-wrap: anywhere;
}
.path > svg {
  width: 12px;
}
.path button {
  background: var(--brand-faint);
  border: 1px solid var(--brand-bg);
  color: var(--brand);
  border-radius: 6px;
  padding: 4px 8px;
  max-width: 100%;
  text-align: left;
}
.path button b {
  font-weight: 620;
  white-space: nowrap;
}
.path button span {
  overflow-wrap: anywhere;
}
.path button svg {
  width: 13px;
}
</style>
