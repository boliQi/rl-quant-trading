<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'
import { ArrowRight, Calculator, X } from '@lucide/vue'
import type { Plan, Horizon } from '../types'
import { num, pct, price, tone, horizonName } from '../format'
import { home, time, inspectSorting } from '../state'

const props = defineProps<{ plan: Plan }>()
const title = useId()
const dialog = ref<HTMLDialogElement>()
const input = ref('')
const extra = ref(false)
const shown = ref(false)
const data = computed(() => home.value?.markets[props.plan.market])
const precision = computed(() => (props.plan.market === 'hk' ? 3 : 2))
const levels = computed(() => props.plan.levels)
const opening = computed(() => {
  const text = input.value.trim()
  if (!(precision.value === 3 ? /^\d{1,10}(\.\d{0,3})?$/ : /^\d{1,10}(\.\d{0,2})?$/).test(text)) return null
  const value = Number(text)
  return value > 0 ? value : null
})
const presets = computed(
  () =>
    [
      ['下沿', levels.value.low],
      ['收盘价', props.plan.price],
      ['上沿', levels.value.high],
    ] as const,
)
const inside = computed(
  () => opening.value != null && opening.value >= levels.value.low && opening.value <= levels.value.high,
)
const cost = computed(() => props.plan.costBps + (extra.value ? 20 : 0))
const limit = computed(() => {
  const p = props.plan
  if (!data.value || data.value.stale || data.value.asOf !== p.asOf) return '行情待更新'
  if (data.value.coverage.provisional) return '收盘待核对'
  if (!data.value.clock.verified) return '交易日历待核实'
  const at = Date.parse(p.opening)
  if (!Number.isFinite(at) || at <= time.value.getTime()) return '已过首次开盘窗口'
  if (p.sizing.reason) return p.sizing.reason
  if (p.status === 'observe' || p.blockers.length || !(p.sizing.shares > 0))
    return p.blockers[0] || '计划仅供观察'
  return ''
})
const shares = computed(() => (inside.value && !limit.value ? props.plan.sizing.shares : 0))
const reserve = computed(() => (!opening.value ? 0 : opening.value * shares.value * (1 + cost.value / 10000)))
const isOutside = computed(() => !inside.value && opening.value != null)
const outcomes = computed(() => {
  const entry = opening.value
  if (!entry || !shares.value) return []
  const fee = (entry * cost.value) / 10000
  return [
    { label: '到失效线', value: levels.value.invalid },
    { label: '低于失效线 5%', value: Number((levels.value.invalid * 0.95).toFixed(precision.value)) },
    { label: '到上方复核线', value: levels.value.review },
  ].map(({ label, value }) => {
    const delta = value - entry - fee
    return { label, value, change: delta / entry, gain: delta * shares.value }
  })
})
const domain = computed(() => {
  const { low, high } = levels.value
  const pad = Math.max((high - low) * 0.65, props.plan.price * 0.015, 10 ** -precision.value)
  const step = 10 ** -precision.value
  return [
    Number(Math.max(step, low - pad).toFixed(precision.value)),
    Number((high + pad).toFixed(precision.value)),
  ]
})
function pos(value: number) {
  const [lo, hi] = domain.value
  return Math.max(0, Math.min(100, (100 * (value - lo)) / (hi - lo))) + '%'
}
function setOpening(n: number) {
  input.value = n.toFixed(precision.value)
}
function dismiss() {
  dialog.value?.close()
}
async function show() {
  setOpening(props.plan.price)
  extra.value = false
  shown.value = true
  await nextTick()
  dialog.value?.showModal()
}
function review() {
  const { market, horizon } = props.plan
  dismiss()
  inspectSorting(market, String(horizon) as Horizon, 'exit')
}
watch(
  [() => props.plan.market, () => props.plan.symbol, () => props.plan.horizon, () => data.value?.id],
  dismiss,
)
defineExpose({ show })
</script>

