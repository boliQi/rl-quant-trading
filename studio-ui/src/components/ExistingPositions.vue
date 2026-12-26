<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { Check, CircleHelp, LockKeyhole, Pencil, Search, Trash2, Wallet, X } from '@lucide/vue'
import { api } from '../api'
import { dt, labels, num, price, pct, tone } from '../format'
import { change, market, message, openStock } from '../state'
import type { Market, MarketData, Position, Stock } from '../types'

const props = defineProps<{ books: MarketData[] }>()
const target = ref<Market>(
  props.books.some((b) => b.market === market.value) ? market.value : props.books[0].market,
)
const scope = computed(() => props.books.find((d) => d.market === target.value)!)
const inventory = computed(() => scope.value.holdings)
const filter = ref(''),
  suggestions = shallowRef<Stock[]>([]),
  error = ref(''),
  searching = ref(false)
const picked = shallowRef<{ name: string; symbol: string; price: number | null; version?: string }>()
const quantity = ref<number | ''>(''),
  cost = ref<number | ''>(''),
  stress = ref<number | ''>(10)
const shareField = ref<HTMLInputElement>(),
  picker = ref<HTMLInputElement>()
const busy = ref(false),
  remove = ref(''),
  index = ref(0)
const estimate = computed(() =>
  picked.value?.price && quantity.value ? picked.value.price * quantity.value : null,
)
function clear() {
  picked.value = undefined
  filter.value = remove.value = error.value = ''
  quantity.value = cost.value = ''
  stress.value = 10
  suggestions.value = []
}
function edit(p: Position) {
  picked.value = { ...p }
  filter.value = p.name
  quantity.value = p.shares
  cost.value = p.basis ?? ''
  stress.value = p.stressPct
  remove.value = ''
  nextTick(() => shareField.value?.focus())
}
function choose(p: Stock) {
  const existing = inventory.value.items.find((i) => i.symbol === p.symbol)
  if (existing) {
    edit(existing)
    return
  }
  picked.value = {
    name: p.name,
    symbol: p.symbol,
    price: p.date === scope.value.asOf && p.amount ? p.price : null,
  }
  filter.value = p.name
  nextTick(() => shareField.value?.focus())
}
function navigate(step: number) {
  const n = suggestions.value.length
  if (n) index.value = (n + index.value + step) % n
}
function enter() {
  if (suggestions.value[index.value]) choose(suggestions.value[index.value])
}
async function save() {
  const item = picked.value
  if (!item || busy.value || quantity.value === '' || stress.value === '') return
  busy.value = true
  const ok = await change(
    'holding',
    {
      market: target.value,
      symbol: item.symbol,
      id: scope.value.id,
      version: item.version,
      shares: quantity.value,
      basis: cost.value === '' ? null : cost.value,
      stressPct: stress.value,
    },
    '已有仓位已保存，剩余预算和计划已重算',
  )
  if (ok) clear()
  busy.value = false
}
async function erase(p: Position) {
  if (busy.value) return
  busy.value = true
  if (
    await change(
      'holding',
      { market: p.market, symbol: p.symbol, remove: true, version: p.version },
      '仓位已移除，预算已重算',
    )
  )
    clear()
  busy.value = false
}
watch(target, clear)
watch(() => scope.value.id, clear)
watch([filter, picked, target], ([q, item, m], _, cleanup) => {
  suggestions.value = []
  searching.value = false
  index.value = 0
  error.value = ''
  if (item || !q.trim()) return
  const ac = new AbortController()
  searching.value = true
  const timeout = window.setTimeout(async () => {
    try {
      const rows = await api.search(q, m, ac.signal)
      if (!ac.signal.aborted) suggestions.value = rows.filter((v) => v.market === m).slice(0, 7)
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) searching.value = false
    }
  }, 120)
  cleanup(() => {
    ac.abort()
    window.clearTimeout(timeout)
  })
})
function chooseAnother() {
  clear()
  nextTick(() => picker.value?.focus())
}
</script>
<template>
  <section class="card card-pad inventory">
    <div class="between wrap">
      <h2 class="title-icon">
        <Wallet />
        本机仓位
      </h2>
      <div class="segment compact">
        <button
          v-for="v in books"
          :key="v.market"
          :disabled="busy"
          :class="{ on: target === v.market }"
          @click="target = v.market"
        >
          {{ labels[v.market] }} · {{ v.holdings.items.length }}
        </button>
      </div>
    </div>
    <div class="rollup">
      <span>
        <small>总预算 · {{ scope.currency }}</small>
        <b>{{ num(scope.portfolio.budget, 0) }}</b>
      </span>
      <span>
        <small>已知仓位市值</small>
        <b>{{ num(inventory.value) }}</b>
      </span>
      <span>
        <small>预留风险</small>
        <b>{{ num(inventory.risk) }}</b>
      </span>
      <span>
        <small>新增可分配</small>
        <b>{{ num(inventory.free) }}</b>
      </span>
      <span>
        <small>剩余风险额度</small>
        <b>{{ num(inventory.availableRisk) }}</b>
      </span>
    </div>
    <form @submit.prevent="save">
      <div class="lookup">
        <label>证券 · {{ labels[target] }}</label>
        <div class="choice between" v-if="picked">
          <div class="ellipsis">
            <b>{{ picked.name }}</b>
            <small>{{ picked.symbol }}</small>
          </div>
          <button
            type="button"
            :disabled="busy"
            class="icon sm"
            aria-label="取消编辑仓位"
            @click="chooseAnother"
          >
            <X />
          </button>
        </div>
        <div v-else class="input">
          <Search />
          <input
            ref="picker"
            type="search"
            v-model="filter"
            :disabled="busy"
            autocomplete="off"
            placeholder="名称、拼音或代码"
            aria-label="查找已持有股票"
            @keydown.down.prevent="navigate(1)"
            @keydown.up.prevent="navigate(-1)"
            @keydown.enter.prevent="enter"
            @keydown.esc="filter = ''"
          />
        </div>
        <div class="options" v-if="!picked && filter.trim()">
          <button
            type="button"
            v-for="(s, i) in suggestions"
            :key="s.symbol"
            :class="{ hovered: i === index }"
            @click="choose(s)"
            @pointerenter="index = i"
          >
            <b class="ellipsis">{{ s.name }}</b>
            <small>{{ s.symbol }}</small>
          </button>
          <p v-if="!suggestions.length">
            {{ error || (searching ? '正在查找…' : '未在该市场找到匹配代码') }}
          </p>
        </div>
      </div>
      <label>
        持有股数
        <input
          ref="shareField"
          v-model.number="quantity"
          :step="target === 'us' ? '0.000001' : 1"
          type="number"
          :min="target === 'us' ? '0.000001' : 1"
          max="100000000"
          placeholder="股"
          aria-label="持有股数"
          required
        />
      </label>
      <label>
        每股成本
        <input
          v-model.number="cost"
          min="0.000001"
          step="any"
          type="number"
          max="10000000"
          placeholder="可选"
        />
      </label>
      <label>
        风险预留 (%)
        <input
          v-model.number="stress"
          required
          min="0.1"
          max="100"
          step=".01"
          type="number"
          aria-label="仓位风险预留"
        />
      </label>
      <button class="btn primary" :disabled="busy || !picked">
        <Check />
        {{ picked?.version ? '更新仓位' : '登记仓位' }}
      </button>
    </form>
    <p class="estimate" v-if="picked">
      {{
        picked.price == null
          ? '无同日有效报价，登记后将暂停本市场新增模拟仓位。'
          : '收盘价 ' +
            price(picked.price, target) +
            ' · 估算市值 ' +
            num(estimate) +
            ' · 预留风险 ' +
            num(estimate && stress ? (estimate * stress) / 100 : null) +
            ' ' +
            scope.currency
      }}
    </p>
    <div v-if="inventory.items.length" class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>股票</th>
            <th>股数</th>
            <th>每股成本</th>
            <th>收盘价</th>
            <th>市值</th>
            <th>浮动损益</th>
            <th>风险预留</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in inventory.items" :key="p.symbol">
            <td>
              <button class="name" :disabled="!p.listed" @click="openStock(target, p.symbol)">
                <b>{{ p.name }}</b>
                <small>{{ p.symbol }} · {{ p.sector }}</small>
              </button>
            </td>
            <td>{{ num(p.shares, Number.isInteger(p.shares) ? 0 : 6) }}</td>
            <td>{{ price(p.basis, target) }}</td>
            <td>{{ p.price == null ? '缺价' : price(p.price, target) }}</td>
            <td>{{ num(p.value) }}</td>
            <td :class="tone(p.pnl)">
              {{ num(p.pnl, 2, true) }}
              <small>{{ pct(p.profitRate) }}</small>
            </td>
            <td>
              {{ num(p.risk) }}
              <small>{{ p.stressPct }}%</small>
            </td>
            <td>
              <span v-if="remove === p.symbol" class="rows end">
                <button class="btn sm danger" :disabled="busy" @click="erase(p)">确认移除仓位</button>
                <button class="btn sm" @click="remove = ''">取消</button>
              </span>
              <span v-else class="rows end">
                <button
                  class="icon sm"
                  :disabled="busy || !p.listed"
                  :title="'上次编辑 ' + dt(p.updated, true)"
                  aria-label="编辑仓位"
                  @click="edit(p)"
                >
                  <Pencil />
                </button>
                <button
                  class="icon sm danger"
                  :disabled="busy"
                  aria-label="移除仓位"
                  @click="remove = p.symbol"
                >
                  <Trash2 />
                </button>
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="hint">
      <CircleHelp />
      <div>
        已登记仓位以 {{ scope.asOf }} 收盘价估值，按市值乘自定跌幅预留风险，默认 10%
        仅为示例。先扣除市值、行业占用和风险预留，再计算新增计划。同市场同发行人不重复分配。浮动损益不含分红和费用，股数和成本需要手动维护。
      </div>
    </div>
    <p class="privacy">
      <LockKeyhole />
      仅写入本机数据库，不连接券商。更新时优先查询持仓代码的公开信息，数量和成本保留在本机。
    </p>
  </section>
