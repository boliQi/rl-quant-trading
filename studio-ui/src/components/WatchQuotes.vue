<script setup lang="ts">
import { ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ChartCandlestick, StickyNote } from '@lucide/vue'
import { home, viewQuote, openStock, watches } from '../state'
import { type QuoteKey, type QuoteSort, fields, quoteLabels, quoteText } from '../watchQuotes'
import { labelKey, labels, tone } from '../format'
import type { Stock } from '../types'
import CloseBell from './CloseBell.vue'
const props = defineProps<{ rows: Stock[]; sort: QuoteSort; desc: boolean; mode: 'table' | 'finance' }>()
defineEmits<{ sortBy: [field: QuoteKey] }>()
const chosen = defineModel<string[]>({ required: true })
const code = (s: Stock) => labelKey(s.market, s.symbol)
const note = (s: Stock) => watches.value.get(code(s))?.note
const onTime = (s: Stock) => s.date === home.value?.markets[s.market].asOf && !!s.amount && s.change != null
const box = ref<HTMLElement>()
watch(
  () => props.rows,
  () => {
    if (box.value) box.value.scrollTop = 0
  },
)
function color(s: Stock, k: QuoteKey) {
  if (k === 'price' || k === 'change') return tone(s.change)
  if (k === 'r5' || k === 'r20' || k === 'r63' || k === 'dd1y' || k === 'profitYoY' || k === 'salesYoY')
    return tone(s[k])
  return ''
}
</script>

<template>
  <div class="list" ref="box" role="region" aria-label="自选行情列表" tabindex="0">
    <table aria-label="自选行情">
      <thead>
        <tr>
          <th class="identity">名称 / 代码</th>
          <th
            v-for="key in fields[mode]"
            :key="key"
            :aria-sort="sort === key ? (desc ? 'descending' : 'ascending') : 'none'"
          >
            <button type="button" :class="{ brand: sort === key }" @click="$emit('sortBy', key)">
              {{ quoteLabels[key] }}
              <component v-if="sort === key" :is="desc ? ArrowDown : ArrowUp" />
            </button>
          </th>
          <th v-if="mode === 'finance'">财报期</th>
          <th>收盘日期</th>
          <th>资讯</th>
          <th>提醒 / 笔记</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="s in rows"
          :key="code(s)"
          :class="{ marked: chosen.includes(code(s)), stale: !onTime(s) }"
          @dblclick="viewQuote(s.market, s.symbol)"
        >
          <td class="identity">
            <div class="rows">
              <input
                v-model="chosen"
                type="checkbox"
                :aria-label="'勾选 ' + s.symbol"
                :value="code(s)"
                :disabled="chosen.length >= 200 && !chosen.includes(code(s))"
              />
              <button
                class="name"
                :title="s.name + ' · 查看研究计划'"
                @click="openStock(s.market, s.symbol, 'plan')"
              >
                <strong class="ellipsis">{{ s.name }}</strong>
                <small>
                  <b>{{ labels[s.market] }}</b>
                  {{ s.symbol }}
                </small>
              </button>
              <button
                class="quote"
                :aria-label="'查看行情 ' + s.symbol"
                title="打开个股行情"
                @click="viewQuote(s.market, s.symbol)"
              >
                <ChartCandlestick />
              </button>
            </div>
          </td>
          <td v-for="key in fields[mode]" :key="key" :class="color(s, key)" :title="s.reason || ''">
            <b v-if="key === 'price' || key === 'change'">{{ quoteText(s, key) }}</b>
            <span v-else>{{ quoteText(s, key) }}</span>
            <small v-if="key === 'price' && !onTime(s)" class="warn">非当期</small>
          </td>
          <td v-if="mode === 'finance'">{{ s.period || '—' }}</td>
          <td>{{ s.date || '—' }}</td>
          <td>
            <button
              class="link"
              :class="{ warn: s.alert || !s.checked }"
              @click="openStock(s.market, s.symbol, 'news')"
            >
              {{ s.alert ? '待复核' : !s.checked ? '待查公告' : '资讯' }}
            </button>
          </td>
          <td>
            <div class="rows controls">
              <CloseBell :stock="s" small />
              <button
                class="icon sm"
                :title="note(s) || '添加自选笔记'"
                :aria-label="'自选笔记 ' + s.symbol"
                :class="{ brand: note(s) }"
                @click="openStock(s.market, s.symbol, 'note')"
              >
                <StickyNote />
              </button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
<style scoped>
.list td b {
  color: inherit;
}
.list td .name small b {
  display: inline;
  color: var(--brand);
}
@media (max-width: 420px) {
  .list td .name small b {
    display: none;
  }
}
.list {
  max-height: clamp(310px, 58vh, 870px);
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--edge);
  border-radius: 9px;
  isolation: isolate;
}
table {
  border-collapse: separate;
  border-spacing: 0;
  width: 100%;
  font-size: 12.5px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
th,
td {
  text-align: right;
  border-bottom: 1px solid var(--line);
  padding: 0 10px;
  height: 45px;
}
th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--soft);
  font-size: 12px;
  color: var(--sub);
  font-weight: 510;
  height: 35px;
}
th button {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: inherit;
}
th button:hover,
.name:hover,
.quote:hover {
  color: var(--brand);
}
th .lucide {
  width: 12px;
  height: 12px;
}
td {
  background: var(--surface);
}
tr.marked td {
  background: var(--brand-faint);
}
tr:hover td {
  background: var(--hover);
}
tr:last-child td {
  border-bottom: none;
}
.identity {
  text-align: left;
  position: sticky;
  left: 0;
  z-index: 1;
  box-shadow: 1px 0 0 var(--line);
}
th.identity {
  z-index: 3;
}
input {
  cursor: pointer;
  accent-color: var(--brand);
  margin: 0;
}
.name {
  text-align: left;
  display: grid;
  gap: 1px;
  width: 110px;
}
.name strong {
  font-size: 13px;
  font-weight: 600;
  display: block;
}
.name small,
small.warn {
  display: block;
  color: var(--sub);
  font-size: 10.5px;
  line-height: 1.3;
}
small.warn {
  color: var(--gold);
}
.name small b {
  font-weight: 500;
  color: var(--brand);
  margin-right: 5px;
}
.controls {
  justify-content: flex-end;
}
.quote {
  color: var(--sub);
  display: flex;
  padding: 3px;
}
.quote .lucide {
  width: 16px;
  height: 16px;
}
.stale td:not(.identity) {
  color: var(--sub);
}
@media (max-width: 720px) {
  .name {
    width: 90px;
  }
  td,
  th {
    padding: 0 7px;
  }
  .identity .rows {
    gap: 5px;
  }
  .quote {
    padding: 0;
  }
}
@media (max-width: 420px) {
  .name {
    width: 74px;
  }
  .name small b {
    display: none;
  }
  .quote .lucide {
    width: 13px;
  }
}
</style>
