<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Download, Scan, X } from '@lucide/vue'
import { csv } from '../data'
import { measure, barAt, selectDates } from '../interval'
import type { Bar } from '../types'
import type { Bounds } from '../tape'
import { market } from '../state'
import { benchmarks, price, num, pct, tone, amount } from '../format'

const props = defineProps<{
  bars: Bar[]
  bounds?: Bounds
  name: string
  symbol?: string
  indexOnly?: boolean
  basis?: string
}>()
const modal = ref<HTMLDialogElement>()
const start = ref(''),
  end = ref('')
const mode = ref<'previous' | 'first'>('previous')
const selecting = ref(false)
const drag = ref<{ pointer: number; first: number; last: number }>()
const span = computed(() => selectDates(props.bars, start.value, end.value))
const useFirst = computed(() => mode.value === 'first' || span.value?.from === 0)
const result = computed(
  () => span.value && measure(props.bars, span.value.from, span.value.to, useFirst.value),
)
const benchmark = computed(() => benchmarks[market.value])
const identity = computed(() => [props.name, props.symbol].filter(Boolean).join(' · '))
const pp = (x?: number) => (x != null && x < 1 ? num(x, x < 0.01 ? 8 : 4) : price(x, market.value))
function choose(i: number, j: number) {
  const last = props.bars.length - 1
  start.value = props.bars[Math.max(0, Math.min(i, j, last))]?.[0] || ''
  end.value = props.bars[Math.max(0, Math.min(Math.max(i, j), last))]?.[0] || ''
}
function visible() {
  choose(props.bounds?.from ?? 0, props.bounds?.to ?? props.bars.length - 1)
}
function recent(n: number) {
  const last = props.bars.length - 1
  choose(n ? last - n + 1 : 0, last)
  mode.value = 'previous'
}
function open() {
  selecting.value = false
  visible()
  mode.value = 'previous'
  modal.value?.showModal()
}
function finish() {
  modal.value?.close()
  drag.value = undefined
  selecting.value = false
}
function draw() {
  modal.value?.close()
  selecting.value = true
}
function coord(e: PointerEvent) {
  const x = e.clientX - (e.currentTarget as HTMLElement).getBoundingClientRect().left
  return barAt(x, props.bounds!, props.bars.length)
}
function down(e: PointerEvent) {
  if (e.button !== 0 || drag.value || !props.bounds) return
  const first = coord(e)
  const area = e.currentTarget as HTMLElement
  area.setPointerCapture(e.pointerId)
  drag.value = { pointer: e.pointerId, first, last: first }
}
function move(e: PointerEvent, release = false) {
  if (!drag.value || drag.value.pointer !== e.pointerId || !props.bounds) return
  drag.value.last = coord(e)
  if (!release) return
  choose(drag.value.first, drag.value.last)
  finish()
  modal.value?.showModal()
}
const region = computed(() => {
  const b = props.bounds,
    d = drag.value
  if (!d || !b) return
  const scale = b.width / (b.to - b.from + 1)
  return {
    left: (Math.min(d.first, d.last) - b.from) * scale + 'px',
    width: (Math.abs(d.last - d.first) + 1) * scale + 'px',
  }
})
function escape(e: KeyboardEvent) {
  if (e.key === 'Escape' && selecting.value) {
    e.stopImmediatePropagation()
    finish()
  }
}
onMounted(() => window.addEventListener('keydown', escape, true))
onBeforeUnmount(() => window.removeEventListener('keydown', escape, true))
watch(() => props.bars, finish)
watch(
  () => props.bounds,
  () => {
    drag.value = undefined
  },
)
defineExpose({ open })