</template>
<style scoped>
.inventory {
  overflow: visible;
  position: relative;
}
.rollup {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  padding: 20px 0;
}
.rollup b {
  display: block;
  font-size: clamp(16px, 1.4vw, 23px);
  color: var(--ink);
  font-weight: 610;
  overflow-wrap: anywhere;
}
form {
  display: grid;
  grid-template-columns: minmax(205px, 2fr) repeat(3, minmax(100px, 1fr)) auto;
  gap: 12px;
  align-items: end;
}
label {
  font-size: 12px;
  color: var(--sub);
  display: block;
  min-width: 0;
}
input,
.choice {
  width: 100%;
  margin-top: 5px;
  font-size: 14px;
  color: var(--ink);
  min-width: 0;
  height: 38px;
}
.choice {
  padding: 0 6px 0 11px;
  background: var(--brand-faint);
  border: 1px solid var(--brand-edge);
  border-radius: 8px;
}
.choice b {
  font-weight: 580;
}
.lookup,
.input {
  position: relative;
  min-width: 0;
}
.input .lucide {
  position: absolute;
  top: 16px;
  width: 16px;
  left: 12px;
  color: var(--muted);
}
.input input {
  padding-left: 34px;
}
.options {
  position: absolute;
  z-index: 4;
  top: calc(100% + 6px);
  left: 0;
  width: min(340px, 100%);
  padding: 5px;
  border: 1px solid var(--edge);
  background: var(--surface);
  box-shadow: var(--float);
  border-radius: 11px;
}
.options button,
.options p {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  gap: 10px;
  border-radius: 6px;
  padding: 10px 9px;
  font-size: 13px;
}
.options .hovered {
  color: var(--brand);
  background: var(--brand-faint);
}
.options small {
  flex-shrink: 0;
}
.estimate {
  font-size: 13px;
  color: var(--brand);
  padding-top: 9px;
}
.inventory table {
  margin-top: 17px;
}
.inventory td small,
.name small {
  display: block;
  font-size: 12px;
}
.name {
  text-align: left;
  color: var(--ink);
}
.name:hover {
  color: var(--brand);
}
.end {
  justify-content: flex-end;
}
.hint {
  margin: 16px 0 0;
}
.privacy {
  font-size: 12px;
  color: var(--sub);
  margin-top: 13px;
  display: flex;
  gap: 6px;
  align-items: center;
}
.privacy .lucide {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}
@media (max-width: 1050px) {
  form {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .lookup {
    grid-column: span 2;
  }
}
@media (max-width: 750px) {
  .rollup {
    grid-template-columns: repeat(3, 1fr);
  }
  form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
