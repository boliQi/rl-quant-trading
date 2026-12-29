<script setup lang="ts">
import { computed } from 'vue'
import { Clock3 } from '@lucide/vue'
import { home, go, market } from '../state'
import { markets, benchmarks, num, pct, shortDate, tone } from '../format'
import type { MarketData } from '../types'
import Sparkline from './Sparkline.vue'
const items = computed(() => markets.map((m) => home.value!.markets[m]))
function phase(d: MarketData) {
  return d.stale ? '待更新' : d.coverage?.provisional ? '待核对' : d.clock.state
}
function hint(d: MarketData) {
  const local = d.clock.local
  const clock = '当地 ' + shortDate(local) + ' ' + local.slice(11, 16) + ' · ' + d.clock.state
  return clock + (d.id ? '。指数与涨跌家数为 ' + d.asOf + ' 收盘数据。' : '')
}
</script>
<template>
  <section class="markets" aria-label="切换研究市场">
    <button
      v-for="d in items"
      :key="d.market"
      :aria-pressed="d.market === market"
      :class="['market-card card', { chosen: d.market === market }]"
      :title="hint(d)"
      @click="go('home', d.market)"
    >
      <div class="between">
        <div class="rows idx-name">
          <strong>{{ d.name }}</strong>
          <i class="split-line"></i>
          <span>{{ benchmarks[d.market] }}</span>
        </div>
        <div
          class="rows idx-session"
          :class="{ warn: d.stale || d.coverage?.provisional, live: phase(d) === '交易中' }"
        >
          <time v-if="d.id" :datetime="d.asOf">{{ shortDate(d.asOf) }} 收盘</time>
          <span v-if="phase(d) !== '已收盘' || !d.id" class="state">
            <i />
            {{ phase(d) }}
          </span>
        </div>
      </div>
      <div v-if="d.id" class="idx-body">
        <div>
          <div class="price">{{ num(d.index.price) }}</div>
          <div :class="['idx-move', tone(d.index.r1)]">
            <span class="idx-pct">
              <i v-if="d.index.r1" :class="{ decline: d.index.r1 < 0 }"></i>
              {{ pct(d.index.r1) }}
            </span>
            <span class="point-move">
              {{ num(d.index.price - d.index.price / (1 + d.index.r1), 2, true) }}
            </span>
          </div>
        </div>
        <Sparkline
          class="idx-chart"
          title="近 40 个交易日收盘走势"
          :class="tone(d.index.r1)"
          :values="d.index.series.slice(-40).map((v) => v[1])"
        />
      </div>
      <div v-else class="rows idx-body">
        <Clock3 />
        等待首次更新
      </div>
      <div
        v-if="d.id && d.breadth.count"
        class="idx-breadth"
        :title="
          '上涨 ' +
          num(d.breadth.up, 0) +
          ' · 平盘 ' +
          num(d.breadth.flat, 0) +
          ' · 下跌 ' +
          num(d.breadth.down, 0)
        "
      >
        <span class="up">涨 {{ num(d.breadth.up, 0) }}</span>
        <div class="idx-track" aria-hidden="true">
          <i :style="{ flex: d.breadth.up }"></i>
          <i :style="{ flex: d.breadth.flat }"></i>
          <i :style="{ flex: d.breadth.down }"></i>
        </div>
        <span class="down">跌 {{ num(d.breadth.down, 0) }}</span>
      </div>
      <div
        v-if="d.id"
        class="mobile-session"
        :class="{ warn: d.stale || d.coverage?.provisional, live: phase(d) === '交易中' }"
      >
        <time :datetime="d.asOf">{{ shortDate(d.asOf) }} 收</time>
        <span v-if="phase(d) !== '已收盘'">{{ phase(d) === '午间休市' ? '午休' : phase(d) }}</span>
      </div>
    </button>
  </section>