function download() {
  const r = result.value
  if (!r) return
  csv(
    ['区间统计', props.symbol || props.name, r.first[0], r.last[0]].join('-'),
    [
      '名称',
      '代码',
      '基准日',
      '基准收盘',
      '日期',
      '开',
      '高',
      '低',
      '收',
      '成交量(股)',
      '较前收(%)',
      '区间涨跌(%)',
      '收盘回撤(%)',
      benchmark.value + '点位',
      '同期指数(%)',
      '口径',
    ],
    r.rows.map(({ bar, move, running, dip, benchmark: comp }) => [
      props.name,
      props.symbol,
      r.basis?.[0],
      r.basis?.[4],
      ...bar.slice(0, 5),
      props.indexOnly ? null : bar[5],
      move == null ? null : move * 100,
      running == null ? null : running * 100,
      dip * 100,
      props.indexOnly ? null : bar[6],
      props.indexOnly || comp == null ? null : comp * 100,
      props.indexOnly ? '指数点位' : props.basis || '复权日线',
    ]),
  )
}
</script>
<template>
  <template v-if="selecting && bounds">
    <div
      class="range-catcher"
      :style="{ width: bounds.width + 'px', height: bounds.height + 'px' }"
      @pointerdown.prevent="down"
      @pointermove="move($event)"
      @pointerup="move($event, true)"
      @pointercancel="drag = undefined"
      @lostpointercapture="drag = undefined"
    >
      <div class="region" v-if="region" :style="region"></div>
    </div>
    <button class="guide" @click="finish" aria-label="取消框选">
      {{
        drag
          ? bars[Math.min(drag.first, drag.last)]?.[0] + ' — ' + bars[Math.max(drag.first, drag.last)]?.[0]
          : '在主图横向拖动选取日期'
      }}
      · 取消
      <X />
    </button>
  </template>
  <dialog ref="modal" aria-label="日线区间统计" class="bar-summary" @keydown.stop @click.self="finish">
    <div class="body">
      <header>
        <h3>区间统计</h3>
        <span>{{ identity }}</span>
        <button @click="finish" aria-label="关闭区间统计"><X /></button>
      </header>
      <nav>
        <button @click="visible">可视区间</button>
        <button v-for="n of [5, 20, 63, 120, 250]" :key="n" :disabled="bars.length <= n" @click="recent(n)">
          {{ n }} 日
        </button>
        <button @click="recent(0)">全部已载入</button>
        <button :disabled="!bounds" class="select" @click="draw">
          <Scan />
          图上框选
        </button>
      </nav>
      <div class="dates">
        <input
          type="date"
          aria-label="统计起日"
          :min="bars[0]?.[0]"
          :max="bars.at(-1)?.[0]"
          v-model="start"
        />
        至
        <input type="date" aria-label="统计止日" :min="bars[0]?.[0]" :max="bars.at(-1)?.[0]" v-model="end" />
        <select v-model="mode" aria-label="区间涨跌口径">
          <option value="previous">以前收起算</option>
          <option value="first">以首日收盘起算</option>
        </select>
      </div>
      <template v-if="result">
        <p class="range-detail">
          {{ result.first[0] }} 至 {{ result.last[0] }} · {{ num(result.rows.length, 0) }} 根日线
          <span v-if="start !== result.first[0] || end !== result.last[0]" class="warn">
            取所选范围内有报价的首末日
          </span>
        </p>
        <div class="metrics">
          <article>
            <span>区间涨跌</span>
            <b :class="tone(result.gain)">{{ pct(result.gain) }}</b>
            <small>{{ useFirst ? '起日收盘' : '起日前收' }} {{ pp(result.basis?.[4]) }}</small>
          </article>
          <article>
            <span>最大回撤</span>
            <b :class="tone(result.drawdown)">{{ pct(result.drawdown) }}</b>
            <small>
              {{
                result.drawdown < 0
                  ? result.recovery
                    ? '收复 ' + result.recovery
                    : '期内未收复'
                  : '期内无回撤'
              }}
            </small>
          </article>
          <article>
            <span>区间振幅</span>
            <b>{{ pct(result.amplitude, 2, false, false) }}</b>
            <small>高低差 / 基准价</small>
          </article>
          <article v-if="!indexOnly">
            <span>相对{{ benchmark }}</span>
            <b :class="tone(result.relative)">
              {{ result.relative == null ? '—' : num(result.relative * 100, 2, true) + ' 个百分点' }}
            </b>
            <small>{{ result.reference == null ? '缺少同期端点' : '指数 ' + pct(result.reference) }}</small>
          </article>
          <article v-else>
            <span>变动点数</span>
            <b :class="tone(result.gain)">{{ num(result.last[4] - result.basis[4], 2, true) }}</b>
            <small>指数点位</small>
          </article>
        </div>
        <dl>
          <div>
            <dt>首日开盘</dt>
            <dd>{{ pp(result.first[1]) }}</dd>
          </div>
          <div>
            <dt>期末收盘</dt>
            <dd>{{ pp(result.last[4]) }}</dd>
          </div>
          <div>
            <dt>最高 · {{ result.high[0] }}</dt>
            <dd>{{ pp(result.high[2]) }}</dd>
          </div>
          <div>
            <dt>最低 · {{ result.low[0] }}</dt>
            <dd>{{ pp(result.low[3]) }}</dd>
          </div>
          <div>
            <dt>单日最强 {{ result.best?.at }}</dt>
            <dd :class="tone(result.best?.value)">{{ pct(result.best?.value) }}</dd>
          </div>
          <div>
            <dt>单日最弱 {{ result.worst?.at }}</dt>
            <dd :class="tone(result.worst?.value)">{{ pct(result.worst?.value) }}</dd>
          </div>
          <div v-if="!indexOnly">
            <dt>累计成交量</dt>
            <dd>{{ amount(result.volume) }} 股</dd>
          </div>
          <div v-if="!indexOnly">
            <dt>日均成交量</dt>
            <dd>{{ amount(result.volume / result.rows.length) }} 股</dd>
          </div>
        </dl>
        <div class="count">
          <span>较前收</span>
          <strong class="up">涨 {{ result.rising }}</strong>
          <i :style="{ flex: result.rising, background: 'var(--up)' }"></i>
          <i :style="{ flex: result.even, background: 'var(--muted)' }"></i>
          <i :style="{ flex: result.falling, background: 'var(--down)' }"></i>
          <strong class="down">跌 {{ result.falling }}</strong>
          <span>平 {{ result.even }}</span>
        </div>
        <p v-if="result.drawdown < 0">
          最大回撤从 {{ result.peak[0] }} 的 {{ pp(result.peak[4]) }} 到 {{ result.valley[0] }} 的
          {{ pp(result.valley[4]) }}。
        </p>
        <p>
          <span v-if="mode === 'previous' && !span?.from" class="warn">缺起日前收，改用首日收盘。</span>
          基准为 {{ result.basis[0] }} 收盘。{{
            indexOnly ? '采用指数点位' : '采用' + (basis || '复权') + '价，与指数按相同日期对照'
          }}。回撤按收盘价计算，涨跌天数仅计有前收的记录。
        </p>
      </template>
      <p class="warn" role="alert" v-else>该区间没有日线，请核对先后顺序和可用日期。</p>
      <footer>
        <span>已载入 {{ bars[0]?.[0] }} 至 {{ bars.at(-1)?.[0] }}</span>
        <button class="btn primary" @click="download" :disabled="!result">
          <Download />
          导出区间日线
        </button>
      </footer>
    </div>
  </dialog>
</template>
<style scoped src="./bar-interval.css"></style>
