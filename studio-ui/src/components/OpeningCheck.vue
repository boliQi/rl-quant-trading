<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ArrowUpRight,
  CalendarDays,
  ChevronDown,
  Clock3,
  FileSearch,
  ListChecks,
  RefreshCw,
} from '@lucide/vue'
import { dt, horizonName, num, safeLink, shortDate } from '../format'
import { go, openStock } from '../state'
import type { Horizon, Market, MarketData, OpeningCheck } from '../types'

const props = defineProps<{ books: MarketData[] }>()
const expanded = ref<Market>()
const items = computed(() => props.books.flatMap((d) => (d.preopen ? [{ ...d, preopen: d.preopen }] : [])))
const current = computed(() => items.value.find((d) => d.market === expanded.value))
const check = computed(() => current.value?.preopen)
const labels = {
  stale: '行情待更新',
  provisional: '收盘待核对',
  closed: '窗口已过',
  unverified: '日历待核对',
  ready: '盘前',
}
const changes = { added: '新入选', removed: '未再入选', resized: '股数变化', rescored: '评分变化' }
const count = (r: OpeningCheck) => r.missing.length + r.filings.length + r.upcoming.length
const diffCount = (r: OpeningCheck) => r.changes.reduce((sum, v) => sum + v.rows.length, 0)
const spreads: Horizon[] = ['5', '63']
function toggle(m: Market) {
  expanded.value = expanded.value === m ? undefined : m
}
</script>
<template>
  <section v-if="items.length" class="card opening-check">
    <div class="opening-bar">
      <div>
        <h3 class="title-icon">
          <ListChecks />
          盘前检查
        </h3>
        <small>观察开盘 · 北京时间</small>
      </div>
      <button
        v-for="d in items"
        :key="d.market"
        class="slot"
        :class="{ selected: expanded === d.market }"
        :aria-label="d.name + '盘前检查'"
        :aria-expanded="expanded === d.market"
        @click="toggle(d.market)"
      >
        <div>
          <div class="rows">
            <strong>{{ d.name }}</strong>
            <span :class="{ warn: d.preopen.status !== 'ready' }">
              {{ d.preopen.status === 'ready' ? dt(d.preopen.opening) : labels[d.preopen.status] }}
            </span>
          </div>
          <small>
            {{ count(d.preopen) }} 项核对
            <span v-if="diffCount(d.preopen)">· {{ diffCount(d.preopen) }} 项变化</span>
            <template v-else>· {{ d.preopen.monitored }} 只跟踪</template>
          </small>
        </div>
        <ChevronDown :class="{ upward: expanded === d.market }" />
      </button>
    </div>
    <div class="opening-body" v-if="current && check">
      <div class="between wrap summary">
        <div class="rows wrap">
          <Clock3 />
          <b>{{ current.name }} · {{ labels[check.status] }}</b>
          <span>当地 {{ dt(check.opening, true, current.timezone) }}</span>
          <span>北京 {{ dt(check.opening, true) }}</span>
        </div>
        <button class="link" @click="go('events', current.market)">
          查看信息追踪
          <ArrowUpRight />
        </button>
      </div>
      <p class="hint caution" v-if="check.status !== 'ready'">
        本期观察窗口不可用，请核对最新完整收盘和交易日历。已过开盘时不沿用旧价格带，也不将模拟股数归零计作计划变化。
      </p>
      <div class="overview">
        <article v-for="h in spreads" :key="h">
          <div class="between">
            <b>{{ horizonName(h) }} · {{ h }} 日</b>
            <strong>
              {{ current.plans[h].items.filter((p) => p.sizing.shares > 0).length }} /
              {{ current.plans[h].items.length }} 只模拟
            </strong>
          </div>
          <p>
            {{
              current.plans[h].diagnostic.notes.slice(0, 2).join('。') ||
              '仅在开盘落入区间、复核无异常时纳入模拟。'
            }}
          </p>
        </article>
      </div>
      <div class="columns">
        <section>
          <h4 class="title-icon">
            <FileSearch />
            公告核对
            <small>持仓 · 计划 · 自选</small>
          </h4>
          <p>
            跟踪 {{ check.monitored }} 只。近 7 天 {{ check.filings.length }} 条公告需查看原文，{{
              check.missing.length
            }}
            只公告未完成逐股核对或使用了回退缓存。
          </p>
          <div class="scroller">
            <div v-for="e in check.filings" :key="e.symbol + e.url + e.title" class="notice">
              <div class="rows wrap">
                <button class="link" @click="openStock(current.market, e.symbol, 'news')">
                  {{ e.name }}
                </button>
                <small>{{ e.roles.join(' · ') }} · {{ shortDate(e.day) }}</small>
              </div>
              <a :href="safeLink(e.url)" target="_blank" rel="noopener noreferrer">
                {{ e.title }}
                <ArrowUpRight />
              </a>
            </div>
            <div v-for="e in check.missing" :key="e.symbol" class="notice between wrap">
              <button
                class="link"
                :disabled="!e.available"
                @click="openStock(current.market, e.symbol, 'news')"
              >
                {{ e.name }}
              </button>
              <small>
                {{ e.roles.join(' · ') }} ·
                {{ !e.available ? '名录已缺失' : e.fallback ? '回退缓存' : '待逐股查询' }}
              </small>
            </div>
          </div>
          <p v-if="!check.filings.length && !check.missing.length">
            未发现需优先查看的标题。标题筛选可能遗漏信息，开盘前仍需复核最新公告。
          </p>
        </section>
        <section>
          <h4 class="title-icon">
            <CalendarDays />
            近期日程
            <small>含今天的 7 个自然日</small>
          </h4>
          <p>按来源所在地日期显示。业绩、董事会、除权除息及宏观数据发布时间可能变更。</p>
          <div class="scroller">
            <div v-for="e in check.upcoming" :key="e.day + e.symbol + e.title + e.source" class="notice">
              <div class="rows wrap">
                <button v-if="e.symbol" class="link" @click="openStock(current.market, e.symbol, 'news')">
                  {{ e.name }}
                </button>
                <small>
                  {{ shortDate(e.day) }} · {{ e.source
                  }}{{ e.timezone === 'America/New_York' ? ' · 美东' : '' }}{{ e.estimated ? ' · 预估' : '' }}
                </small>
              </div>
              <a :href="safeLink(e.url)" target="_blank" rel="noopener noreferrer">
                {{ e.title }}
                <ArrowUpRight />
              </a>
            </div>
          </div>
          <p v-if="!check.upcoming.length">当前来源未返回这段时间的相关日程。</p>
        </section>
      </div>
      <section v-if="check.status === 'ready'" class="deltas">
        <h4 class="title-icon">
          <RefreshCw />
          计划变化
          <small>对照开盘前首次发布的方案</small>
        </h4>
        <p v-if="!check.changes.length">
          暂无可对照的更早首版。首次发布后，后续更新会显示入选、退出、评分及模拟股数变化。
        </p>
        <template v-else>
          <p>
            候选退出不代表卖出。偏好设置、持仓、资料和市场变化均会改变模拟结果，旧方案仍在「计划复盘」中保留。
          </p>
          <details v-for="b in check.changes" :key="b.horizon + b.day">
            <summary>
              <span>{{ horizonName(b.horizon) }} · {{ b.sameDay ? '当日' : b.day }}首版</span>
              <small>
                保留 {{ b.retained }} 只 · {{ b.rows.length }} 项变化{{ b.budgetChanged ? ' · 预算变化' : ''
                }}{{ b.modelChanged ? ' · 方法变化' : '' }}
              </small>
            </summary>
            <p v-if="b.previousRated != null && b.currentRated != null && b.previousRated !== b.currentRated">
              参与评分的股票从 {{ num(b.previousRated, 0) }} 只变为
              {{ num(b.currentRated, 0) }} 只。名单或名次变化也可能来自可用行情范围变化。
            </p>
            <article class="diff" v-for="v in b.rows" :key="v.symbol">
              <button
                class="link"
                :disabled="!v.available"
                @click="openStock(current.market, v.symbol, 'plan', b.horizon)"
              >
                {{ v.name }} · {{ v.symbol }}
              </button>
              <span>{{ changes[v.kind] }}</span>
              <span>评分 {{ num(v.oldScore, 1) }} → {{ num(v.score, 1) }}</span>
              <span>股数 {{ num(v.before, 0) }} → {{ num(v.after, 0) }}</span>
              <small v-if="v.reason">{{ v.reason }}</small>
            </article>
            <p v-if="!b.rows.length">名单、评分和模拟股数无变化。</p>
          </details>
        </template>
      </section>
    </div>
  </section>