<template>
  <Teleport to="body">
    <dialog
      v-if="shown"
      class="open-test"
      ref="dialog"
      :aria-labelledby="title"
      @click.self="dismiss"
      @close="shown = false"
      @keydown.stop
    >
      <article>
        <header class="between">
          <div class="rows">
            <span class="flag"><Calculator /></span>
            <div>
              <h2 :id="title">开盘试算</h2>
              <p>
                {{ plan.name }} · {{ plan.symbol }} · {{ horizonName(plan.horizon) }} {{ plan.horizon }} 日
              </p>
            </div>
          </div>
          <button class="icon" aria-label="关闭试算" @click="dismiss"><X /></button>
        </header>
        <section class="entry">
          <label class="between">
            <b>假设开盘价 · {{ plan.currency }}</b>
            <input
              type="text"
              inputmode="decimal"
              aria-label="假设开盘价"
              autocomplete="off"
              spellcheck="false"
              :aria-invalid="!opening"
              autofocus
              v-model="input"
              @focus="($event.target as HTMLInputElement).select()"
            />
          </label>
          <div class="range-box">
            <div class="track">
              <i :style="{ left: pos(levels.low), right: 'calc(100% - ' + pos(levels.high) + ')' }" />
              <span v-if="opening" :style="{ left: pos(opening) }" :class="{ outside: isOutside }" />
              <input
                type="range"
                aria-label="调整开盘价"
                :min="domain[0]"
                :max="domain[1]"
                :step="10 ** -precision"
                :value="opening ?? plan.price"
                @input="setOpening(($event.target as HTMLInputElement).valueAsNumber)"
              />
            </div>
            <div class="between">
              <small>下沿 {{ price(levels.low, plan.market) }}</small>
              <small>上沿 {{ price(levels.high, plan.market) }}</small>
            </div>
          </div>
          <div class="presets" role="group" aria-label="开盘价预设">
            <button
              v-for="[label, x] in presets"
              :key="label"
              :aria-pressed="Number(x.toFixed(precision)) === opening"
              @click="setOpening(x)"
            >
              {{ label }}
            </button>
          </div>
          <div class="between cost">
            <span>往返成本 {{ cost }} 基点</span>
            <label class="rows">
              <input type="checkbox" v-model="extra" />
              再加 20 基点
            </label>
          </div>
        </section>
        <div aria-live="polite" class="result" :class="{ quiet: !shares }">
          <b v-if="opening == null">请输入大于零的价格，最多 {{ precision }} 位小数</b>
          <b v-else-if="isOutside">{{ opening < levels.low ? '低于下沿' : '高于上沿' }} · 放弃本次模拟</b>
          <b v-else-if="limit">区间内 · 仅作观察</b>
          <b v-else>区间内 · 仍需核对公告与交易条件</b>
          <p v-if="limit">{{ limit }}</p>
          <div class="between figures">
            <span>
              模拟股数
              <strong>{{ num(shares, 0) }}</strong>
            </span>
            <span>
              含费占用
              <strong>{{ num(reserve) }}</strong>
            </span>
          </div>
        </div>
        <template v-if="outcomes.length">
          <div class="estimates">
            <div class="outcome">
              <span>假设退出</span>
              <span>价格</span>
              <span>含费变化</span>
              <span>模拟损益</span>
            </div>
            <div class="outcome" v-for="r in outcomes" :key="r.label">
              <span>{{ r.label }}</span>
              <span>{{ price(r.value, plan.market) }}</span>
              <span :class="tone(r.change)">{{ pct(r.change) }}</span>
              <b :class="tone(r.gain)">{{ num(r.gain, 2, true) }}</b>
            </div>
          </div>
          <p
            v-if="reserve > plan.sizing.cost + 0.005 || -outcomes[0].gain > plan.sizing.riskBudget + 0.005"
            class="caution"
          >
            <span v-if="reserve > plan.sizing.cost + 0.005">
              含费占用比原预留多 {{ num(reserve - plan.sizing.cost) }} {{ plan.currency }}。
            </span>
            <span v-if="-outcomes[0].gain > plan.sizing.riskBudget + 0.005">
              至失效线估损超出单笔风险额度 {{ num(-outcomes[0].gain - plan.sizing.riskBudget) }}
              {{ plan.currency }}。
            </span>
            请重新核对预算。
          </p>
        </template>
        <p class="notes">
          {{ plan.entry }} · {{ plan.currency }} ·
          {{
            plan.member === false ? '独立测算，未扣除现有组合额度。' : ''
          }}区间内沿用原模拟股数上限。费用按开盘金额估算，跳空可能使实际损失更大。复核价不保证成交，试算不写入账户。
        </p>
        <button class="link" @click="review">
          查看跌破失效线后的历史表现
          <ArrowRight />
        </button>
      </article>
    </dialog>
  </Teleport>
