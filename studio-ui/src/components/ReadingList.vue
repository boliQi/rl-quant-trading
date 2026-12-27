<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, CircleHelp, Download, FileSearch, Printer } from '@lucide/vue'
import { dt, horizonName, labels, num, pct, safeLink, planDate, shortDate } from '../format'
import { home, openStock } from '../state'
import {
  indicatorText,
  leadState,
  readingEntry,
  readingScopes,
  saveReferences,
  type ReadingScope,
  type ReadingEntry,
} from '../reading'
import type { Horizon, Plan } from '../types'

const props = defineProps<{ plans: Plan[] }>()
const focus = ref<ReadingScope>('all')
const data = computed(() => home.value!)
const rows = computed(() => props.plans.map((p) => readingEntry(p, data.value)))
const inScope = (r: ReadingEntry, s: ReadingScope) => s === 'all' || r[s]
const filtered = computed(() => rows.value.filter((r) => inScope(r, focus.value)))
const sheets = computed(() => {
  const groups = new Map<string, ReadingEntry[]>()
  for (const row of filtered.value) {
    const key = row.p.market + row.p.horizon
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(row)
  }
  return [...groups].map(([key, entries]) => {
    const { market, p } = entries[0]
    const h = String(p.horizon) as Horizon
    return { key, market, h, entries, diagnostic: market.plans[h].diagnostic }
  })
})
const printPage = () => window.print()
</script>

