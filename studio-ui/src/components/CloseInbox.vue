<script setup lang="ts">
import { computed, ref } from 'vue'
import { Bell, ChevronDown, CheckCheck, ChartCandlestick, Trash2 } from '@lucide/vue'
import { closeRules, change, home, viewQuote } from '../state'
import { currencies, labels, price, pct, tone } from '../format'
import type { Market, CloseRule, RuleField } from '../types'
import CloseBell from './CloseBell.vue'

const props = defineProps<{ filter: Market | 'all' }>()
const collapsed = ref(false)
const onlyUnread = ref(false)
const list = computed(() =>
  closeRules.value.filter((r) => props.filter === 'all' || r.market === props.filter),
)
const fresh = computed(() => list.value.filter((r) => r.unread))
const shown = computed(() => (onlyUnread.value ? fresh.value : list.value))
function describe(field: RuleField, v: number) {
  return (
    { above: '收盘 ≥ ', below: '收盘 ≤ ', gain: '涨幅 ≥ ', loss: '跌幅 ≥ ' }[field] +
    v +
    (['gain', 'loss'].includes(field) ? '%' : '')
  )
}
function modify(r: CloseRule, op: 'seen' | 'remove') {
  if (op === 'remove' && !window.confirm('确认移除 ' + r.name + ' 的收盘提醒？')) return
  return change(
    'watch_close',
    { op, market: r.market, symbol: r.symbol, id: home.value?.markets[r.market]?.id, version: r.version },
    op === 'seen' ? '已读 · 新交易日满足条件时仍会提示' : '已移除提醒',
  )
}
</script>
<template>
  <section v-if="list.length" class="card card-pad inbox">
    <header class="between wrap">
      <button class="title-icon" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
        <Bell class="brand" />
        收盘提醒
        <span class="pill" :class="{ warn: fresh.length }">{{ fresh.length }} 待看</span>
        <ChevronDown :class="{ folded: collapsed }" />
      </button>
      <div v-if="!collapsed" class="segment compact">
        <button :class="{ on: !onlyUnread }" @click="onlyUnread = false">全部 {{ list.length }}</button>
        <button :class="{ on: onlyUnread }" @click="onlyUnread = true">只看待办</button>
      </div>
    </header>
    <template v-if="!collapsed">
      <p>每只股票满足任一条件即显示。按各地最新收盘判断，独立于自选星标。行情更新后会重新检查。</p>
      <div class="inbox-list">
        <div class="trigger-row" v-for="r in shown" :key="r.market + r.symbol">
          <button class="left name" :disabled="!r.available" @click="viewQuote(r.market, r.symbol)">
            <b class="ellipsis">{{ r.name }}</b>
            <small>{{ r.symbol }} · {{ labels[r.market] }}</small>
          </button>
          <div>
            <div :class="tone(r.change)">
              {{ price(r.price, r.market) }}
              <small>{{ currencies[r.market] }}</small>
              {{ pct(r.change, 2, true) }}
            </div>
            <small :class="{ warn: r.stale }">{{ r.date }} {{ r.stale ? '· 待更新' : '' }}</small>
          </div>
          <div class="levels">
            <span v-for="(v, k) in r.levels" :key="k" class="pill" :class="{ warn: r.matches.includes(k) }">
              {{ describe(k, v!) }}
            </span>
          </div>
          <div class="rows state">
            <b :class="{ warn: r.unread }">
              {{
                !r.available
                  ? '不在名录'
                  : r.stale
                    ? '待更新'
                    : r.unread
                      ? '已满足'
                      : r.seen
                        ? '已读'
                        : r.incomplete
                          ? '缺少成交资料'
                          : '未满足'
              }}
            </b>
            <button v-if="r.unread" class="btn sm" @click="modify(r, 'seen')">
              <CheckCheck />
              标为已读
            </button>
          </div>
          <div class="rows operations">
            <button class="icon" title="查看行情" v-if="r.available" @click="viewQuote(r.market, r.symbol)">
              <ChartCandlestick />
            </button>
            <CloseBell v-if="r.available" :stock="r" />
            <button
              class="icon"
              title="移除提醒"
              :aria-label="'移除提醒 ' + r.symbol"
              @click="modify(r, 'remove')"
            >
              <Trash2 />
            </button>
          </div>
        </div>
        <p v-if="!shown.length">当前没有待看的提醒。</p>
      </div>
    </template>
  </section>
  <p v-else class="tip">
    <Bell />
    在个股行情或详情点击铃铛，可按收盘价和涨跌幅设置提醒。
  </p>
</template>
<style scoped>
.tip,
.inbox p,
small {
  font-size: 12px;
  color: var(--sub);
}
.tip {
  margin: 0 2px;
  display: flex;
  align-items: center;
  gap: 6px;
  line-height: 1.7;
}
.inbox {
  min-width: 0;
}
.inbox header {
  gap: 10px;
}
.inbox header > button {
  font-size: 16px;
  font-weight: 650;
}
.inbox p {
  margin: 9px 0 13px;
  line-height: 1.7;
}
.inbox-list {
  max-height: 388px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.folded {
  transform: rotate(-90deg);
}
.trigger-row {
  display: grid;
  gap: 10px;
  grid-template-columns: minmax(132px, 1fr) minmax(160px, 1fr) minmax(150px, 2fr) 150px auto;
  align-items: center;
  border-top: 1px solid var(--line);
  padding: 13px 0;
  font-size: 13px;
}
.name {
  min-width: 0;
}
.name b {
  display: block;
  margin-bottom: 4px;
}
.name:hover {
  color: var(--brand);
}
.levels,
.operations {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}
.levels .pill {
  font-size: 12px;
  white-space: nowrap;
  background: var(--flat);
  color: var(--sub);
}
.levels .warn {
  background: var(--gold-bg);
  color: var(--gold);
}
.state {
  font-size: 12px;
  color: var(--sub);
  gap: 6px;
}
@media (max-width: 1050px) {
  .trigger-row {
    grid-template-columns: minmax(120px, 1fr) 160px minmax(130px, 1fr) auto;
  }
  .levels {
    grid-column: 1/-1;
    grid-row: 2;
  }
}
@media (max-width: 720px) {
  .trigger-row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px;
  }
  .operations {
    justify-self: end;
    gap: 2px;
  }
  .trigger-row > div:nth-child(2) {
    text-align: right;
  }
}
</style>
