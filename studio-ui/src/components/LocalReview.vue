<script setup lang="ts">
import { computed, ref, shallowRef, watch, onUnmounted } from 'vue'
import { Cpu, LoaderCircle, ShieldCheck, ExternalLink, CircleHelp, Square, ChevronRight } from '@lucide/vue'
import { api } from '../api'
import { dt, safeLink, num } from '../format'
import { horizon, message } from '../state'
import type { Detail, AnalystReview } from '../types'

const props = defineProps<{ detail: Detail }>()
const cycle = ref(Number(horizon.value)),
  response = shallowRef<AnalystReview>()
const picked = ref('')
const recommended = computed(() => response.value?.result)
const result = computed(
  () => response.value?.checks.find((v) => v.topic === picked.value) || recommended.value,
)
const item = computed(() => response.value?.case)
const pending = ref(false),
  issue = ref(''),
  show = ref(false)
const visible = computed(() => {
  const rows = item.value?.evidence || []
  const refs = result.value?.refs || []
  return show.value ? rows : rows.filter((row) => refs.includes(row.id))
})
let timer: number | undefined, latest: AbortController | undefined
function dispose() {
  window.clearTimeout(timer)
  latest?.abort()
}
async function check(action?: 'start' | 'cancel') {
  dispose()
  if (action === 'start') {
    picked.value = ''
    show.value = false
  }
  const ac = new AbortController()
  latest = ac
  const data = props.detail
  pending.value = !!action
  issue.value = ''
  try {
    const outcome = await api.review(data.market, data.facts.symbol, cycle.value, data.id, ac.signal, action)
    if (ac.signal.aborted) return
    if (
      outcome.version !== data.id ||
      outcome.case.symbol !== data.facts.symbol ||
      outcome.case.market !== data.market ||
      outcome.case.h !== cycle.value
    )
      throw Error('请重新打开个股复核')
    response.value = outcome
    if (outcome.busy && !outcome.result) timer = window.setTimeout(() => check(), 1500)
  } catch (e) {
    if (!ac.signal.aborted) issue.value = message(e)
  } finally {
    if (!ac.signal.aborted) pending.value = false
  }
}
watch(
  [() => props.detail, cycle],
  () => {
    show.value = false
    picked.value = ''
    response.value = undefined
    check()
  },
  { immediate: true },
)
onUnmounted(dispose)
</script>
<template>
  <section class="review" aria-label="本机模型复核">
    <div class="review-top between wrap">
      <h4 class="rows">
        <Cpu />
        本机模型复核
        <small v-if="response">{{ response.model }}</small>
      </h4>
      <div class="switch">
        <button v-for="h in [5, 63]" :key="h" :aria-pressed="cycle === h" @click="cycle = h">
          {{ h === 5 ? '短期 5 日' : '长期 63 日' }}
        </button>
      </div>
    </div>
    <div class="hint caution" v-if="issue">
      {{ issue }}
      <button class="link" @click="check()">重试</button>
    </div>
    <template v-else-if="response && item">
      <div class="rules">
        <div class="rows">
          <ShieldCheck />
          <b>{{ item.gate }}</b>
          <span>量化分 {{ num(item.score, 1) }}</span>
          <small>行情截至 {{ item.asOf }}</small>
        </div>
        <div v-if="item.flags.length" class="risk">{{ item.flags.join(' · ') }}</div>
        <div v-if="item.gaps.length" class="gap">{{ item.gaps.join(' · ') }}</div>
        <div class="rows wrap" v-if="item.metrics?.relative != null || item.metrics?.growthGap != null">
          <span v-if="item.metrics.relative != null">
            近 {{ cycle }} 日相对指数 {{ num(item.metrics.relative, 2, true) }} 个百分点
          </span>
          <span v-if="item.metrics.growthGap != null">
            净利与营收增速差 {{ num(item.metrics.growthGap, 2, true) }} 个百分点
          </span>
        </div>
      </div>
      <template v-if="!recommended">
        <div v-if="response.running" class="working rows">
          <LoaderCircle class="spin" />
          正在本机逐项比对来源，关闭面板后可回来查看。
          <button class="link" @click="check('cancel')" :disabled="pending">
            <Square />
            取消
          </button>
        </div>
        <div v-else-if="!response.device" class="hint">
          未检测到本机模型。仍可手动选择复核问题并查看对应材料，安装说明见项目文档。
        </div>
        <div v-else-if="!response.ready" class="hint">可交叉核对的材料不足两条，本期无法进行模型复核。</div>
        <template v-else>
          <div v-if="response.error" class="hint caution">{{ response.error }}</div>
          <div class="start between wrap">
            <div>由本机模型根据本期资料挑选优先核实的问题。</div>
            <button :disabled="pending || response.busy" class="btn primary sm" @click="check('start')">
              <CircleHelp />
              {{ response.busy ? '模型正在使用中' : '选择复核重点' }}
            </button>
          </div>
        </template>
      </template>
      <label v-if="response.checks?.length && !response.running" class="choose-check">
        <span>复核问题</span>
        <select v-model="picked" aria-label="切换复核问题" @change="show = false">
          <option value="">{{ recommended ? '模型优先 · ' + recommended.focus : '手动查看其他问题' }}</option>
          <option
            v-for="opt in response.checks.filter((v) => v.topic !== recommended?.topic)"
            :key="opt.topic"
            :value="opt.topic"
          >
            {{ opt.refs.join(' / ') }} · {{ opt.question }}
          </option>
        </select>
      </label>
      <template v-if="result">
        <div class="local-question">
          <span>{{ picked ? '手动查看' : '模型优先' }} · {{ result.focus }}</span>
          {{ result.question }}
        </div>
        <div
          v-if="result.observation && !['relative', 'earnings'].includes(result.topic)"
          class="observation"
        >
          {{ result.observation }}
        </div>
        <div class="caveat">问题及数字由本机规则生成，材料间的联系仍需核实。</div>
      </template>
      <div class="source" v-for="e in visible" :key="e.id">
        <b :class="{ tagged: result?.refs.includes(e.id) }">{{ e.id }}</b>
        <div>
          <p>{{ e.text }}</p>
          <small>
            {{ e.kind }} · {{ e.day }}
            <span v-if="e.kind === '财报'">报告期</span>
            ·
            <a v-if="safeLink(e.url)" :href="safeLink(e.url)" target="_blank" rel="noreferrer noopener">
              {{ e.source }}
              <ExternalLink />
            </a>
            <span v-else>{{ e.source }}</span>
          </small>
        </div>
      </div>
      <div v-for="note in result?.warnings" :key="note" class="chronology">{{ note }}</div>
      <div v-if="result" class="next">
        <b>核查方法</b>
        {{ result.check }}
      </div>
      <div class="between wrap review-bottom">
        <button class="link" :aria-expanded="show" @click="show = !show">
          {{ show ? '收起材料' : '全部材料 · ' + item.evidence.length }}
          <ChevronRight />
        </button>
        <small>
          {{ recommended && !picked ? dt(recommended.generated) + ' 复核 · ' : '' }}仅在本机运行 ·
          不改评分和模拟仓位
        </small>
      </div>
    </template>
    <div v-else class="working rows">
      <LoaderCircle class="spin" />
      正在读取本期资料…
    </div>
  </section>
