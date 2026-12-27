<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { Bell, BellRing, Trash2, X } from '@lucide/vue'
import type { Stock, CloseRule, Horizon, Plan, RuleField, RuleLevels } from '../types'
import { home, load, message, notify, horizon } from '../state'
import { api } from '../api'
import { price, pct, currencies, labels, tone } from '../format'

const props = defineProps<{
  stock: Pick<Stock, 'market' | 'name' | 'symbol' | 'price' | 'change' | 'date'>
  plans?: Partial<Record<Horizon, Plan>>
  prefer?: Horizon
  small?: boolean
}>()
const data = computed(() => home.value?.markets[props.stock.market])
const rule = computed(() => data.value?.triggers?.find((x) => x.symbol === props.stock.symbol))
const h = computed(() => props.prefer || horizon.value)
const plan = computed(() => props.plans?.[h.value])
const original = ref<CloseRule>()
const modal = ref<HTMLDialogElement>()
const shown = ref(false)
const fields: Record<RuleField, string> = {
  above: '收盘价 ≥',
  below: '收盘价 ≤',
  gain: '当日涨幅 ≥',
  loss: '当日跌幅 ≥',
}
const keys = Object.keys(fields) as RuleField[]
const editing = ref<Partial<Record<RuleField, number | ''>>>({})
const version = ref(0),
  error = ref(''),
  busy = ref(false)