</template>
<style scoped>
.markets {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space);
}
.market-card {
  display: flex;
  flex-direction: column;
  text-align: left;
  padding: 15px 20px 13px;
  position: relative;
  box-shadow: var(--shadow);
}
.idx-breadth {
  display: flex;
  gap: 10px;
  align-items: center;
  width: 100%;
  margin-top: 10px;
  font-size: 11.5px;
  line-height: 16px;
  font-weight: 510;
  white-space: nowrap;
}
.idx-track {
  display: flex;
  flex: 1;
  gap: 2px;
  height: 5px;
  border-radius: 4px;
  overflow: hidden;
  opacity: 0.84;
}
.idx-track i {
  background: var(--muted);
}
.idx-track i:first-child {
  background: var(--up);
}
.idx-track i:last-child {
  background: var(--down);
}
.market-card > .between {
  width: 100%;
  gap: 6px;
}
.market-card:hover {
  border-color: var(--brand-edge);
  box-shadow: 0 3px 9px #16343808;
}
.market-card.chosen {
  border-color: var(--brand);
  box-shadow:
    0 0 0 0.5px var(--brand),
    0 4px 12px #1f756a09;
  background: linear-gradient(110deg, var(--brand-faint), var(--surface) 82%);
}
.idx-name {
  white-space: nowrap;
  gap: 10px;
  font-size: 13px;
  color: var(--sub);
}
.idx-name strong {
  font-size: 16px;
  line-height: 22px;
}
.chosen .idx-name strong {
  color: var(--brand);
}
.idx-name .split-line {
  height: 12px;
  background: var(--edge);
}
.idx-session {
  font-size: 11.5px;
  color: var(--sub);
  gap: 9px;
  white-space: nowrap;
}
.idx-session .state {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: 540;
}
.state i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}
.live .state,
.mobile-session.live span {
  color: var(--brand);
  font-weight: 620;
}
.live .state i {
  box-shadow: 0 0 0 3px var(--brand-bg);
}
.idx-session.warn {
  color: var(--gold);
}
.mobile-session {
  display: none;
}
.idx-body {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  width: 100%;
  margin-top: 9px;
  min-height: 56px;
}
.price {
  font-size: clamp(24px, 1.9vw, 32px);
  color: var(--ink);
  font-weight: 655;
  letter-spacing: -0.9px;
  line-height: 1.2;
}
.idx-move,
.idx-pct {
  font-size: 13px;
  line-height: 20px;
  font-weight: 590;
  display: flex;
  align-items: center;
  gap: 11px;
}
.idx-move {
  margin-top: 6px;
  white-space: nowrap;
}
.idx-pct {
  gap: 5px;
}
.idx-pct i {
  width: 0;
  height: 0;
  border-left: 4.5px solid transparent;
  border-right: 4.5px solid transparent;
  border-bottom: 6.5px solid currentColor;
}
.idx-pct i.decline {
  transform: rotate(180deg);
}
.point-move {
  font-size: 12px;
  font-weight: 480;
}
.idx-chart {
  height: 60px;
  width: 46%;
  min-width: 70px;
  max-width: 230px;
  margin-left: auto;
  margin-bottom: 1px;
}
@media (max-width: 1360px) {
  .market-card {
    padding: 12px 17px 11px;
  }
  .idx-name {
    gap: 8px;
  }
  .idx-body {
    min-height: 56px;
    margin-top: 6px;
  }
  .idx-chart {
    height: 53px;
  }
}
@media (max-width: 1160px) {
  .idx-chart {
    width: 39%;
  }
  .idx-session {
    font-size: 11px;
  }
  .idx-name {
    font-size: 12px;
  }
  .market-card {
    padding: 14px;
  }
  .idx-name strong {
    font-size: 15px;
  }
}
@media (max-width: 960px) and (min-width: 701px) {
  .idx-session {
    flex-direction: column;
    align-items: flex-end;
    justify-content: center;
    line-height: 1.32;
    gap: 2px;
    min-height: 32px;
  }
}
@media (max-width: 880px) {
  .idx-breadth {
    font-size: 11px;
    gap: 5px;
  }
  .market-card {
    padding: 13px;
  }
  .idx-chart {
    width: 35%;
    min-width: 54px;
  }
  .point-move {
    display: none;
  }
}
@media (max-width: 700px) {
  .mobile-session {
    display: flex;
    width: 100%;
    min-width: 0;
    justify-content: space-between;
    gap: 2px;
    align-items: center;
    margin-top: 6px;
    color: var(--sub);
    font-size: clamp(10px, 2.85vw, 12px);
    line-height: 1.35;
    white-space: nowrap;
  }
  .mobile-session.warn {
    color: var(--gold);
  }
  .idx-breadth span {
    display: none;
  }
  .idx-breadth {
    margin-top: 7px;
  }
  .idx-track {
    height: 4px;
  }
  .markets {
    gap: 8px;
  }
  .market-card {
    padding: 11px 9px;
  }
  .idx-session,
  .idx-name .split-line,
  .idx-chart {
    display: none;
  }
  .idx-name {
    flex-direction: column;
    gap: 2px;
    align-items: flex-start;
    font-size: 11px;
  }
  .idx-body {
    margin-top: 7px;
    min-height: 0;
  }
  .idx-name strong {
    font-size: 14px;
  }
  .price {
    font-size: clamp(14px, 3.9vw, 21px);
    letter-spacing: -0.4px;
  }
  .idx-move {
    margin-top: 4px;
  }
  .idx-pct {
    font-size: 11.5px;
    gap: 3px;
  }
}
@media (max-width: 359px) {
  .mobile-session {
    flex-wrap: wrap;
    font-size: 9.5px;
    gap: 2px;
  }
}
</style>