</template>
<style scoped>
.choose-check {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  color: var(--sub);
  font-size: 12px;
  margin: 12px 0;
}
.choose-check select {
  min-width: 0;
  width: 100%;
  text-overflow: ellipsis;
}
.observation {
  font-size: 13px;
  font-weight: 550;
  color: var(--ink);
  margin: 7px 0;
}
.review {
  margin: 15px 0 18px;
  padding: 15px 16px;
  border: 1px solid var(--brand-edge);
  border-radius: 10px;
  background: linear-gradient(155deg, var(--brand-faint), var(--surface) 55%);
  font-size: 13px;
}
h4 {
  margin: 0;
  font-size: 14px;
  color: var(--ink);
}
h4 svg,
.rules svg {
  color: var(--brand);
}
small,
.caveat,
.review-bottom button,
.working {
  font-size: 11.5px;
  color: var(--sub);
  font-weight: 450;
}
.review-top,
.review-bottom {
  gap: 8px;
}
.switch {
  display: flex;
  gap: 3px;
  padding: 3px;
  background: var(--soft);
  border-radius: 6px;
}
.switch button {
  font-size: 12px;
  padding: 4px 8px;
  border-radius: 4px;
}
.switch button[aria-pressed='true'] {
  font-weight: 640;
  background: var(--surface);
  box-shadow: var(--shadow);
  color: var(--brand);
}
.rules {
  margin: 12px 0;
  font-size: 12px;
  line-height: 1.7;
}
.rules .rows {
  flex-wrap: wrap;
}
.rules .rows span {
  margin-left: 6px;
}
.rules svg,
.working svg {
  width: 15px;
}
.risk,
.gap {
  color: var(--gold);
  padding-left: 23px;
}
.gap {
  color: var(--sub);
}
.start,
.working,
.hint {
  margin: 11px 0;
  gap: 8px;
  line-height: 1.6;
}
.start > div {
  color: var(--sub);
}
.working button {
  margin-left: auto;
  white-space: nowrap;
}
.local-question {
  border-top: 1px solid var(--line);
  padding-top: 12px;
  color: var(--ink);
  font-size: 15px;
  font-weight: 580;
  line-height: 1.8;
}
.local-question span,
.source b {
  display: inline-block;
  vertical-align: 1px;
  padding: 3px 6px;
  border-radius: 4px;
  color: var(--brand);
  background: var(--brand-bg);
  font-size: 11px;
  margin-right: 8px;
  line-height: 1.4;
}
.caveat {
  margin-bottom: 9px;
}
.source {
  display: flex;
  align-items: flex-start;
  padding: 7px 0;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.source b {
  background: var(--soft);
  color: var(--sub);
  margin-top: 1px;
}
.source b.tagged {
  background: var(--brand-bg);
  color: var(--brand);
}
.source p {
  margin: 0;
}
.source a {
  color: var(--brand);
  display: inline-flex;
  gap: 3px;
  align-items: center;
}
.chronology {
  font-size: 12px;
  color: var(--gold);
  padding: 6px 0;
  line-height: 1.6;
}
.source svg {
  width: 11px;
  height: 11px;
  vertical-align: -1px;
}
.next {
  padding: 9px 12px;
  margin: 6px 0 10px;
  color: var(--text);
  font-size: 12px;
  background: var(--flat);
  border-radius: 6px;
  line-height: 1.7;
}
.next b {
  margin-right: 8px;
}
.review-bottom {
  border-top: 1px solid var(--edge);
  padding-top: 9px;
  margin-top: 8px;
}
.review-bottom button {
  color: var(--brand);
}
.review-bottom svg {
  width: 13px;
}
.review-bottom button[aria-expanded='true'] svg {
  transform: rotate(90deg);
}
</style>
