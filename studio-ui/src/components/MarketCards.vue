<script setup lang="ts">
import { computed } from 'vue'
import { Clock3 } from '@lucide/vue'
import { home, go, market } from '../state'
import { markets, benchmarks, num, pct, shortDate, tone } from '../format'
import Sparkline from './Sparkline.vue'
const items = computed(() => markets.map((m) => home.value!.markets[m]))
</script>
<template>
  <section class="markets" aria-label="切换研究市场">
    <button
      v-for="d in items"
      :key="d.market"
      :aria-pressed="d.market === market"
      :class="['market-card card', { chosen: d.market === market }]"
      @click="go('home', d.market)"
    >
      <div class="between">
        <div class="rows idx-name">
          <strong>{{ d.name }}</strong>
          <i class="split-line"></i>
          <span>{{ benchmarks[d.market] }}</span>
        </div>
        <div class="rows idx-session" :class="{ warn: d.stale }" :title="d.clock.local">
          <span v-if="d.id">{{ shortDate(d.asOf) }}</span>
          <span class="dot"></span>
          {{ d.stale ? '待更新' : d.clock.state }}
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
          :class="tone(d.index.r1)"
          :values="d.index.series.slice(-40).map((v) => v[1])"
        />
      </div>
      <div v-else class="rows idx-body">
        <Clock3 />
        等待首次更新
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
  padding: 17px 21px 16px;
  position: relative;
  box-shadow: var(--shadow);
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
  color: var(--muted);
  gap: 6px;
  white-space: nowrap;
}
.idx-session .dot {
  width: 3px;
  height: 3px;
}
.idx-body {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  width: 100%;
  margin-top: 12px;
  min-height: 62px;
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
    padding: 15px 17px 14px;
  }
  .idx-name {
    gap: 8px;
  }
  .idx-body {
    min-height: 56px;
    margin-top: 10px;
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
@media (max-width: 880px) {
  .market-card {
    padding: 13px;
  }
  .idx-session span {
    display: none;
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
</style>
