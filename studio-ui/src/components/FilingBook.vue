<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, Download, Files } from '@lucide/vue'
import { csv } from '../data'
import { num, pct, safeLink, tone } from '../format'
import type { Financials, Market } from '../types'

const props = defineProps<{ book: NonNullable<Financials['archive']>; market: Market; symbol: string }>()
const owners = ref(!props.book.matched.length)
const year = ref('')
const page = ref(0)
const pageSize = 36
const years = computed(() =>
  [...new Set((owners.value ? props.book.ownership : props.book.matched).map((r) => r.published.slice(0, 4)))]
    .sort()
    .reverse(),
)
const rows = computed(() => props.book.matched.filter((r) => r.published.startsWith(year.value)))
const changes = computed(() => props.book.ownership.filter((r) => r.published.startsWith(year.value)))
const total = computed(() => (owners.value ? changes.value : rows.value).length)
const offset = computed(() => page.value * pageSize)
const until = computed(() => Math.min(total.value, offset.value + pageSize))
watch([year, owners, () => props.symbol, total], () => {
  page.value = 0
})
const source = computed(() => (owners.value ? props.book.ownershipInfo : props.book.info))
const link = computed(() =>
  owners.value
    ? 'https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets'
    : props.book.link,
)
watch(owners, () => {
  year.value = ''
})
watch(
  () => props.symbol,
  () => {
    owners.value = !props.book.matched.length
    year.value = ''
  },
)
function exportRows() {
  const prefix = props.symbol + '-' + (year.value || '全部')
  if (owners.value)
    csv(
      prefix + '-Form4',
      ['交易日', '申报日', '类别', '申报股数', '原始文件'],
      changes.value.map((r) => [r.period, r.published, r.side, r.shares, r.url]),
    )
  else
    csv(
      prefix + '-披露日核对',
      [
        '报告期',
        '累计季度',
        '类别',
        '币种',
        '会计准则',
        '披露日',
        '采用日期',
        '营收同比（%）',
        '净利同比（%）',
        'ROE（%）',
        '来源',
        '原始文件',
      ],
      rows.value.map((r) => [
        r.period,
        r.quarters,
        r.form || r.kind,
        r.ccy,
        r.taxonomy,
        r.published,
        r.effective,
        r.salesYoY,
        r.profitYoY,
        r.roe,
        source.value?.source,
        r.url,
      ]),
    )
}
</script>
<template>
  <section class="filings" aria-label="披露日核对">
    <header class="between wrap">
      <h3 class="title-icon">
        <Files />
        披露日核对
      </h3>
      <div class="rows wrap tools">
        <div class="segment compact" v-if="book.matched.length && book.ownership.length">
          <button :class="{ on: !owners }" :aria-pressed="!owners" @click="owners = false">财报</button>
          <button :class="{ on: owners }" :aria-pressed="owners" @click="owners = true">Form 4</button>
        </div>
        <select v-model="year" aria-label="披露年份">
          <option value="">全部年份</option>
          <option v-for="y in years" :key="y" :value="y">{{ y }}</option>
        </select>
        <button class="btn sm" @click="exportRows">
          <Download />
          导出核对表
        </button>
      </div>
    </header>
    <div class="between wrap caption">
      <a class="link" :href="safeLink(link)" target="_blank" rel="noopener noreferrer">
        {{ source?.source }}
        <ArrowUpRight />
      </a>
      <span v-if="source">整库披露日 {{ source.from }} 至 {{ source.to }}</span>
    </div>
    <div class="table-scroll history-book" :key="[symbol, year, owners, page].join(':')">
      <table v-if="!owners" aria-label="按披露日整理的财务指标">
        <thead>
          <tr>
            <th>报告期末</th>
            <th>口径</th>
            <th>披露日</th>
            <th>营收同比</th>
            <th>净利同比</th>
            <th>ROE</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows.slice(offset, until)" :key="r.period">
            <td>{{ r.period }}</td>
            <td :title="[r.taxonomy, r.ccy].filter(Boolean).join(' · ')">
              {{ r.form || '' }} {{ r.quarters === 4 ? '年报' : r.quarters * 3 + ' 月累计' }}
            </td>
            <td>
              <a v-if="r.url" class="link" :href="safeLink(r.url)" target="_blank" rel="noopener noreferrer">
                {{ r.published }} ↗
              </a>
              <template v-else>{{ r.published }}</template>
              <sup v-if="r.effective && r.effective !== r.published" :title="'核对日期 ' + r.effective">
                *
              </sup>
            </td>
            <td :class="tone(r.salesYoY)">{{ pct(r.salesYoY, 2, true) }}</td>
            <td :class="tone(r.profitYoY)">{{ pct(r.profitYoY, 2, true) }}</td>
            <td>{{ pct(r.roe, 2, true, false) }}</td>
          </tr>
        </tbody>
      </table>
      <table v-else aria-label="Form 4 普通股交易申报">
        <thead>
          <tr>
            <th>交易日</th>
            <th>申报日</th>
            <th>类别</th>
            <th>申报股数</th>
            <th>来源</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in changes.slice(offset, until)" :key="r.period + r.url + r.side">
            <td>{{ r.period }}</td>
            <td>{{ r.published }}</td>
            <td>{{ r.side === 'P' ? 'P · 买入' : 'S · 卖出' }}</td>
            <td>{{ num(r.shares, Number.isInteger(r.shares) ? 0 : 2) }}</td>
            <td>
              <a class="link" :href="safeLink(r.url)" target="_blank" rel="noopener noreferrer">原申报 ↗</a>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <nav class="between caption" aria-label="披露翻页" v-if="total > pageSize">
      <span aria-live="polite">第 {{ offset + 1 }}–{{ until }} 条，共 {{ total }} 条</span>
      <div class="rows tools">
        <button class="btn sm" :disabled="page === 0" @click="page--">
          <ChevronLeft />
          上一页
        </button>
        <button class="btn sm" :disabled="until >= total" @click="page++">
          下一页
          <ChevronRight />
        </button>
      </div>
    </nav>
    <p v-if="owners">
      仅展示 Form 4 原申报中的非衍生普通股 P / S
      记录，包括公开市场和私下交易。按每份文件、交易日和方向合并，可能涉及共有持仓或预定交易。记录有滞后，未计后续修正。
    </p>
    <p v-else>
      <template v-if="market === 'us'">
        按 SEC 原申报文件整理，报告期按最近月末归集。净利润除以期初和期末股东权益的平均数估算
        ROE。同比以同一份申报中相同币种的去年同期绝对值作分母。会计准则及币种见导出表。
      </template>
      <template v-else-if="market === 'hk'">
        要求营收、净利及至少两项比率一致，披露日期与业绩公告相差不超过一天。
      </template>
      <template v-else>
        采用带披露日期的累计指标，按报告期保留最早满足条件的一份。与上方最新修订值可能不同。
      </template>
      只在可用日之后参与历史对照。* 表示采用较晚日期，见导出文件。历史数据可能有遗漏或修订。
    </p>
  </section>
</template>
<style scoped>
.filings {
  margin-top: 20px;
  border-top: 1px solid var(--line);
  padding-top: 17px;
}
.filings header {
  gap: 10px;
}
.tools {
  gap: 7px;
}
.tools select {
  font-size: 12px;
  min-height: 30px;
  padding-block: 4px;
}
.caption,
.filings p {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.7;
  margin-block: 10px;
}
.caption svg {
  width: 13px;
  height: 13px;
  vertical-align: middle;
}
.history-book {
  max-height: 266px;
  border: 1px solid var(--line);
  border-radius: 9px;
}
.history-book table {
  font-size: 12px;
  white-space: nowrap;
}
.history-book th,
.history-book td {
  padding: 9px 11px;
}
.history-book th {
  background: var(--flat);
  position: sticky;
  top: 0;
  z-index: 1;
}
</style>
