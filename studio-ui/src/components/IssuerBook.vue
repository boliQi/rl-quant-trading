<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeft, Bookmark, ChevronRight, LoaderCircle, Network, Search } from '@lucide/vue'
import { api } from '../api'
import { home, isWatched, market } from '../state'
import { labels, labelKey, num } from '../format'
import { issuerResource, pickListing, type Listing } from '../issuers'
import IssuerTimeline from './IssuerTimeline.vue'

defineEmits<{ back: [] }>()
const { data, loading, issue, retry } = issuerResource(ref('directory'), api.issuers)
const query = ref('')
const choice = ref('')
const region = ref<string>('all')
const focus = ref('all')
const list = ref<HTMLElement>()
const shortNames: Record<string, string> = { cn: 'A', hk: '港', us: '美' }
const names = (g: Listing[]) => [...new Set(g.map((x) => x.market))].map((m) => shortNames[m]).join(' + ')
const text = (s: string) => s.toUpperCase().replace(/[\s.\-_]/g, '')
function toRecord(g: Listing[]) {
  const src = pickListing(g, market.value)
  const peers = g.filter((s) => !s.secondary)
  return {
    key: labelKey(src.market, src.symbol),
    src,
    peers,
    venues: names(g),
    terms: g.flatMap((s) => [text(s.symbol), text(s.name)]),
    watched: peers.some((s) => isWatched(s.market, s.symbol)),
    candidate: peers.some((s) => {
      const plans = home.value?.markets[s.market]?.plans
      return !!plans && [...plans['5'].items, ...plans['63'].items].some((p) => p.symbol === s.symbol)
    }),
  }
}
const groups = computed(() =>
  (data.value?.groups ?? [])
    .map(toRecord)
    .sort(
      (a, b) =>
        Number(b.src.market === market.value) - Number(a.src.market === market.value) ||
        b.peers.length - a.peers.length ||
        a.key.localeCompare(b.key),
    ),
)
const tabs = computed(() => [
  { key: 'all', name: '全部公司', count: groups.value.length },
  ...[...new Set(groups.value.map((g) => g.venues))]
    .sort()
    .map((k) => ({ key: k, name: k, count: groups.value.filter((g) => g.venues === k).length })),
])
const filtered = computed(() =>
  groups.value.filter((g) => {
    const needle = text(query.value)
    return (
      (region.value === 'all' || g.venues === region.value) &&
      (focus.value === 'all' || (focus.value === 'watch' ? g.watched : g.candidate)) &&
      (!needle || g.terms.some((s) => s.includes(needle)))
    )
  }),
)
const selected = computed(() => filtered.value.find((g) => g.key === choice.value) ?? filtered.value[0])
watch([market, region, focus, query], () => {
  choice.value = ''
  list.value?.scrollTo({ top: 0 })
})
function clear() {
  query.value = ''
  region.value = 'all'
  focus.value = 'all'
}
</script>
<template>
  <section class="card card-pad directory" aria-label="多地上市公司">
    <div class="between wrap">
      <div class="rows wrap">
        <button class="icon edge-button" aria-label="返回信息追踪" @click="$emit('back')">
          <ArrowLeft />
        </button>
        <div>
          <h2 class="title-icon">
            <Network />
            多地上市
          </h2>
          <small>按机构编号归集 · 优先显示{{ labels[market] }}公司</small>
        </div>
      </div>
      <div v-if="groups.length" class="segment compact wrap" role="group" aria-label="按上市市场组合筛选">
        <button
          v-for="t in tabs"
          :key="t.key"
          :aria-pressed="region === t.key"
          :class="{ on: region === t.key }"
          @click="region = t.key"
        >
          {{ t.name }}
          <b>{{ t.count }}</b>
        </button>
      </div>
    </div>
    <div v-if="loading" class="empty">
      <LoaderCircle class="spin" />
      正在读取三地名录…
    </div>
    <div v-else-if="issue" class="empty">
      {{ issue }}
      <button class="btn" @click="retry">重试</button>
    </div>
    <div v-else-if="!groups.length" class="empty">
      未找到机构编号相同的跨市场证券。请在数据中心检查三地名录。
    </div>
    <div v-else class="columns">
      <aside>
        <div class="find">
          <Search />
          <input
            type="search"
            maxlength="60"
            placeholder="公司名称或任一代码"
            aria-label="搜索多地上市公司"
            v-model="query"
          />
        </div>
        <div class="between">
          <small>匹配 {{ num(filtered.length, 0) }} 家</small>
          <select aria-label="按自选或计划筛选" v-model="focus">
            <option value="all">全部范围</option>
            <option value="watch">自选公司</option>
            <option value="plan">计划候选</option>
          </select>
        </div>
        <div v-if="!filtered.length" class="no-match">
          当前范围没有匹配项。
          <button class="link" @click="clear">清空筛选</button>
        </div>
        <div v-else ref="list" class="company-list" role="group" aria-label="公司列表">
          <button
            v-for="g in filtered"
            :key="g.key"
            :aria-pressed="selected.key === g.key"
            @click="choice = g.key"
          >
            <div>
              <div class="rows">
                <b>{{ g.src.name }}</b>
                <Bookmark v-if="g.watched" aria-label="自选公司" class="star" />
                <span class="pill blue" v-if="g.candidate">候选</span>
              </div>
              <small>{{ g.peers.map((s) => s.symbol).join(' · ') }}</small>
            </div>
            <ChevronRight />
          </button>
        </div>
      </aside>
      <IssuerTimeline
        v-if="selected"
        :key="selected.key"
        :market="selected.src.market"
        :symbol="selected.src.symbol"
      />
      <div v-else class="empty">可切换上市市场组合，或输入另一市场的证券代码。</div>
    </div>
  </section>
