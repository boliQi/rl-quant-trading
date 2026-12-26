<script setup lang="ts">
import { ArrowUpRight, FileText, Newspaper, Landmark, ChevronRight } from '@lucide/vue'
import { eventTime, newsNames, safeLink, dt } from '../format'
import { openStock } from '../state'
import type { News, Market } from '../types'
defineProps<{ items: News[]; m: Market; tickers?: boolean }>()
</script>
<template>
  <div class="events">
    <article v-for="(e, i) in items" :key="e.url + e.symbol + i" class="event-line">
      <div class="event-meta rows wrap">
        <span class="pill" :class="e.kind === 'policy' ? 'blue' : e.kind === 'filing' ? 'positive' : ''">
          <FileText v-if="e.kind === 'filing'" />
          <Landmark v-else-if="e.kind === 'policy'" />
          <Newspaper v-else />
          {{ newsNames[e.kind] }}
        </span>
        <button v-if="e.symbol && tickers" class="link" @click="openStock(m, e.symbol, 'news')">
          {{ e.name || e.symbol }}
          <ChevronRight />
        </button>
        <span v-if="e.subject && e.subject !== '其他'">{{ e.subject }}</span>
        <span>{{ e.source }}</span>
        <span :title="'本机采集 ' + dt(e.observed, true)">{{ eventTime(e) }}</span>
        <span v-if="e.level !== 'info'" class="pill" :class="e.level === 'hold' ? 'negative' : 'caution'">
          {{ e.level === 'hold' ? '风险词 · 暂停' : '待复核' }}
        </span>
      </div>
      <a :href="safeLink(e.url)" target="_blank" rel="noopener noreferrer" :title="e.title">
        <span>{{ e.title }}</span>
        <ArrowUpRight />
      </a>
      <small v-if="e.category && e.category !== e.title" class="ellipsis">{{ e.category }}</small>
    </article>
    <div v-if="!items.length" class="empty">
      <Newspaper />
      当前范围没有匹配的资讯
    </div>
  </div>
</template>
<style scoped>
.event-line {
  border-bottom: 1px solid var(--line);
  padding: 15px 0;
}
.event-line:last-child {
  border-bottom: 0;
}
.event-meta {
  font-size: 12px;
  color: var(--sub);
  gap: 7px 12px;
}
.event-meta .link {
  font-size: 12px;
}
.event-meta .pill {
  padding: 2px 7px;
}
.event-line > a {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
  color: var(--ink);
  margin-top: 7px;
  font-size: 14px;
  font-weight: 535;
  line-height: 1.68;
  word-break: break-word;
}
.event-line > a .lucide {
  color: var(--muted);
  width: 16px;
  height: 16px;
  margin-top: 4px;
}
.event-line > a:hover,
.event-line > a:hover .lucide {
  color: var(--brand);
}
.event-line small {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-size: 11.5px;
}
</style>
