<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { ExternalLink, X, LocateFixed, Undo2, Minus, MoveUpRight, Check } from '@lucide/vue'
import { market, notify, openStock } from '../state'
import { price, pct, safeLink } from '../format'
import {
  anchorAt,
  resolvePoint,
  parseSketches,
  eventGroups,
  type Sketch,
  type Anchor,
  type Bounds,
  type TapeNote,
  type EventKind,
  type Group,
} from '../tape'
import type { Bar } from '../types'

const props = defineProps<{
  bars: Bar[]
  notes: TapeNote[]
  highlight?: string
  bounds?: Bounds
  symbol: string
  panel: 'chart' | 'events' | 'draw'
}>()
const emit = defineEmits<{ panel: [value: 'events' | 'chart']; focus: [index: number] }>()
const close = () => emit('panel', 'chart')
const showNotes = ref(localStorage.getItem('tape-hide') !== '1')
watch(showNotes, (v) => localStorage.setItem('tape-hide', v ? '0' : '1'))
const byDay = computed(() => new Map(props.bars.map((v, i) => [v[0], i])))
const badges = computed(() =>
  props.bounds && showNotes.value && props.panel !== 'draw'
    ? eventGroups(props.notes, byDay.value, props.bounds)
    : [],
)
const words: Record<EventKind, string> = { 财报: '报', 资讯: '讯', 公告: '公' }
const dates = ref<string[]>([]),
  filter = ref<EventKind | '全部'>('全部')
const list = ref<HTMLElement>()
const types = ['全部', '财报', '公告', '资讯'] as const
const results = computed(() =>
  props.notes
    .filter(
      (v) =>
        (!dates.value.length || dates.value.includes(v.day)) &&
        (filter.value === '全部' || filter.value === v.kind),
    )
    .sort((a, b) =>
      dates.value.length === 1 && props.highlight
        ? Number(b.url === props.highlight) - Number(a.url === props.highlight)
        : 0,
    ),
)
function group(g: Group) {
  dates.value = g.days
  filter.value = '全部'
  emit('panel', 'events')
}
function locate(day: string) {
  const i = byDay.value.get(day)
  if (i == null) return
  close()
  emit('focus', i)
  target.value = day
  clearTimeout(timer)
  timer = setTimeout(() => {
    target.value = ''
  }, 4500)
}
const target = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
const cacheKey = computed(() => 'quote-draw:1:' + market.value + ':' + props.symbol)
const saved = ref<Sketch[]>([])
const tool = ref<'line' | 'trend'>('line')
const start = ref<Anchor>(),
  moving = ref<Anchor>()
