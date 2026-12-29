<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, useId, watch } from 'vue'
import {
  Archive,
  ArrowDownToLine,
  ChartCandlestick,
  Check,
  ChevronRight,
  CalendarRange,
  X,
} from '@lucide/vue'
import { api } from '../api'
import { paginate } from '../data'
import { labels, num, pct, tone } from '../format'
import { message } from '../state'
import {
  comparison,
  exportArchive,
  reasons,
  reconcile,
  sources,
  tapeName,
  verifyArchive,
  type PriceArchive,
  type TapeId,
} from '../priceArchive'
import type { Market } from '../types'
import Pager from './Pager.vue'
import QuoteChart from './QuoteChart.vue'
const props = defineProps<{ m: Market; symbol: string; name: string; version: number; asOf: string }>()
const emit = defineEmits<{ close: [] }>()
const title = useId(),
  dialog = ref<HTMLDialogElement>(),
  list = ref<HTMLDivElement>()
const data = shallowRef<PriceArchive>(),
  error = ref(''),
  attempt = ref(0)
const selected = ref<TapeId>('archive'),
  day = ref(''),
  tab = ref<'chart' | 'list'>('chart')
const tape = computed(() => data.value?.[selected.value])
const years = ref(''),
  month = ref(''),
  mode = ref('all')