</template>
<style scoped>
.open-test {
  margin: max(15px, calc((100dvh - 724px) / 2)) auto auto;
  padding: 0;
  border: 0;
  border-radius: 18px;
  width: min(494px, calc(100vw - 24px));
  max-width: none;
  max-height: calc(100dvh - 30px);
  background: var(--surface);
  color: var(--ink);
  box-shadow: 0 24px 80px #0d213940;
  font-variant-numeric: tabular-nums;
  overscroll-behavior: contain;
}
.open-test::backdrop {
  background: #081a2a73;
  backdrop-filter: blur(3px);
}
article {
  padding: 22px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.flag {
  flex: none;
  display: grid;
  place-items: center;
  border-radius: 12px;
  width: 40px;
  height: 40px;
  color: var(--brand);
  background: var(--brand-bg);
}
.flag svg {
  width: 21px;
  height: 21px;
}
h2 {
  font-size: 18px;
}
header .rows {
  gap: 12px;
}
header .icon {
  flex: none;
}
p {
  font-size: 12px;
  color: var(--sub);
  margin: 0;
}
.entry {
  background: var(--soft);
  padding: 15px;
  border-radius: 12px;
}
.entry label {
  gap: 6px;
  cursor: pointer;
}
.entry input[type='text'] {
  width: 44%;
  max-width: 160px;
  padding: 8px 10px;
  text-align: right;
  font-size: 17px;
  font-weight: 620;
}
.range-box {
  margin: 18px 2px 10px;
}
.track {
  position: relative;
  border-radius: 3px;
  background: var(--edge);
  height: 6px;
  margin-bottom: 8px;
}
.track i {
  position: absolute;
  background: var(--brand);
  height: 100%;
  border-radius: 3px;
}
.track input[type='range'] {
  position: absolute;
  left: -8px;
  top: -12px;
  width: calc(100% + 16px);
  height: 30px;
  padding: 0;
  opacity: 0;
  cursor: ew-resize;
  margin: 0;
  touch-action: pan-y;
}
.track:has(:focus-visible) {
  outline: 2px solid var(--brand);
  outline-offset: 6px;
}
.track span {
  position: absolute;
  top: -4px;
  transform: translateX(-50%);
  height: 14px;
  width: 14px;
  border-radius: 50%;
  background: var(--brand-strong);
  border: 2px solid var(--surface);
  box-shadow: 0 0 0 2px var(--brand-edge);
}
.track .outside {
  background: var(--gold);
  box-shadow: 0 0 0 2px var(--gold-bg);
}
.presets {
  display: flex;
  gap: 6px;
}
.presets button {
  flex: 1;
  font-size: 12px;
  background: var(--surface);
  border: 1px solid var(--edge);
  border-radius: 8px;
  padding: 6px;
  min-height: 35px;
}
.presets [aria-pressed='true'],
.presets button:hover {
  color: var(--brand-strong);
  border-color: var(--brand-edge);
  background: var(--brand-bg);
  font-weight: 620;
}
.cost {
  margin-top: 14px;
  color: var(--sub);
  font-size: 12px;
  gap: 6px;
  flex-wrap: wrap;
}
.result {
  padding: 12px 15px;
  color: var(--brand-strong);
  border: 1px solid var(--brand-edge);
  border-radius: 12px;
  background: var(--brand-faint);
}
.quiet,
.caution {
  color: var(--gold);
  background: var(--gold-bg);
  border-color: transparent;
}
.caution {
  padding: 8px;
  border-radius: 8px;
}
.figures {
  gap: 10px;
  flex-wrap: wrap;
  color: var(--sub);
  font-size: 12px;
}
.figures strong {
  font-size: 17px;
  color: var(--ink);
  margin-left: 4px;
}
.outcome {
  display: grid;
  grid-template-columns: 1.4fr 0.8fr 1fr 1fr;
  gap: 6px;
  text-align: right;
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
}
.outcome span:first-child {
  text-align: left;
}
.outcome:first-child {
  font-size: 12px;
  color: var(--sub);
  padding-top: 0;
}
article > .link {
  justify-self: start;
  white-space: normal;
  text-align: left;
}
@media (max-width: 470px) {
  article {
    padding: 14px;
    gap: 11px;
  }
  .entry,
  .result {
    padding: 12px;
  }
  .outcome {
    font-size: 12px;
    gap: 4px;
  }
  .figures strong {
    font-size: 15px;
  }
  .flag {
    display: none;
  }
}
@media (max-width: 360px) {
  .outcome {
    grid-template-columns: 1.5fr 0.85fr 1fr;
  }
  .outcome > :nth-child(3) {
    display: none;
  }
  .entry label,
  .cost {
    font-size: 12px;
  }
  .entry {
    padding: 10px;
  }
}
</style>