watch(
  cacheKey,
  (key) => {
    saved.value = parseSketches(localStorage.getItem(key))
    start.value = moving.value = undefined
  },
  { immediate: true },
)
watch([dates, filter], () => list.value?.scrollTo({ top: 0 }))
watch(
  () => props.panel,
  (v) => {
    if (v !== 'events') {
      dates.value = []
      filter.value = '全部'
    }
    if (v !== 'draw') start.value = moving.value = undefined
    target.value = ''
  },
)
watch(tool, () => {
  start.value = moving.value = undefined
})
function key(e: KeyboardEvent) {
  if (
    e.key === 'Escape' &&
    props.panel !== 'chart' &&
    !document.querySelector('[role=dialog],dialog[open],.drawer')
  ) {
    e.stopPropagation()
    if (start.value) start.value = moving.value = undefined
    else close()
  }
}
onMounted(() => document.addEventListener('keydown', key, true))
onMounted(() => {
  if (!props.highlight) return
  const note = props.notes.find((v) => v.url === props.highlight)
  if (!note) return
  dates.value = [note.day]
  filter.value = note.kind
  emit('panel', 'events')
  const i = byDay.value.get(note.day)
  if (i != null) emit('focus', i)
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  document.removeEventListener('keydown', key, true)
})
function persist(rows: Sketch[]) {
  try {
    if (rows.length) localStorage.setItem(cacheKey.value, JSON.stringify(rows))
    else localStorage.removeItem(cacheKey.value)
    saved.value = rows
  } catch {
    notify('暂时无法在本机保存画线', 'error')
  }
}
function spot(e: PointerEvent | MouseEvent) {
  if (!props.bounds) return
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
  return anchorAt(e.clientX - rect.left, e.clientY - rect.top, props.bounds, props.bars)
}
function draw(e: MouseEvent) {
  const p = spot(e)
  if (!p) return
  if (saved.value.length >= 24) return notify('每只股票可保留 24 条线，请先撤销一条')
  if (tool.value === 'trend' && !start.value) {
    start.value = moving.value = p
    return
  }
  if (start.value?.day === p.day) return notify('请在另一个交易日选择终点')
  const sketch = start.value ? { start: start.value, end: p } : { start: p }
  persist([...saved.value, sketch])
  start.value = moving.value = undefined
}
function coord(p: Anchor) {
  if (props.bounds) return resolvePoint(p, props.bounds, props.bars, byDay.value)
}
const pointer = computed(() => (moving.value ? coord(moving.value) : undefined))
const projected = computed(() => {
  const b = props.bounds
  if (!b) return []
  const rows = saved.value.slice()
  const p = start.value || moving.value
  if (p) rows.push({ start: p, end: tool.value === 'trend' ? moving.value : undefined })
  return rows.flatMap((row, i) => {
    const a = coord(row.start),
      end = row.end ? coord(row.end) : undefined
    if (!a || (row.end && !end)) return []
    const horizontal = !end
    const draft = i === saved.value.length
    const title = horizontal ? price(a.value, market.value) : pct(end.value / a.value - 1)
    return [
      {
        x1: horizontal ? 0 : a.x,
        y1: a.y,
        x2: end?.x ?? b.width,
        y2: end?.y ?? a.y,
        title,
        draft,
        horizontal,
      },
    ]
  })
})
const geometry = computed(() =>
  props.bounds ? { width: props.bounds.width + 'px', height: props.bounds.height + 'px' } : {},
)
</script>
<template>
  <div class="tape-layer" v-if="bounds" :style="geometry">
    <svg v-if="projected.length" class="strokes" aria-hidden="true">
      <g v-for="(line, i) in projected" :key="i" :class="{ preview: line.draft }">
        <line
          :x1="line.x1"
          :y1="line.y1"
          :x2="line.x2"
          :y2="line.y2"
          :stroke-dasharray="line.horizontal ? '5 3' : undefined"
        />
        <template v-if="!line.horizontal">
          <circle :cx="line.x1" :cy="line.y1" r="2.7" />
          <circle :cx="line.x2" :cy="line.y2" r="2.7" />
        </template>
        <text
          v-if="line.horizontal || line.draft || panel === 'draw'"
          :x="line.horizontal ? 6 : line.x2 + 4"
          :y="line.y2 < 17 ? line.y2 + 14 : line.y2 - 4"
        >
          {{ line.title }}
        </text>
      </g>
    </svg>
    <div
      class="draw-hit"
      v-if="panel === 'draw'"
      aria-label="复权日线画布"
      role="img"
      @pointermove="moving = spot($event)"
      @pointerleave="moving = undefined"
      @click="draw"
    />
    <button
      v-for="g in badges"
      :key="g.day"
      type="button"
      class="flag"
      :data-type="g.type"
      :class="{ highlight: g.days.includes(target) || g.days.some((x) => dates.includes(x)) }"
      :style="{ left: g.x + 'px' }"
      :title="g.day + '  ' + g.title + (g.count === 1 ? '' : ' 等 ' + g.count + ' 条')"
      :aria-label="g.day + ' ' + g.count + ' 条披露或资讯'"
      @click="group(g)"
    >
      {{ g.days.length > 1 ? '·' : words[g.type] }}
      <i v-if="g.count > 1"></i>
    </button>
  </div>
  <div v-if="panel === 'draw'" class="draw-controls" aria-label="画线工具">
    <button :aria-pressed="tool === 'line'" title="点击一次放置复权水平线" @click="tool = 'line'">
      <Minus />
      水平
    </button>
    <button :aria-pressed="tool === 'trend'" title="分别点击两个日期，标记区间变化" @click="tool = 'trend'">
      <MoveUpRight />
      趋势
    </button>
    <span>
      {{
        moving && pointer
          ? moving.day + '  ' + price(pointer.value, market)
          : start
            ? '选终点'
            : tool === 'trend'
              ? '选起点'
              : '点选价位'
      }}
      · 复权
    </span>
    <button
      title="撤销上一次标记"
      aria-label="撤销画线"
      :disabled="!start && !saved.length"
      @click="start ? (start = undefined) : persist(saved.slice(0, -1))"
    >
      <Undo2 />
      {{ saved.length }}
    </button>
    <button @click="close">
      <Check />
      完成
    </button>
  </div>
  <aside v-if="panel === 'events'" class="calendar" aria-label="日线事件">
    <header>
      <strong>{{ dates.length === 1 ? dates[0] : dates.length ? '邻近日期' : '日线事件' }}</strong>
      <span>{{ results.length }} 条</span>
      <button class="link" v-if="dates.length" @click="dates = []">全部日期</button>
      <button aria-label="关闭日线事件" @click="close"><X /></button>
    </header>
    <nav aria-label="筛选事件类型">
      <button v-for="t in types" :key="t" :aria-pressed="filter === t" @click="filter = t">{{ t }}</button>
      <label>
        <input type="checkbox" v-model="showNotes" />
        图上标记
      </label>
    </nav>
    <div class="note-list" ref="list">
      <article
        v-for="(note, i) in results"
        :key="i"
        :class="{ traced: !!highlight && highlight === note.url }"
      >
        <div>
          <b :data-type="note.kind">{{ note.kind }}</b>
          <time>{{ note.day }} {{ note.clock }}</time>
          <button class="link" v-if="byDay.has(note.day)" @click="locate(note.day)" title="在日线中定位此日">
            <LocateFixed />
            定位
          </button>
          <span v-else>无对应日线</span>
        </div>
        <a v-if="safeLink(note.url)" :href="safeLink(note.url)" target="_blank" rel="noopener noreferrer">
          {{ note.title }}
          <ExternalLink />
        </a>
        <button
          class="fact-link"
          v-else-if="note.kind === '财报'"
          @click="openStock(market, symbol, 'facts')"
        >
          {{ note.title }} · F10
        </button>
        <span v-else>{{ note.title }}</span>
        <p v-if="note.detail">{{ note.detail }}</p>
        <small>{{ note.source }}</small>
      </article>
      <p class="empty" v-if="!results.length">当前范围暂无匹配的披露或资讯</p>
    </div>
    <footer>
      按披露日或交易地当地时间标记，盘后消息仍可能标在当天。图中另含近一年最多 400 条存档公告。仅供核对。
    </footer>
  </aside>
</template>
<style scoped src="./chart-notes.css"></style>