const rows = computed(() => (data.value ? reconcile(data.value) : []))
const choices = computed(() => [...new Set(rows.value.map((row) => row.day.slice(0, 4)))])
const calendar = computed(() =>
  rows.value.filter(
    (x) =>
      (!years.value || x.day.startsWith(years.value)) && (!month.value || x.day.slice(5, 7) === month.value),
  ),
)
const filters = computed(() => {
  const src = calendar.value
  return [
    ['all', '全部日期', src.length],
    ['shared', '共同日', src.filter((x) => x.archive && x.daily).length],
    ['archive', '仅档案', src.filter((x) => x.kind === 'archive').length],
    ['daily', '仅日常', src.filter((x) => x.kind === 'daily').length],
    ['diverged', '差逾 1 基点', src.filter((x) => x.kind === 'diverged').length],
    ['unmatched', '前值不可比', src.filter((x) => x.kind === 'uneven' || x.kind === 'first').length],
  ] as const
})
const filtered = computed(() =>
  calendar.value.filter((x) => {
    if (mode.value === 'all') return true
    if (mode.value === 'shared') return x.daily && x.archive
    if (mode.value === 'unmatched') return x.kind === 'uneven' || x.kind === 'first'
    return x.kind === mode.value
  }),
)
const { page, size, count, subset } = paginate(() => filtered.value, 15)
function reset() {
  years.value = ''
  month.value = ''
  mode.value = 'all'
}
function view(k: TapeId, focus = '') {
  if (!data.value?.[k].bars.length) return
  selected.value = k
  day.value = focus
  tab.value = 'chart'
  dialog.value?.scrollTo(0, 0)
}
watch([page, filtered, size], () => list.value?.scrollTo(0, 0))
onMounted(() => dialog.value?.showModal())
watch(
  () => [props.version, props.m, props.symbol, props.asOf, attempt.value],
  async (_, __, clean) => {
    const ac = new AbortController()
    clean(() => ac.abort())
    data.value = undefined
    error.value = ''
    reset()
    try {
      const res = await api.priceArchive(props.m, props.symbol, props.version, ac.signal)
      if (ac.signal.aborted) return
      data.value = verifyArchive(res, props.m, props.version, props.symbol, props.asOf)
      view(res.archive.bars.length ? 'archive' : 'daily')
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    }
  },
  { immediate: true },
)
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="archive"
      :aria-labelledby="title"
      @close="emit('close')"
      @keydown.stop
      @click.self="dialog?.close()"
    >
      <section>
        <header class="between">
          <div>
            <h2 :id="title" class="title-icon">
              <Archive />
              日线档案
            </h2>
            <p>
              {{ labels[m] }} · {{ name }} {{ symbol }} · 行情截至 {{ asOf }}
              <span v-if="data?.listed">· {{ data.listed }} 上市</span>
            </p>
          </div>
          <button aria-label="关闭日线档案" class="dismiss" @click="dialog?.close()"><X /></button>
        </header>
        <div v-if="!data" class="hint" role="status">
          {{ error || '正在读取本机日线…' }}
          <button v-if="error" class="link" @click="attempt++">重试</button>
        </div>
        <template v-else>
          <div class="files" role="group" aria-label="选择日线来源">
            <button
              v-for="k in sources"
              :key="k"
              class="file"
              :disabled="!data[k].bars.length"
              :aria-pressed="tab === 'chart' && k === selected && data[k].bars.length > 0"
              @click="view(k)"
            >
              <span class="heading">
                <component :is="k === 'daily' ? ChartCandlestick : Archive" />
                {{ tapeName[k] }}
                <small v-if="data[k].bars.length && data[k].bars.at(-1)?.[0] !== asOf">有滞后</small>
                <Check v-if="tab === 'chart' && selected === k && data[k].bars.length" class="right" />
              </span>
              <template v-if="data[k].bars.length">
                <span class="range">
                  <strong>
                    {{ num(data[k].bars.length, 0) }}
                    <span>日</span>
                  </strong>
                  <span>
                    <time>{{ data[k].bars[0][0] }}</time>
                    至
                    <time>{{ data[k].bars.at(-1)?.[0] }}</time>
                  </span>
                </span>
                <span class="origin ellipsis" :title="data[k].source || ''">{{ data[k].source }}</span>
              </template>
              <span v-else class="missing">{{ reasons[data[k].reason!] }}</span>
            </button>
          </div>
          <template v-if="rows.length">
            <div class="bar">
              <div class="tabs" role="group" aria-label="日线视图">
                <button :aria-pressed="tab === 'chart'" @click="tab = 'chart'">
                  <ChartCandlestick />
                  走势
                </button>
                <button :aria-pressed="tab === 'list'" @click="tab = 'list'">
                  <CalendarRange />
                  逐日核对
                </button>
              </div>
              <span v-if="tab === 'chart'">各按本表末日复权，价格基准可能不同</span>
              <template v-else>
                <select aria-label="年份" v-model="years">
                  <option value="">全部年份</option>
                  <option v-for="yr in choices" :key="yr">{{ yr }}</option>
                </select>
                <select aria-label="月份" v-model="month">
                  <option value="">全部月份</option>
                  <option v-for="n in 12" :key="n" :value="String(n).padStart(2, '0')">{{ n }} 月</option>
                </select>
                <button class="btn" :disabled="!filtered.length" @click="exportArchive(data, filtered)">
                  <ArrowDownToLine />
                  导出筛选结果
                </button>
              </template>
            </div>
            <template v-if="tab === 'chart' && tape?.bars.length">
              <div class="jump" v-if="day">
                <span>选定 {{ day }} · {{ tapeName[selected] }}</span>
                <button class="link" @click="tab = 'list'">
                  返回核对
                  <ChevronRight />
                </button>
                <button class="link" @click="view(selected)">完整区间</button>
              </div>
              <div class="frame">
                <QuoteChart
                  :key="selected + day"
                  :bars="tape.bars"
                  :name="name + ' · ' + tapeName[selected]"
                  :source="tape.source || ''"
                  :focus-day="day"
                  detached
                />
              </div>
            </template>
            <template v-else>
              <div class="filters" role="group" aria-label="日期类型">
                <button
                  v-for="[id, label, n] in filters"
                  :key="id"
                  :aria-pressed="mode === id"
                  @click="mode = id"
                >
                  {{ label }}
                  <b>{{ num(n, 0) }}</b>
                </button>
              </div>
              <p class="explain">
                涨跌幅差为日常减档案，1 基点等于 0.01
                个百分点。仅前后两次日期都一致时计算。单边记录可能来自覆盖范围不同。点收盘价查看当日日线。
              </p>
              <div
                v-if="subset.length"
                class="scroller"
                ref="list"
                tabindex="0"
                role="region"
                aria-label="日线核对明细"
              >
                <table>
                  <thead>
                    <tr>
                      <th>交易日</th>
                      <th>核对</th>
                      <th>档案收盘</th>
                      <th>档案涨跌</th>
                      <th>日常收盘</th>
                      <th>日常涨跌</th>
                      <th>差值 · 基点</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in subset" :key="row.day">
                      <td>{{ row.day }}</td>
                      <td>
                        <span :class="{ warn: row.kind === 'diverged' }">{{ comparison[row.kind] }}</span>
                      </td>
                      <template v-for="k in sources" :key="k">
                        <td>
                          <button
                            v-if="row[k]"
                            class="link"
                            :aria-label="'查看' + row.day + tapeName[k]"
                            @click="view(k, row.day)"
                          >
                            {{ num(row[k]?.[4], 4) }}
                          </button>
                          <template v-else>—</template>
                        </td>
                        <td
                          :class="tone(k === 'daily' ? row.dailyChange : row.archiveChange)"
                          :title="(k === 'daily' ? row.dailyPrevious : row.archivePrevious) || ''"
                        >
                          {{ pct(k === 'daily' ? row.dailyChange : row.archiveChange, 3) }}
                        </td>
                      </template>
                      <td :class="{ warn: row.kind === 'diverged' }">{{ num(row.difference, 3, true) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="hint" v-else>
                当前条件下没有对应日期
                <button class="link" @click="reset">清空筛选</button>
              </div>
              <Pager v-model:page="page" v-model:size="size" :total="filtered.length" :count="count" />
            </template>
          </template>
          <div v-else class="hint">暂无可展示的日线。可在行情页单独更新此股。</div>
        </template>
      </section>
    </dialog>
  </Teleport>
</template>
<style scoped src="./archive.css"></style>
