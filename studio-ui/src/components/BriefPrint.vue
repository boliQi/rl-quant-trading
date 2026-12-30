<script setup lang="ts">
import { computed } from 'vue'
import { type BriefReport, gate, px, signed, tenor, timestamp, windows } from '../pocket'
const props = defineProps<{ report: BriefReport }>()
const pages = computed(() =>
  props.report.markets.flatMap((m) =>
    windows.map((h) => ({
      m,
      h,
      group: m.groups[h],
      now: Date.parse(props.report.created),
      highlights: [...m.groups[h].notes, ...m.risk.reasons].slice(0, 1).join(' '),
    })),
  ),
)
</script>
<template>
  <Teleport to="body">
    <div class="pocket-paper">
      <section v-for="({ m, h, group, now, highlights }, i) in pages" :key="m.market + h" class="brief-sheet">
        <header>
          <div>
            <b>知衡投研 / 随身简报</b>
            <span>{{ m.asOf }} 收盘 · {{ m.currency }}</span>
          </div>
          <h1>
            {{ m.name }}
            <span>{{ tenor(h) }}</span>
          </h1>
          <div>
            <span>
              {{ m.index.name }} {{ m.index.price.toFixed(2) }}　{{
                signed(m.index.r1 == null ? null : m.index.r1 * 100)
              }}
            </span>
            <span>{{ m.risk.state }}　{{ m.rated.toLocaleString() }} 只评分</span>
          </div>
        </header>
        <p class="digest">
          {{
            m.stale
              ? '行情已过期，请重新生成。'
              : highlights || '先核对最新公告和财报，开盘越过区间即放弃本次模拟。'
          }}
        </p>
        <article v-for="p in group.items" :key="p.symbol">
          <div>
            <b class="company">{{ p.name }}</b>
            <small>{{ p.symbol }}</small>
            <strong>{{ px(p.price, m.market) }}</strong>
            <span :class="{ paused: gate(p, now, m) !== '模拟候选' }">{{ gate(p, now, m) }}</span>
          </div>
          <div class="numbers">
            <span>
              开盘区间
              <b>{{ px(p.levels.low, m.market) }} - {{ px(p.levels.high, m.market) }}</b>
            </span>
            <span>
              失效
              <b>{{ px(p.levels.invalid, m.market) }}</b>
            </span>
            <span>
              复核
              <b>{{ px(p.levels.review, m.market) }}</b>
            </span>
          </div>
          <p>
            <b>评分 {{ p.score.toFixed(1) }}</b>
            　{{ p.blockers.find((v) => v !== highlights) || p.reason[0] || p.warnings[0] }}
          </p>
        </article>
        <p v-if="!group.items.length">该市场与周期暂无通过筛选的候选。</p>
        <footer>
          <p v-if="group.items.length">
            <b>计划日程</b>
            　开盘 {{ group.items[0].entry }}　结束 {{ group.items[0].expires }}
          </p>
          <p>
            交易所当地日期，仅当次开盘有效。默认模拟，不含个人仓位。
            <br />
            观察区间不保证成交，历史表现不预示收益。
          </p>
          <div>
            生成于 {{ timestamp(report.created) }}
            <b>{{ i + 1 }} / {{ pages.length }}</b>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
<style>
.pocket-paper {
  display: none;
}
@media print {
  @page pocket-sheet {
    size: 112mm 212mm;
    margin: 0;
    @bottom-left {
      content: none;
    }
    @bottom-right {
      content: none;
    }
  }
  html:has(.pocket-paper),
  body:has(.pocket-paper) {
    display: block !important;
    background: #fff !important;
    overflow: visible !important;
    height: auto !important;
    min-height: 0 !important;
    width: auto !important;
    min-width: 0 !important;
    padding: 0 !important;
    margin: 0 !important;
    color-scheme: light;
  }
  html:has(.pocket-paper) body > *:not(.pocket-paper) {
    display: none !important;
  }
  .pocket-paper {
    page: pocket-sheet;
    display: block;
    print-color-adjust: exact;
    -webkit-print-color-adjust: exact;
  }
  .brief-sheet {
    display: flex;
    flex-direction: column;
    font:
      12px/1.48 Arial,
      'Microsoft YaHei UI',
      'Microsoft YaHei',
      'PingFang SC',
      sans-serif;
    color: #193140;
    background: white;
    break-after: page;
    box-sizing: border-box;
    height: 211mm;
    padding: 6mm;
    letter-spacing: 0;
  }
  .brief-sheet:last-child {
    break-after: auto;
  }
  .brief-sheet p {
    margin: 0;
    line-height: 1.46;
  }
  .brief-sheet div {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 6px;
  }
  .brief-sheet header {
    padding: 12px 15px;
    color: #e7f2fa;
    background: #102b3f;
    border-radius: 9px;
  }
  .brief-sheet header b,
  .brief-sheet header div:first-child {
    color: #a1ddcf;
    font-size: 12px;
  }
  .brief-sheet h1 {
    font-size: 21px;
    line-height: 1.35;
    margin: 7px 0;
    color: white;
  }
  .brief-sheet h1 span {
    font-size: 17px;
    margin-left: 9px;
    font-weight: 550;
  }
  .brief-sheet .digest {
    background: #edf5f4;
    border-radius: 6px;
    margin: 9px 0 3px;
    padding: 7px 9px;
    color: #195752;
  }
  .brief-sheet article {
    padding: 10px 4px;
    border-bottom: 1px solid #cfdee2;
    break-inside: avoid;
  }
  .brief-sheet .company {
    font-size: 15px;
    max-width: 47%;
    overflow-wrap: anywhere;
  }
  .brief-sheet article div:first-child span {
    color: #006c62;
    font-size: 12px;
    font-weight: bold;
  }
  .brief-sheet article small {
    font-size: 11px;
    color: #415562;
  }
  .brief-sheet article strong {
    font-size: 15px;
    margin-left: auto;
  }
  .brief-sheet .numbers {
    margin: 4px 0;
    flex-wrap: wrap;
  }
  .brief-sheet .numbers b {
    font-size: 13px;
  }
  .brief-sheet article p {
    line-height: 1.58;
    color: #3c5462;
  }
  .brief-sheet article p b {
    color: #215987;
    font-weight: 550;
  }
  .brief-sheet article div:first-child span.paused {
    color: #99530c;
  }
  .brief-sheet b,
  .brief-sheet strong {
    color: inherit;
  }
  .brief-sheet header b {
    color: #a1ddcf;
  }
  .brief-sheet footer {
    margin-top: auto;
    padding: 10px 4px 0;
    color: #425967;
  }
  .brief-sheet footer p:first-child {
    margin-bottom: 4px;
    color: #193140;
  }
  .brief-sheet footer div {
    margin-top: 7px;
    color: #12675d;
    font-size: 11px;
  }
}
</style>
