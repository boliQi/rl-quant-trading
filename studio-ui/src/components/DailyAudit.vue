<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronLeft, ChevronRight, Download, RotateCw } from '@lucide/vue'
import { api } from '../api'
import { csv, paginate, resource } from '../data'
import { num, pct } from '../format'
import { market, openStock, version } from '../state'
import type { PriceField } from '../types'

const labels = {
  open: '开盘',
  high: '最高',
  low: '最低',
  price: '收盘',
  shares: '成交股数',
} satisfies Record<PriceField, string>
const {
  value: report,
  error,
  loading,
  retry,
} = resource(async (m, signal) => {
  const result = await api.dailyAudit(m, signal)
  if (result.market !== m || result.id !== version.value)
    throw new Error('日线版本已变化，请刷新工作台后再核对')
  return result
})
const field = ref<PriceField | ''>('')
const rated = ref(false)
const search = ref('')
const matches = computed(() => {
  const term = search.value.trim().toLowerCase()
  return (report.value?.items ?? []).filter(
    (r) => (!rated.value || r.rated) && (!term || (r.symbol + ' ' + r.name).toLowerCase().includes(term)),
  )
})
const rows = computed(() => matches.value.filter((r) => !field.value || field.value === r.field))
const { page, count, subset } = paginate(() => rows.value, 6)
function show(n: number | null, k: PriceField) {
  return k === 'shares'
    ? num(n, 0)
    : n == null
      ? '—'
      : n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 })
}
function save() {
  const data = report.value
  if (!data) return
  csv(
    '日线核对-' + data.market + '-' + data.day,
    ['交易日', '市场', '股票', '名称', '参与评分', '字段', '日线', '收盘快照', '偏差率（小数）', '日线来源'],
    rows.value.map((r) => [
      data.day,
      data.market,
      r.symbol,
      r.name,
      r.rated ? '是' : '否',
      labels[r.field],
      r.daily,
      r.quote,
      r.delta,
      r.source,
    ]),
  )
}
</script>

<template>
  <section class="daily-audit" aria-label="日线逐项核对" :aria-busy="loading">
    <div v-if="loading" class="rows" role="status">
      <RotateCw class="spin" :size="16" />
      正在比对当期日线与收盘快照…
    </div>
    <div v-else-if="error" class="between wrap" role="alert">
      <span>{{ error }}</span>
      <button class="link" @click="retry">重新核对</button>
    </div>
    <template v-else-if="report">
      <header class="between wrap">
        <b>{{ report.day }} · 已核对 {{ num(report.count, 0) }} 只</b>
        <button class="btn sm" v-if="report.items.length" :disabled="!rows.length" @click="save">
          <Download />
          导出筛选结果
        </button>
      </header>
      <div class="totals">
        <div
          v-for="([title, value], index) in [
            ['全部相符', report.matched],
            ['有差异', report.changed],
            ['差异中已评分', report.rated],
            ['字段不全', report.incomplete],
          ]"
          :key="title"
        >
          <span>{{ title }}</span>
          <strong :class="{ warn: index > 0 && value }">{{ num(Number(value), 0) }}</strong>
        </div>
      </div>
      <div class="choices" role="group" aria-label="日线字段">
        <button :aria-pressed="!field" @click="field = ''">全部 {{ num(matches.length, 0) }}</button>
        <button v-for="(label, k) in labels" :key="k" :aria-pressed="k === field" @click="field = k">
          {{ label }} {{ num(matches.filter((r) => r.field === k).length, 0) }}
        </button>
      </div>
      <template v-if="report.items.length">
        <div class="between wrap filters">
          <input type="search" placeholder="查股票代码或名称" aria-label="筛选核对股票" v-model="search" />
          <label class="rows">
            <input type="checkbox" v-model="rated" />
            仅已评分
          </label>
        </div>
        <div v-if="rows.length" class="audit-head">
          <span>股票 / 日线来源</span>
          <span>字段</span>
          <span>日线</span>
          <span>收盘快照</span>
          <span>相对偏差</span>
        </div>
        <div v-for="r in subset" :key="r.field + r.symbol" class="audit-row">
          <div>
            <button class="stock-name" @click="openStock(market, r.symbol)">
              {{ r.name }}
              <small>{{ r.symbol }}</small>
            </button>
            <small>{{ r.source }}{{ r.rated ? ' · 已评分' : '' }}</small>
          </div>
          <span>{{ labels[r.field] }}</span>
          <span>
            <small>日线</small>
            {{ show(r.daily, r.field) }}
          </span>
          <span>
            <small>收盘快照</small>
            {{ show(r.quote, r.field) }}
          </span>
          <span class="warn">
            <small>相对偏差</small>
            {{ r.delta == null ? '缺值' : pct(r.delta, 3) }}
          </span>
        </div>
        <div class="between wrap pager" aria-live="polite">
          <span>{{ rows.length ? '共 ' + num(rows.length, 0) + ' 项' : '当前筛选没有记录' }}</span>
          <div class="rows" v-if="count > 1">
            <button class="btn sm" aria-label="上一页核对结果" :disabled="page === 1" @click="page--">
              <ChevronLeft />
            </button>
            {{ page }} / {{ count }}
            <button class="btn sm" aria-label="下一页核对结果" :disabled="page === count" @click="page++">
              <ChevronRight />
            </button>
          </div>
        </div>
      </template>
      <footer>
        按股票统计，差异与缺值可能重叠。列表按字段列出差异与缺值。价格容差取 0.025% 与 0.00005
        中的较大值，股数取 0.1% 与 {{ market === 'cn' ? 100 : 2 }} 股中的较大值。
        {{ num(report.incremental, 0) }}
        只使用过快照增量，日线和快照可能同源。报价精度、成交口径或更新时间均可能导致差异。核对只读，不改动评分。
      </footer>
    </template>
  </section>
