<script setup lang="ts">
import { computed, ref } from 'vue'
import { Plus, Star, StickyNote, Search, ArrowRight, ShieldAlert, RefreshCw, ChevronRight } from '@lucide/vue'
import { home, go, openStock, showSearch, watches, job, refresh } from '../state'
import { markets, labels, labelKey, num, pct, price, tone, dt } from '../format'
import { sortValue } from '../data'
import type { Market, Stock } from '../types'
import WatchButton from '../components/WatchButton.vue'
const filter = ref<Market | 'all'>('all')
const order = ref<'recent' | 'short' | 'long' | 'change'>('recent')
const search = ref('')
const watchNote = (r: Stock) => watches.value.get(labelKey(r.market, r.symbol))
const rows = computed(() => {
  const field = order.value
  const query = search.value.trim().toLowerCase()
  return markets
    .flatMap((m) => home.value?.markets[m].watch || [])
    .filter(
      (r) =>
        (filter.value === 'all' || r.market === filter.value) &&
        (!query ||
          [r.name, r.symbol, r.sector, watchNote(r)?.note, r.search].some((v) =>
            v?.toLowerCase().includes(query),
          )),
    )
    .sort((a, b) =>
      field === 'recent'
        ? (watchNote(b)?.updated || '').localeCompare(watchNote(a)?.updated || '')
        : sortValue(a[field], b[field]),
    )
})
const pending = computed(() => rows.value.filter((r) => !r.checked || r.alert).length)
function inspect(r: Stock) {
  refresh(r.market, 'inspect', r.symbol)
}
</script>
<template>
  <div class="between wrap">
    <div class="segment">
      <button :class="{ on: filter === 'all' }" @click="filter = 'all'">
        全部 {{ home?.watching.length }}
      </button>
      <button v-for="m in markets" :key="m" :class="{ on: filter === m }" @click="filter = m">
        {{ labels[m] }} {{ home?.markets[m].watch?.length || 0 }}
      </button>
    </div>
    <button class="btn primary" @click="showSearch = true">
      <Plus />
      添加自选
    </button>
  </div>
  <div v-if="!home?.watching.length" class="card empty empty-watch">
    <div class="marker"><Star /></div>
    <h2>把关心的股票放在一起</h2>
    <p>
      在个股详情或筛选列表点击星标，就能跟踪三地股票的涨跌、双周期评分和公告变化。每只股票都能记下自己的研究假设。
    </p>
    <div class="rows wrap">
      <button class="btn primary" @click="showSearch = true">
        <Search />
        搜索股票
      </button>
      <button class="btn" @click="go('screener')">
        浏览股票池
        <ArrowRight />
      </button>
    </div>
  </div>
  <template v-else>
    <div class="card card-pad">
      <div class="between wrap">
        <h2 class="title-icon">
          <Star />
          自选跟踪
        </h2>
        <div class="rows tools">
          <input type="search" v-model="search" aria-label="搜索自选" placeholder="搜索自选或笔记" />
          <select v-model="order" aria-label="自选排序">
            <option value="recent">最近更新</option>
            <option value="short">短期分</option>
            <option value="long">长期分</option>
            <option value="change">日涨幅</option>
          </select>
        </div>
      </div>
      <p class="small sub">
        各市场价格按本币计。评分仅在同一市场内比较。{{
          pending ? '当前有 ' + pending + ' 只存在复核提示或待查公告。' : ''
        }}
      </p>
      <div class="empty" v-if="!rows.length">当前条件下暂无自选股票</div>
      <section class="watch-entry" v-for="r in rows" :key="r.market + r.symbol">
        <div class="main-line">
          <div class="rows">
            <WatchButton :m="r.market" :symbol="r.symbol" />
            <button class="left asset" @click="openStock(r.market, r.symbol)">
              <h3 class="ellipsis">{{ r.name }}</h3>
              <small class="ellipsis">{{ labels[r.market] }} · {{ r.symbol }} · {{ r.sector }}</small>
            </button>
          </div>
          <div>
            <small>{{ r.date || '暂无行情' }}</small>
            <b>
              {{ price(r.price, r.market) }}
              <em :class="tone(r.change)">{{ pct(r.change, 2, true) }}</em>
            </b>
          </div>
          <div>
            <small>短期 / 长期分</small>
            <b>{{ num(r.short, 1) }} / {{ num(r.long, 1) }}</b>
          </div>
          <button
            class="link"
            :class="{ warn: r.alert || !r.checked }"
            @click="openStock(r.market, r.symbol, 'news')"
          >
            <ShieldAlert v-if="r.alert" />
            {{ r.alert ? '有待复核标题' : r.checked ? '查看资讯' : '待查公告' }}
            <ChevronRight />
          </button>
          <button class="btn sm" @click="inspect(r)" :disabled="job?.running">
            <RefreshCw />
            补充资料
          </button>
          <button class="btn sm tint" @click="openStock(r.market, r.symbol)">查看详情</button>
        </div>
        <button class="note-line rows" @click="openStock(r.market, r.symbol, 'note')">
          <StickyNote />
          <span class="ellipsis">{{ watchNote(r)?.note || '添加自选笔记' }}</span>
          <small class="push">{{ dt(watchNote(r)?.updated) }}</small>
        </button>
        <small v-if="r.reason" class="warn">{{ r.reason }}</small>
      </section>
    </div>
  </template>
</template>
<style scoped>
.empty-watch {
  min-height: 410px;
  gap: 17px;
}
.empty-watch p {
  max-width: 385px;
}
.marker {
  height: 60px;
  width: 60px;
  background: var(--brand-bg);
  border-radius: 18px;
  color: var(--brand);
  display: grid;
  place-items: center;
}
.marker .lucide {
  width: 29px;
  height: 29px;
  stroke-width: 1.7;
}
.card-pad p {
  margin: 12px 0 16px;
}
.watch-entry {
  border-top: 1px solid var(--line);
  padding: 18px 0;
}
.watch-entry:last-child {
  padding-bottom: 0;
}
.main-line {
  display: grid;
  align-items: center;
  gap: 15px;
  grid-template-columns: minmax(164px, 1.5fr) minmax(135px, 1fr) minmax(116px, 0.8fr) 112px auto auto;
}
.main-line b {
  font-size: 14px;
  display: block;
  margin-top: 2px;
}
.main-line em {
  font-size: 12px;
  margin-left: 4px;
}
.main-line .asset {
  min-width: 0;
}
.asset small {
  display: block;
}
.asset:hover h3 {
  color: var(--brand);
}
.note-line {
  background: var(--flat);
  border-radius: 7px;
  padding: 9px 12px;
  margin-top: 13px;
  width: 100%;
  color: var(--sub);
  font-size: 12.5px;
}
.note-line:hover {
  color: var(--brand);
}
.note-line small {
  white-space: nowrap;
  font-size: 11px;
}
.note-line .lucide {
  width: 15px;
  height: 15px;
}
@media (max-width: 1160px) {
  .main-line {
    grid-template-columns: 1.7fr 1.1fr 1fr;
    gap: 14px;
    justify-items: start;
  }
  .main-line > div {
    max-width: 100%;
  }
}
@media (max-width: 720px) {
  .main-line {
    grid-template-columns: 1fr 1fr;
  }
  .tools {
    width: 100%;
  }
  .tools input {
    flex: 1;
    width: 0;
  }
  .main-line > div {
    min-width: 0;
  }
  .main-line em {
    display: block;
    margin: 0;
  }
  .main-line b {
    font-size: 13px;
  }
}
</style>