</template>

<style scoped>
.directory {
  min-width: 0;
  container-type: inline-size;
  overflow: hidden;
}
.directory > .between,
.rows,
.between {
  gap: 10px;
}
small {
  display: block;
  margin-top: 4px;
  line-height: 1.5;
}
.segment button b {
  font-weight: 550;
  margin-left: 5px;
  font-size: 12px;
}
.columns {
  display: grid;
  grid-template-columns: clamp(242px, 24%, 310px) minmax(0, 1fr);
  border-top: 1px solid var(--edge);
  padding-top: 18px;
  gap: 20px;
  margin-top: 19px;
}
aside {
  align-self: start;
  min-width: 0;
  border-right: 1px solid var(--line);
  padding-right: 16px;
}
.find {
  position: relative;
}
.find .lucide {
  position: absolute;
  left: 11px;
  top: 50%;
  transform: translateY(-50%);
  width: 16px;
  color: var(--sub);
}
.find input {
  width: 100%;
  padding-left: 34px;
  font-size: 13px;
}
aside > .between {
  margin-block: 9px;
}
aside select {
  font-size: 12px;
  padding-block: 4px;
  min-height: 30px;
}
.company-list {
  max-height: clamp(390px, calc(100vh - 335px), 880px);
  overflow: auto;
  overscroll-behavior: contain;
  padding-right: 4px;
}
.company-list button {
  display: flex;
  text-align: left;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 5px;
  border-radius: 7px;
  padding: 11px 10px;
  border: 1px solid transparent;
  border-bottom-color: var(--line);
}
.company-list button:hover {
  background: var(--hover);
}
.company-list button[aria-pressed='true'] {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
  color: var(--brand);
}
.company-list .rows {
  flex-wrap: wrap;
  gap: 4px;
}
.company-list .lucide {
  width: 14px;
  color: var(--sub);
  flex-shrink: 0;
}
.company-list .star {
  color: var(--gold);
}
.company-list b {
  font-size: 14px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.company-list small {
  font-size: 11px;
  overflow-wrap: anywhere;
}
.no-match {
  padding: 14px 0;
  color: var(--sub);
  line-height: 1.8;
}
@container (max-width:835px) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }
  aside {
    border: none;
    padding-right: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 8px;
  }
  .company-list,
  .no-match {
    grid-column: 1/-1;
    max-height: 168px;
  }
  .company-list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(215px, 100%), 1fr));
    gap: 4px;
  }
  aside > .between {
    margin: 0;
  }
}
@container (max-width:495px) {
  aside {
    display: block;
  }
  aside > .between {
    margin: 8px 0;
  }
  .company-list {
    max-height: 143px;
  }
}
</style>