<template>
  <div class="reading-list stack">
    <div class="reading-toolbar between wrap no-print">
      <nav class="tabs" aria-label="核查重点">
        <button
          v-for="(label, key) in readingScopes"
          :key="key"
          :class="{ on: focus === key }"
          :aria-pressed="focus === key"
          @click="focus = key"
        >
          {{ label }}
          <span>{{ rows.filter((r) => inScope(r, key)).length }}</span>
        </button>
      </nav>
      <div class="rows wrap">
        <button class="btn" :disabled="!filtered.length" @click="printPage">
          <Printer />
          打印核查表
        </button>
        <button class="btn primary" :disabled="!filtered.length" @click="saveReferences(filtered, data.now)">
          <Download />
          导出依据
        </button>
      </div>
    </div>
    <details class="reading-guide no-print">
      <summary>
        <CircleHelp />
        如何选取标题和识别资料缺口
      </summary>
      <p>
        公告和个股新闻各展示一条。优先列出快照前 21
        天内命中风险词、监管与纠纷主题或董事会日期通知的最新标题，其余按发布时间选取。标题待核不代表事实成立，第三方快讯的代码关联不计入个股新闻。
      </p>
      <p>
        缺口包括财报不够新、披露日或指标缺失、公告或新闻未查全、沿用旧缓存或未匹配标题。查无匹配不能排除风险。日程只列计划期内公司事项，可能变动。行业读数和政策依主题匹配，仅作研究线索。
      </p>
      <p>
        点击公司名查看计划，点击日期旁的标题核对来源。导出的核查表只含当前筛选出的计划，不包含预算、股数和个人笔记。
      </p>
    </details>
    <section v-if="!filtered.length" class="card empty">
      <FileSearch />
      <h3>当前范围没有符合条件的计划</h3>
      <p>可切换市场、周期或核查重点，或取消仅显示有模拟股数的计划。</p>
    </section>
    <section v-for="g in sheets" :key="g.key" class="card reading-sheet">
      <header class="between wrap">
        <h3 class="title-icon">
          <i :class="{ long: g.h === '63' }"></i>
          {{ labels[g.market.market] }} · {{ horizonName(g.h) }} {{ g.h }} 日
          <small>收盘 {{ g.market.asOf }} · {{ g.entries.length }} 只</small>
        </h3>
        <small :class="{ warn: g.market.stale }">
          {{ g.market.stale ? '行情滞后 · ' : '' }}快照 {{ dt(g.market.created, true) }} 北京时间
        </small>
        <b class="print-only">候选核查表 · {{ readingScopes[focus] }}</b>
      </header>
      <div class="reading-columns reading-head">
        <span>候选 / 行业</span>
        <span>相对表现与财报</span>
        <span>公告、个股新闻与日程</span>
        <span>行业线索与核对问题</span>
      </div>
      <article v-for="r in g.entries" :key="r.p.symbol" class="reading-columns reading-row">
        <div class="identity">
          <button @click="openStock(r.p.market, r.p.symbol, 'plan', g.h)" class="company">
            {{ r.p.name }}
            <ArrowUpRight />
          </button>
          <small>{{ r.p.symbol }} · {{ r.p.sector }}</small>
          <div class="rows wrap">
            <strong>{{ num(r.p.score, 1) }}</strong>
            <span class="pill" :class="{ positive: r.p.sizing.shares }">
              {{ r.p.sizing.shares ? '模拟' : '仅观察' }}
            </span>
          </div>
          <small>{{ planDate(r.p.entry, r.p.asOf) }} – {{ planDate(r.p.expires, r.p.asOf) }}</small>
        </div>
        <div class="financial">
          <p class="relative">
            <span v-for="part in r.p.reason[0]?.split('，')" :key="part">{{ part }}</span>
          </p>
          <a
            v-if="r.report?.period"
            :href="safeLink(r.report.resultsNotice?.url || r.refs?.financialUrl)"
            target="_blank"
            rel="noopener noreferrer"
            :title="
              r.report.resultsNotice
                ? r.report.resultsNotice.day +
                  ' · ' +
                  r.report.resultsNotice.source +
                  ' · ' +
                  r.report.resultsNotice.title
                : [r.report.source, r.report.period, '行情与财务入口'].filter(Boolean).join(' · ')
            "
            :class="{ warn: !r.refs?.recent }"
          >
            {{ r.report.period.slice(0, 7) }} {{ r.report.kind }} ·
            {{
              r.report.resultsNotice
                ? shortDate(r.report.resultsNotice.day) + ' 业绩公告'
                : r.report.published
                  ? shortDate(r.report.published) + ' 披露'
                  : '披露日待核'
            }}
            <ArrowUpRight />
          </a>
          <span v-else class="warn">财报待补</span>
          <div class="ratios" v-if="r.report?.period">
            <div
              v-for="(value, key) in {
                营收同比: r.report.salesYoY,
                净利同比: r.report.profitYoY,
                ROE: r.report.roe,
              }"
              :key="key"
            >
              <small>{{ key }}</small>
              <b>{{ pct(value, 1, true, key !== 'ROE') }}</b>
            </div>
          </div>
        </div>
        <div class="documents">
          <div
            class="document"
            v-for="{ key, name, record } in r.sources"
            :key="key"
            :class="{ priority: record?.priority }"
          >
            <span :title="leadState(record)" class="tag">
              {{ record?.priority ? '待核 · ' : '' }}{{ name }}
            </span>
            <a
              v-if="record?.lead"
              class="cut"
              :title="record.lead.source + ' · ' + record.lead.day + ' · ' + record.lead.title"
              :href="safeLink(record.lead.url)"
              rel="noopener noreferrer"
              target="_blank"
            >
              <time>{{ shortDate(record.lead.day) }}</time>
              {{ record.lead.title }}
            </a>
            <small v-else>{{ leadState(record) }}</small>
          </div>
          <div v-if="r.companies.length" class="document">
            <span class="tag">日程</span>
            <a
              :href="safeLink(r.companies[0].url)"
              target="_blank"
              rel="noopener noreferrer"
              class="cut"
              :title="r.companies.map((e) => e.day + ' ' + e.title + ' · ' + e.source).join(' / ')"
            >
              <time>{{ shortDate(r.companies[0].day) }}</time>
              {{ r.companies[0].title }}
            </a>
          </div>
          <button
            v-if="r.gap"
            class="gap-note"
            @click="
              openStock(
                r.p.market,
                r.p.symbol,
                r.gaps[0].startsWith('财报') || r.gaps[0].startsWith('缺少') ? 'facts' : 'news',
                g.h,
              )
            "
            :title="r.gaps.join(' · ')"
          >
            {{ r.gaps.join(' · ') }}
          </button>
          <button v-else class="more-links no-print" @click="openStock(r.p.market, r.p.symbol, 'news', g.h)">
            全部公告与新闻
            <ArrowUpRight />
          </button>
        </div>
        <div class="external">
          <a
            v-if="r.driver"
            class="indicator"
            :href="safeLink(r.driver.url)"
            target="_blank"
            rel="noopener noreferrer"
            :title="r.driver.source + ' · ' + r.driver.period"
          >
            {{ indicatorText(r.driver) }}
            <small>{{ r.driver.period }}</small>
            <ArrowUpRight />
          </a>
          <small v-else>未匹配行业指标</small>
          <a
            v-if="r.policy"
            :href="safeLink(r.policy.url)"
            class="cut"
            target="_blank"
            rel="noopener noreferrer"
            :title="r.policy.day + ' · ' + r.policy.source + ' · ' + r.policy.title"
          >
            <time>{{ shortDate(r.policy.day) }}</time>
            {{ r.policy.source }} · {{ r.policy.title }}
          </a>
          <p>{{ r.p.industry?.question || '行业映射不足，核实公司主业与收入构成。' }}</p>
        </div>
      </article>
      <footer>
        <span>验证提示 · {{ g.diagnostic.notes.join('。') || '过往结果不能保证未来表现' }}。</span>
        <small>
          标题待核按近 21
          天风险词、监管主题或董事会通知标注。行业与政策仅按主题匹配。日期按来源所在地，日程可能变动。点击链接核对原文。
        </small>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.reading-list .print-only {
  display: none;
}
.reading-list {
  gap: 16px;
}
.reading-toolbar {
  gap: 10px;
}
.reading-toolbar .tabs {
  border: 0;
}
.reading-toolbar .tabs span {
  margin-left: 3px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.reading-guide {
  color: var(--sub);
  font-size: 12px;
  margin-top: -5px;
}
.reading-guide summary {
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.reading-guide p {
  margin-top: 6px;
  line-height: 1.7;
  max-width: 95ch;
}
.reading-guide svg {
  width: 15px;
  height: 15px;
}
.reading-sheet {
  --gutter: 20px;
  container-type: inline-size;
}
.reading-sheet header {
  padding: 17px var(--gutter);
  gap: 7px;
}
.reading-sheet h3 i {
  background: var(--blue);
  width: 5px;
  height: 16px;
  border-radius: 5px;
}
.reading-sheet h3 .long {
  background: var(--accent);
}
.reading-sheet small,
.reading-sheet time {
  font-size: 12px;
  color: var(--sub);
  font-weight: 450;
}
.reading-sheet small.warn {
  color: var(--gold);
}
.reading-columns {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 2.45fr) minmax(0, 3.55fr) minmax(0, 2.7fr);
  gap: var(--gutter);
  padding-inline: var(--gutter);
}
.reading-head {
  padding-block: 11px;
  background: var(--flat);
  font-size: 12px;
  color: var(--sub);
  font-weight: 550;
}
.reading-row {
  font-size: 13px;
  line-height: 1.5;
  padding-block: 16px;
  border-top: 1px solid var(--line);
  color: var(--text);
  overflow-wrap: anywhere;
}
.reading-row:hover {
  background: var(--hover);
}
.reading-row > div {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}
.reading-row svg {
  display: inline-block;
  width: 13px;
  height: 13px;
  vertical-align: middle;
}
.reading-row a {
  max-width: 100%;
  color: var(--text);
}
.reading-row a:hover,
.reading-row button:hover {
  color: var(--brand);
  text-decoration: underline;
}
.identity .company {
  font-weight: 650;
  color: var(--ink);
  font-size: 14px;
  text-align: left;
}
.identity strong {
  color: var(--brand);
}
.financial .relative {
  display: flex;
  flex-direction: column;
}
.financial .relative span + span {
  font-size: 12px;
  color: var(--sub);
  font-weight: 450;
}
.financial p {
  font-weight: 550;
  color: var(--ink);
}
.financial a {
  color: var(--sub);
  font-size: 12px;
}
.financial .warn,
.documents .gap-note {
  color: var(--gold);
}
.ratios {
  display: flex;
  justify-content: space-between;
  gap: 4px;
  width: 100%;
  max-width: 260px;
  flex-wrap: wrap;
}
.ratios b {
  display: block;
  font-weight: 590;
}
.documents .document {
  display: flex;
  align-items: baseline;
  gap: 7px;
  max-width: 100%;
  line-height: 1.65;
}
.documents .tag {
  background: var(--flat);
  color: var(--sub);
  border-radius: 4px;
  padding: 1px 5px;
  white-space: nowrap;
  font-size: 11px;
}
.documents .priority .tag {
  color: var(--gold);
  background: var(--gold-bg);
}
.reading-row time {
  margin-right: 2px;
  white-space: nowrap;
}
.reading-row .cut {
  min-width: 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.more-links,
.gap-note {
  font-size: 12px;
  text-align: left;
  color: var(--brand);
  line-height: 1.5;
}
.external .indicator {
  color: var(--brand);
  font-weight: 560;
}
.external p,
.external .cut {
  font-size: 12px;
}
.external p {
  color: var(--sub);
  line-height: 1.6;
}
.reading-sheet footer {
  border-top: 1px solid var(--edge);
  padding: 12px var(--gutter);
  font-size: 12px;
  line-height: 1.6;
  color: var(--text);
}
.reading-sheet footer small {
  display: block;
}
@media screen {
  @container (max-width:960px) {
    .reading-head {
      display: none;
    }
    .reading-row {
      grid-template-columns: minmax(112px, 1fr) minmax(0, 2.25fr) minmax(0, 3fr);
      gap: 12px;
    }
    .external {
      grid-column: 2/4;
    }
    .reading-row .external {
      flex-direction: row;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 5px 12px;
    }
    .external p {
      width: 100%;
    }
  }
  @container (max-width:630px) {
    .reading-row {
      grid-template-columns: minmax(100px, 1fr) minmax(0, 2fr);
    }
    .external,
    .documents {
      grid-column: 1/-1;
    }
    .reading-row {
      --gutter: 14px;
    }
  }
  @container (max-width:385px) {
    .reading-row {
      display: flex;
      flex-direction: column;
    }
    .reading-row .identity {
      flex-direction: row;
      flex-wrap: wrap;
      align-items: center;
      gap: 4px 12px;
    }
  }
}
@media print {
  .reading-list .print-only {
    display: block;
  }
  .reading-list {
    display: block;
  }
  .reading-sheet {
    container-type: normal;
    --gutter: 12px;
    break-inside: auto;
  }
  .reading-sheet + .reading-sheet {
    break-before: page;
  }
  .reading-sheet header,
  .reading-head,
  .reading-row,
  .reading-sheet footer {
    break-inside: avoid;
  }
  .reading-sheet header {
    padding-block: 11px;
  }
  .reading-sheet h3 {
    font-size: 12pt;
  }
  .reading-head {
    padding-block: 7px;
  }
  .financial .relative {
    gap: 1px;
    line-height: 1.32;
  }
  .financial .relative span + span {
    font-size: 8.4pt;
  }
  .reading-row {
    font-size: 9pt;
    padding-block: 7px;
    line-height: 1.42;
  }
  .reading-row > div {
    gap: 3px;
  }
  .reading-sheet .identity .company {
    font-size: 10pt;
  }
  .reading-sheet :is(small, time, .pill, .cut, .indicator, .gap-note, .tag, .external p, .financial a) {
    font-size: 8.4pt;
    line-height: 1.45;
  }
  .reading-sheet .reading-row .cut {
    -webkit-line-clamp: 2;
  }
  .reading-sheet footer {
    font-size: 8.4pt;
    padding-block: 9px;
  }
}
</style>