const title = computed(() => (rule.value ? '编辑收盘提醒' : '设置收盘提醒'))
async function start() {
  error.value = ''
  original.value = rule.value
  editing.value = { ...original.value?.levels }
  version.value = data.value?.id || 0
  shown.value = true
  await nextTick()
  modal.value?.showModal()
}
function adopt() {
  if (!plan.value) return
  editing.value.above = Number(plan.value.levels.review.toFixed(4))
  editing.value.below = Number(plan.value.levels.invalid.toFixed(4))
}
async function save(remove = false) {
  if (busy.value) return
  if (remove && !window.confirm('确认移除 ' + props.stock.name + ' 的收盘提醒？')) return
  const levels: RuleLevels = {}
  for (const k of keys) {
    const value = editing.value[k]
    if (value != null && value !== '') levels[k] = value
  }
  if (!remove && !Object.keys(levels).length) {
    error.value = '至少设置一项条件'
    return
  }
  if (!remove && levels.above != null && levels.below != null && levels.below >= levels.above) {
    error.value = '上限应高于下限'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await api.update('watch_close', {
      op: remove ? 'remove' : 'save',
      symbol: props.stock.symbol,
      market: props.stock.market,
      id: version.value,
      version: original.value?.version || '',
      levels,
    })
    await load(true)
    modal.value?.close()
    notify(remove ? '已移除收盘提醒' : '已保存，可在「我的自选」查看收盘提醒')
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button
    type="button"
    class="icon trigger-button"
    :class="{ sm: small, brand: rule, warn: rule?.unread }"
    :title="title"
    :aria-label="title + ' ' + stock.symbol"
    @click.stop="start"
  >
    <BellRing v-if="rule?.unread" />
    <Bell v-else :fill="rule ? 'currentColor' : 'none'" />
  </button>
  <Teleport to="body" v-if="shown">
    <dialog
      class="close-dialog"
      ref="modal"
      aria-label="收盘提醒"
      @close="shown = false"
      @keydown.stop
      @click.stop
      @cancel="busy && $event.preventDefault()"
    >
      <form @submit.prevent="save()">
        <header class="between">
          <h3 class="title-icon">
            <Bell class="brand" />
            收盘提醒
          </h3>
          <button
            type="button"
            class="icon"
            :disabled="busy"
            aria-label="关闭提醒设置"
            @click="modal?.close()"
          >
            <X />
          </button>
        </header>
        <div class="ticker">
          <div>
            <strong class="ellipsis">{{ stock.name }}</strong>
            <small>{{ labels[stock.market] }} · {{ stock.symbol }}</small>
          </div>
          <div :class="tone(stock.change)">
            <strong>
              {{ price(stock.price, stock.market) }}
              <span>{{ pct(stock.change, 2, true) }}</span>
            </strong>
            <small>{{ stock.date || '暂无收盘' }} · {{ currencies[stock.market] }}</small>
          </div>
        </div>
        <div class="between wrap">
          <b>满足任一条件时提示</b>
          <button
            type="button"
            v-if="plan"
            @click="adopt"
            class="link"
            :title="'填入上方复核价与失效线，保存后不会跟随新计划变动'"
          >
            引用 {{ h }} 日计划价位
          </button>
        </div>
        <div class="limits">
          <label v-for="k in keys" :key="k">
            {{ fields[k] }}
            <span>
              <input
                type="number"
                v-model.number="editing[k]"
                min="0.0001"
                :max="k === 'loss' ? 100 : k === 'gain' ? 100000 : 100000000"
                step="0.0001"
                inputmode="decimal"
                :aria-label="fields[k]"
                placeholder="不限制"
                @input="error = ''"
              />
              <i>{{ k === 'gain' || k === 'loss' ? '%' : currencies[stock.market] }}</i>
            </span>
          </label>
        </div>
        <p>
          涨幅和跌幅都填正数。每次更新后按最新有效收盘价判断，停牌或缺少当日成交时跳过。价格不复权，除权、拆股后请重新核对。
        </p>
        <p>仅在本机「我的自选」中显示，不发送盘中通知。引用的计划价位会保持固定。</p>
        <p role="alert" class="warn" v-if="error">{{ error }}</p>
        <footer>
          <button type="button" class="link warn" v-if="original" @click="save(true)" :disabled="busy">
            <Trash2 />
            移除提醒
          </button>
          <button type="button" class="btn push" :disabled="busy" @click="modal?.close()">取消</button>
          <button type="submit" class="btn primary" :disabled="busy">保存提醒</button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>
<style scoped>
.close-dialog {
  color: var(--ink);
  background: var(--surface);
  width: min(440px, calc(100vw - 24px));
  max-width: none;
  max-height: calc(100dvh - 30px);
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 14px;
  box-shadow: 0 24px 80px #04183542;
  margin: auto;
  overscroll-behavior: contain;
}
.close-dialog::backdrop {
  background: #091b2c6b;
}
form {
  padding: 19px 23px 22px;
  font-size: 13px;
}
.ticker {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  background: var(--flat);
  padding: 13px 14px;
  border-radius: 9px;
  margin: 14px 0 19px;
}
.ticker > div + div {
  text-align: right;
}
.ticker strong {
  color: inherit;
  display: block;
  font-size: 16px;
  margin-bottom: 3px;
}
.ticker span {
  font-size: 12px;
}
small,
p,
label {
  font-size: 12px;
  color: var(--sub);
}
.limits {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
  margin: 12px 0 16px;
}
.limits span {
  display: flex;
  position: relative;
  align-items: center;
  margin-top: 5px;
}
input {
  width: 100%;
  min-width: 0;
  font-size: 14px;
  height: 39px;
  padding: 0 38px 0 10px;
  -moz-appearance: textfield;
}
input::-webkit-inner-spin-button {
  display: none;
}
i {
  position: absolute;
  right: 9px;
  font: inherit;
  color: var(--muted);
  pointer-events: none;
}
p {
  line-height: 1.7;
  margin: 6px 0;
}
footer {
  display: flex;
  align-items: center;
  gap: 9px;
  border-top: 1px solid var(--line);
  padding-top: 17px;
  margin-top: 16px;
}
.push {
  margin-left: auto;
}
@media (max-width: 420px) {
  form {
    padding: 14px;
  }
  .ticker {
    padding: 10px;
  }
  .ticker span {
    display: none;
  }
  .limits {
    gap: 9px;
  }
  footer {
    gap: 6px;
  }
}
</style>
