<script setup lang="ts">
import { Search, ArrowUpRight, CornerDownLeft, LoaderCircle, Clock3, X } from '@lucide/vue'
import { ref, shallowRef, computed, onMounted, watch, nextTick } from 'vue'
import { api } from '../api'
import { showSearch, market, active, openStock, home, message } from '../state'
import { labels, price, pct, tone } from '../format'
import type { Stock } from '../types'

const q = ref(''),
  input = ref<HTMLInputElement>()
const index = ref(0),
  pending = ref(false),
  error = ref('')
const results = shallowRef<Stock[]>([]),
  list = ref<HTMLElement>()
const hints = computed(() =>
  Object.values(home.value?.markets || {})
    .flatMap((d) => d.watch || [])
    .slice(0, 9),
)
const shown = computed(() => (q.value.trim() ? results.value : hints.value))
watch(q, (v, _, onCleanup) => {
  index.value = 0
  results.value = []
  pending.value = !!v.trim()
  error.value = ''
  if (!v.trim()) return
  const ac = new AbortController()
  const timer = window.setTimeout(async () => {
    try {
      const res = await api.search(v.trim(), market.value, ac.signal)
      if (!ac.signal.aborted) results.value = res
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) pending.value = false
    }
  }, 140)
  onCleanup(() => {
    ac.abort()
    window.clearTimeout(timer)
  })
})
function advance(n: number) {
  if (!shown.value.length) return
  index.value = (index.value + n + shown.value.length) % shown.value.length
  nextTick(() => list.value?.querySelector('.selected')?.scrollIntoView({ block: 'nearest' }))
}
function choose() {
  const r = shown.value[index.value]
  if (r) openStock(r.market, r.symbol)
}
onMounted(() => input.value?.focus())
</script>
<template>
  <div class="overlay search-overlay" @click.self="showSearch = false">
    <section
      class="finder card"
      role="dialog"
      aria-modal="true"
      aria-label="搜索证券"
      @keydown.down.prevent="advance(1)"
      @keydown.up.prevent="advance(-1)"
      @keydown.enter.prevent="choose"
    >
      <div class="rows search-field">
        <Search />
        <input
          ref="input"
          v-model="q"
          maxlength="80"
          placeholder="搜索三地股票代码、名称、英文名或拼音首字母"
          autocomplete="off"
        />
        <LoaderCircle v-if="pending" class="spin" />
        <button class="icon" aria-label="关闭搜索" @click="showSearch = false"><X /></button>
      </div>
      <div v-if="!q.trim() && !hints.length" class="suggest">
        <div class="sub rows">
          <Clock3 />
          试试这些代码
        </div>
        <div class="rows wrap">
          <button
            class="btn sm"
            v-for="s in ['600519', '00700', 'NVDA', 'AAPL', '平安银行']"
            :key="s"
            @click="q = s"
          >
            {{ s }}
            <ArrowUpRight />
          </button>
        </div>
        <small>自选股会显示在这里。当前市场为{{ active?.name }}。</small>
      </div>
      <div v-else-if="shown.length" ref="list" class="matches">
        <small>{{ q.trim() ? '搜索结果' : '我的自选' }}</small>
        <button
          v-for="(r, i) in shown"
          :key="r.market + r.symbol"
          class="match"
          :class="{ selected: i === index }"
          @mousemove="index = i"
          @click="openStock(r.market, r.symbol)"
        >
          <span class="pill">{{ labels[r.market] }}</span>
          <span class="left ellipsis">
            <b>{{ r.name }}</b>
            <small>{{ r.symbol }} · {{ r.sector }}</small>
          </span>
          <span>{{ price(r.price, r.market) }}</span>
          <span :class="tone(r.change)">{{ pct(r.change, 2, true) }}</span>
        </button>
      </div>
      <div v-else class="no-results">
        {{ error || (pending ? '正在本机查找…' : '暂无匹配，试试完整代码或公司简称') }}
      </div>
      <footer class="card-foot">
        <span>↑ ↓ 选择</span>
        <span class="rows">
          <CornerDownLeft />
          查看个股
        </span>
        <span class="push">Esc 关闭</span>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.search-overlay {
  align-items: flex-start;
  justify-content: center;
  padding-top: min(14vh, 115px);
}
.finder {
  width: min(620px, 94vw);
  overflow: hidden;
  box-shadow: var(--float);
  animation: rise 0.15s ease-out;
}
.search-field {
  padding: 14px 18px 14px 22px;
  border-bottom: 1px solid var(--edge);
  gap: 14px;
  color: var(--sub);
}
.search-field input {
  font-size: 15px;
  flex: 1;
  background: transparent;
  border: 0;
  box-shadow: none;
  padding: 6px 0;
  outline: none;
}
.search-field > .lucide {
  width: 22px;
  height: 22px;
}
.matches {
  max-height: 55vh;
  overflow: auto;
  padding: 12px;
}
.matches > small {
  display: block;
  padding: 2px 10px 10px;
}
.match {
  display: grid;
  align-items: center;
  grid-template-columns: 46px minmax(0, 1fr) auto 80px;
  width: 100%;
  gap: 9px;
  padding: 10px;
  border-radius: 8px;
  text-align: right;
  font-size: 13px;
}
.match small {
  display: block;
}
.match.selected {
  background: var(--brand-faint);
}
.match.selected .pill {
  background: var(--brand-bg);
  color: var(--brand);
}
.match .pill {
  width: 43px;
}
.no-results,
.suggest {
  padding: 32px 24px;
  font-size: 13px;
  color: var(--sub);
}
.suggest {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
footer .lucide {
  width: 14px;
  height: 14px;
}
</style>