</template>
<style scoped>
.opening-check {
  overflow: hidden;
}
.opening-bar {
  display: flex;
  align-items: stretch;
  gap: 8px;
  padding: 9px 13px;
}
.opening-bar > div {
  padding: 8px 16px 8px 8px;
  align-self: center;
}
h3 {
  font-size: 14px;
  margin: 0 0 3px;
}
.slot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  flex: 1;
  text-align: left;
  padding: 8px 14px;
  border-radius: 8px;
  position: relative;
}
.slot::before {
  content: '';
  position: absolute;
  left: -4px;
  width: 1px;
  height: 30px;
  background: var(--edge);
}
.slot.selected,
.slot:hover {
  background: var(--brand-faint);
  color: var(--brand);
}
.slot strong {
  color: var(--ink);
  font-size: 14px;
}
.slot span {
  font-variant-numeric: tabular-nums;
  font-weight: 540;
  font-size: 13px;
}
.slot .lucide {
  width: 15px;
  color: var(--sub);
}
.slot small,
.opening-bar > div small {
  display: block;
  margin-top: 4px;
}
.slot small span {
  font: inherit;
  color: var(--brand);
}
.upward {
  transform: rotate(180deg);
}
.opening-body {
  border-top: 1px solid var(--edge);
  padding: 19px 22px 21px;
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
}
.opening-body p {
  font-size: 12px;
  line-height: 1.75;
  color: var(--sub);
  margin: 6px 0 0;
}
.opening-body .hint {
  color: var(--gold);
  margin: 0;
}
.summary {
  gap: 10px;
}
.summary > div {
  font-size: 12px;
  color: var(--sub);
  gap: 12px;
}
.summary b {
  color: var(--ink);
  font-size: 14px;
}
.summary .lucide {
  color: var(--brand);
  width: 16px;
}
.columns,
.overview {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 22px;
}
.overview > article {
  background: var(--brand-faint);
  padding: 14px 16px;
  border-radius: 9px;
  font-size: 13px;
}
.overview strong {
  color: var(--brand);
  font-size: 12px;
}
h4 {
  font-size: 14px;
  color: var(--ink);
  margin: 0;
}
small {
  color: var(--sub);
  font-size: 12px;
  font-weight: 400;
}
.scroller {
  max-height: 256px;
  overflow-y: auto;
}
.notice {
  border-top: 1px solid var(--line);
  padding: 10px 0 5px;
  margin-top: 8px;
}
.notice a {
  font-size: 13px;
  color: var(--text);
  line-height: 1.65;
  display: block;
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.notice a:hover {
  color: var(--brand);
}
.notice a .lucide {
  display: inline-block;
  width: 13px;
  height: 13px;
  vertical-align: middle;
}
.deltas {
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
details {
  margin-top: 9px;
  border: 1px solid var(--edge);
  border-radius: 8px;
  padding: 0 14px;
}
summary {
  cursor: pointer;
  line-height: 1.9;
  padding: 8px 0;
  font-size: 13px;
  font-weight: 560;
}
summary small {
  margin-left: 10px;
}
.diff {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 18px;
  font-size: 12px;
  border-top: 1px solid var(--line);
  padding: 10px 0;
}
.diff > button {
  min-width: 164px;
  text-align: left;
}
.diff span {
  min-width: 96px;
}
details p {
  padding-bottom: 9px;
}
@media (max-width: 1050px) {
  .opening-bar {
    flex-wrap: wrap;
  }
  .opening-bar > div {
    flex: 1 0 100%;
    display: flex;
    gap: 12px;
    align-items: center;
    padding: 2px 7px;
  }
  .opening-bar > div small {
    margin: 0;
  }
  .slot {
    padding: 8px 9px;
  }
  .slot:first-of-type::before {
    display: none;
  }
}
@media (max-width: 720px) {
  .opening-bar {
    display: grid;
    gap: 2px;
  }
  .slot::before {
    display: none;
  }
  .slot > div {
    display: flex;
    flex: 1;
    align-items: center;
    justify-content: space-between;
  }
  .slot .rows {
    gap: 6px;
  }
  .slot small {
    font-size: 11px;
    margin: 0;
  }
  .slot span {
    font-size: 12px;
  }
  .columns,
  .overview {
    grid-template-columns: minmax(0, 1fr);
    gap: 15px;
  }
  .opening-body {
    padding: 16px;
  }
  .slot strong {
    font-size: 13px;
  }
}
</style>