</template>
<style scoped>
.daily-audit {
  margin-top: 12px;
  padding: 14px;
  border-radius: 12px;
  background: var(--soft);
  font-size: 13px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
  container-type: inline-size;
}
.totals {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin: 14px 0;
}
.totals div {
  padding: 10px 12px;
  border-radius: 9px;
  background: var(--surface);
}
.totals span,
.audit-head,
footer,
.pager {
  color: var(--sub);
  font-size: 12px;
}
.totals strong {
  display: block;
  font-size: 20px;
  color: var(--brand);
}
.warn {
  color: var(--gold);
}
.choices {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.choices button {
  padding: 7px 11px;
  background: var(--surface);
  color: var(--sub);
  border-radius: 8px;
  font-size: 12px;
}
.choices button:hover {
  color: var(--brand);
}
.choices [aria-pressed='true'] {
  color: var(--brand-strong);
  background: var(--brand-bg);
  box-shadow: 0 0 0 1px inset var(--brand-edge);
  font-weight: 650;
}
.filters,
.pager {
  margin-top: 12px;
  gap: 8px;
}
.filters input[type='search'] {
  width: min(100%, 220px);
  font-size: 14px;
}
.filters label {
  gap: 6px;
  cursor: pointer;
}
.audit-head,
.audit-row {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 0.65fr) repeat(2, minmax(0, 1fr)) minmax(0, 0.8fr);
  text-align: right;
  gap: 10px;
  padding: 10px 0;
  word-break: break-word;
}
.audit-head {
  padding-bottom: 5px;
}
.audit-head span:first-child,
.audit-row > div {
  text-align: left;
}
.audit-row {
  border-bottom: 1px solid var(--edge);
}
.audit-row > div > small {
  display: block;
  font-size: 11px;
}
.stock-name {
  font-weight: 600;
  text-align: left;
  color: var(--brand);
  overflow-wrap: anywhere;
}
.stock-name:hover {
  text-decoration: underline;
}
.audit-row > span small {
  display: none;
}
footer {
  line-height: 1.7;
  margin-top: 10px;
}
@container (max-width:660px) {
  .totals {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .audit-head {
    display: none;
  }
  .audit-row {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px 5px;
    font-size: 12px;
  }
  .audit-row > div {
    grid-column: span 2;
  }
  .audit-row > span small {
    display: block;
    font-size: 11px;
  }
  .audit-row > span:nth-child(3) {
    text-align: left;
  }
  .audit-row > span:nth-child(4) {
    text-align: center;
  }
}
@container (max-width:340px) {
  .audit-row {
    grid-template-columns: 1fr auto;
    gap: 4px;
  }
  .audit-row > div {
    grid-column: span 2;
  }
  .audit-row > span:nth-child(2) {
    grid-column: span 2;
    text-align: left;
    font-weight: 600;
  }
  .audit-row > span:nth-child(n + 3) {
    grid-column: span 2;
    display: flex;
    justify-content: space-between;
    gap: 8px;
  }
  .choices button {
    padding: 7px 9px;
  }
  .totals div {
    padding: 8px;
  }
  .filters input[type='search'] {
    width: 100%;
    font-size: 16px;
  }
}
</style>
