<script setup lang="ts">
import { computed } from 'vue'
import { BellRing, ChevronRight, Newspaper, NotebookTabs } from '@lucide/vue'
import { num, shortDate } from '../format'
import { openStock } from '../state'
import { leadState, type ReadingEntry } from '../reading'
import type { PlanChange } from '../types'

const props = defineProps<{ item: ReadingEntry; previous?: PlanChange }>()
const change = computed(() => props.previous?.rows.find((r) => r.symbol === props.item.p.symbol))
const note = computed(() => {
  const c = change.value
  if (!props.previous) return '暂无可比的盘前首版'
  if (c?.kind === 'added') return '新入选 · 上期未列入'
  if (c?.oldScore != null && c.score != null && c.oldScore !== c.score)
    return '保留 · 评分 ' + num(c.oldScore, 1) + ' → ' + num(c.score, 1)
  return '保留 · 评分未变'
})
</script>
<template>
  <div class="candidate-check">
    <div
      class="between wrap change-note"
      :title="previous?.modelChanged ? '评分方法或版本已变更，分数需分别解读' : undefined"
    >
      <span>{{ previous ? '对比 ' + shortDate(previous.day) + ' 首版' : '上期对比' }}</span>
      <b>{{ note }}</b>
    </div>
    <small class="warn" v-if="previous?.modelChanged">本期方法或版本有变化，分数仅供参考</small>
    <button class="item" @click="openStock(item.p.market, item.p.symbol, 'facts')">
      <NotebookTabs />
      <span class="summary">
        <span class="between">
          <b>财报</b>
          <small :class="{ warn: !item.refs?.recent }">
            {{ item.report?.period ? item.report.period + ' ' + item.report.kind : '未取得报告' }}
          </small>
        </span>
        <span class="ellipsis">
          {{
            !item.refs?.recent
              ? '缺少近期报告'
              : item.report?.published
                ? '披露日 ' + item.report.published + ' · ' + (item.report.source || '查看基本面')
                : item.report?.resultsNotice
                  ? '业绩公告 ' + item.report.resultsNotice.day
                  : '披露日期待核对'
          }}
        </span>
      </span>
      <ChevronRight />
    </button>
    <button
      class="item"
      v-for="row in item.sources"
      :key="row.key"
      @click="openStock(item.p.market, item.p.symbol, 'news')"
      :title="row.record?.lead?.title || leadState(row.record)"
    >
      <BellRing v-if="row.key === 'filing'" />
      <Newspaper v-else />
      <span class="summary">
        <span class="between">
          <b>{{ row.name }}</b>
          <small :class="{ warn: row.record?.status !== 'checked' || row.record?.priority }">
            {{ row.record?.priority ? '优先核查 · ' : '' }}{{ leadState(row.record) }}
          </small>
        </span>
        <span class="ellipsis" v-if="row.record?.lead">
          {{ shortDate(row.record.lead.day) }} · {{ row.record.lead.title }}
        </span>
        <span v-else>{{ row.record?.status === 'checked' ? '当前来源未匹配到公司条目' : '信息待补充' }}</span>
      </span>
      <ChevronRight />
    </button>
    <button
      v-if="item.companies.length"
      class="upcoming ellipsis"
      :title="item.companies[0].title"
      @click="openStock(item.p.market, item.p.symbol, 'plan')"
    >
      {{ item.companies[0].estimated ? '预计' : '日程' }} {{ shortDate(item.companies[0].day) }} ·
      {{ item.companies[0].title }}
    </button>
  </div>
</template>
<style scoped>
.candidate-check {
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 5px;
  min-width: 0;
  font-size: 12px;
  color: var(--sub);
}
.change-note {
  background: var(--brand-bg);
  padding: 6px 9px;
  gap: 3px;
  border-radius: 7px;
  color: var(--brand);
}
.item {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  width: 100%;
  text-align: left;
  padding: 5px 0;
}
.item + .item {
  border-top: 1px solid var(--line);
}
.item:hover .summary span,
.item:hover b,
.item:hover svg,
.upcoming {
  color: var(--brand);
}
.summary {
  flex: 1;
  min-width: 0;
  line-height: 1.6;
}
.summary > span:last-child {
  display: block;
  font-size: 12px;
  margin-top: 2px;
}
.summary small {
  font-size: 11.5px;
}
.summary b {
  font-size: 13.5px;
  color: var(--text);
  font-weight: 580;
}
.item svg {
  width: 16px;
  height: 16px;
  color: var(--muted);
  flex-shrink: 0;
}
.upcoming {
  text-align: left;
}
</style>
