<script setup lang="ts">
import { computed, ref, onBeforeUnmount, onMounted, shallowRef, nextTick, defineAsyncComponent } from 'vue'
import {
  ArrowLeft,
  ArrowUpRight,
  Search,
  Files,
  Download,
  LoaderCircle,
  ChevronLeft,
  ChevronRight,
  ChartCandlestick,
  ChartNoAxesCombined,
} from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { openStock, viewQuote, message } from '../state'
import { dt, labels, safeLink, num } from '../format'
import type { FilingHistory, Market } from '../types'
const props = defineProps<{ market: Market; symbol?: string; studyFirst?: boolean }>()
const showStudy = ref(!!props.studyFirst && !props.symbol)
const FilingStudy = defineAsyncComponent(() => import('./FilingStudy.vue'))
const FilingPath = defineAsyncComponent(() => import('./FilingPath.vue'))
const showPath = ref('')
const pathKey = (v: FilingHistory['items'][number]) => v.symbol + '+' + v.number
defineEmits<{ back: [] }>()
const result = shallowRef<FilingHistory>()
const archive = computed(() => result.value?.archive)
const pending = ref(''),
  error = ref(''),
  q = ref(''),
  focus = ref(''),
  section = ref(''),
  start = ref(''),
  end = ref('')
const top = ref<HTMLElement>()
const page = computed(() => result.value?.page || 1)
const pages = computed(() => Math.max(1, Math.ceil((result.value?.total || 0) / (result.value?.size || 1))))
const filters = computed(() => ({
  m: props.market,
  symbol: props.symbol || '',
  q: q.value.trim(),
  focus: focus.value,
  section: section.value,
  start: start.value,
  end: end.value,
}))
const applied = ref('')
const signature = computed(() => JSON.stringify(filters.value))
const loading = computed(() => !!pending.value)
const dirty = computed(() => applied.value !== signature.value)
let task: AbortController | undefined
async function find(n = 1, jump = false) {
  showPath.value = ''
  task?.abort()
  const current = (task = new AbortController())
  pending.value = signature.value
  error.value = ''
  const request = filters.value
  try {
    const response = await api.filingHistory({ ...request, page: String(n) }, current.signal)
    if (!current.signal.aborted) {
      result.value = response
      applied.value = pending.value
    }
  } catch (e) {
    if (!current.signal.aborted) error.value = message(e)
  } finally {
    if (!current.signal.aborted) {
      pending.value = ''
      if (jump) {
        await nextTick()
        top.value?.scrollIntoView({ block: 'start' })
      }
    }
  }
}
onMounted(() => {
  if (!showStudy.value) find()
})
function returnToList(topic?: string) {
  showStudy.value = false
  if (topic) {
    q.value = start.value = end.value = ''
    section.value = topic === '全部分类' || topic === '有提示的标题' ? '' : topic
    focus.value = topic === '有提示的标题' ? 'flag' : ''
    find()
  } else if (!result.value && !loading.value) find()
}
onBeforeUnmount(() => task?.abort())
function reset() {
  q.value = focus.value = section.value = start.value = end.value = ''
  find()
}
function recent(days: number) {
  const day = archive.value?.to
  if (!day) return
  const t = new Date(day + 'T00:00:00Z')
  t.setUTCDate(t.getUTCDate() - days + 1)
  start.value = t.toISOString().slice(0, 10)
  end.value = day
  find()
}
function download() {
  const info = result.value
  if (!info) return
  csv(
    '知衡-' + labels[props.market] + '-' + (props.symbol || '市场') + '-历史公告-第' + info.page + '页',
    [
      '市场',
      '代码',
      '现简称',
      '公告简称',
      '展示时间（北京时间）',
      '公告日',
      '本机采集时间（UTC）',
      '公告编号',
      '标题',
      '来源类别',
      '标题分类',
      '标题提示',
      '来源',
    ],
    info.items.map((v) => [
      labels[props.market],
      v.symbol,
      v.name,
      v.issuer,
      v.displayed,
      v.noticeDay,
      v.observed,
      v.number,
      v.title,
      v.category,
      v.subject,
      v.level === 'info' ? '' : v.level === 'hold' ? '重点核对' : '待复核',
      v.url,
    ]),
  )
}
</script>

<template>
  <FilingStudy v-if="showStudy" @list="returnToList" @back="$emit('back')" />
  <section
    v-else
    class="filing-history"
    :class="symbol ? 'embedded' : 'card card-pad'"
    aria-label="历史公告检索"
    ref="top"
  >
    <div class="between wrap history-head">
      <h2 class="title-icon">
        <Files />
        {{ symbol || labels[market] }} · 历史公告
      </h2>
      <div class="rows wrap" v-if="!symbol">
        <button class="btn sm" @click="showStudy = true">
          <ChartNoAxesCombined />
          公告分类对照
        </button>
        <button class="link" @click="$emit('back')">
          <ArrowLeft />
          返回资讯追踪
        </button>
      </div>
    </div>
    <div class="lineage" v-if="archive">
      <span>公告日 {{ archive.from }} 至 {{ archive.to }}</span>
      <span>收录 {{ num(archive.days, 0) }} 个自然日</span>
      <span>最近采集 {{ dt(archive.fetched) }}</span>
      <span v-if="archive.missing || archive.partial" class="warn">
        缺 {{ archive.missing }} 日，{{ archive.partial }} 日不完整
      </span>
    </div>
    <form class="finder" @submit.prevent="find()">
      <label class="search">
        <Search />
        <input
          v-model="q"
          type="search"
          maxlength="80"
          aria-label="检索公告"
          :placeholder="symbol ? '标题、类别或公告编号' : '名称、代码、标题、表格类型或公告编号'"
        />
      </label>
      <select v-model="section" aria-label="公告分类" @change="find()">
        <option value="">全部分类</option>
        <option v-for="s in result?.sections" :key="s" :value="s">{{ s }}</option>
      </select>
      <select v-model="focus" aria-label="公告范围" @change="find()">
        <option value="">全部公告</option>
        <option value="flag">仅看提示</option>
        <option value="hold">重点核对</option>
        <option value="watch" v-if="!symbol">仅自选股</option>
      </select>
      <button type="submit" class="btn primary sm" :disabled="pending === signature">查询</button>
      <button type="button" class="btn sm" @click="reset">重置</button>
    </form>
    <div class="period">
      <label>
        展示时间
        <input type="date" v-model="start" aria-label="公告展示开始日" />
      </label>
      <label>
        至
        <input type="date" v-model="end" aria-label="公告展示结束日" />
      </label>
      <div class="dates">
        <button v-for="days in [7, 30, 90, 180]" :key="days" :disabled="!archive" @click="recent(days)">
          近 {{ days }} 日
        </button>
      </div>
    </div>
    <p class="guidance">
      东方财富公告索引，时间为北京时间。分类与提示仅按标题和公告类别识别，需打开原文核对。检索结果不改变评分。{{
        symbol ? '同代码的历史发行人可能变化。' : '按本机股票名录匹配，旧称以公告为准。'
      }}
    </p>
    <div v-if="loading" class="empty" role="status">
      <LoaderCircle class="spin" />
      正在检索本机公告…
    </div>
    <div v-else-if="error" class="warn-box" role="alert">
      {{ error }}
      <button class="link" @click="find()">重试</button>
    </div>
    <div v-else-if="!archive" class="empty">本地还没有公告索引。请在数据中心更新资讯。</div>
    <div v-else-if="dirty" class="empty">条件已修改，点击“查询”刷新结果。</div>
    <template v-else-if="result">
      <div class="between wrap tally">
        <span>
          共
          <b>{{ num(result.total, 0) }}</b>
          条{{ symbol ? '公告' : '公告与证券关联记录' }}
        </span>
        <div class="rows">
          <button class="btn sm" :disabled="!result.total" @click="download">
            <Download />
            导出本页
          </button>
          <button
            v-if="pages > 1"
            class="icon sm"
            aria-label="上一页公告"
            :disabled="page === 1"
            @click="find(page - 1, true)"
          >
            <ChevronLeft />
          </button>
          <span v-if="pages > 1">{{ page }} / {{ pages }}</span>
          <button
            v-if="pages > 1"
            class="icon sm"
            aria-label="下一页公告"
            :disabled="page === pages"
            @click="find(page + 1, true)"
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <div v-if="!result.total" class="empty">当前条件没有匹配到公告。来源或代码映射可能不完整。</div>
      <div class="results" v-else>
        <article v-for="v in result.items" :key="v.symbol + v.number" :class="{ single: !!symbol }">
          <div class="when" :title="'本机采集 ' + dt(v.observed, true)">
            <time :datetime="v.displayed">{{ v.displayed.slice(0, 16).replace('T', ' ') }}</time>
            <small v-if="v.noticeDay !== v.displayed.slice(0, 10)">公告日 {{ v.noticeDay }}</small>
          </div>
          <button
            class="ticker"
            v-if="!symbol"
            :disabled="!v.name"
            :title="v.name ? '现名 ' + v.name + ' · 查看研究计划' : '历史代码'"
            @click="openStock(market, v.symbol, 'plan')"
          >
            <b class="ellipsis">{{ v.issuer || v.name || v.symbol }}</b>
            <small>{{ v.symbol }}</small>
          </button>
          <div class="copy">
            <a :href="safeLink(v.url)" target="_blank" rel="noopener noreferrer">
              {{ v.title }}
              <ArrowUpRight />
            </a>
            <div class="tags">
              <span v-if="v.level !== 'info'" :class="v.level === 'hold' ? 'critical' : 'check'">
                {{ v.level === 'hold' ? '重点核对' : '待复核' }}
              </span>
              <span>{{ v.subject }}</span>
              <small v-if="v.category">{{ v.category }}</small>
              <small v-if="symbol && v.issuer">{{ v.issuer }}</small>
              <button
                v-if="v.name"
                class="link path-link"
                :aria-expanded="showPath === pathKey(v)"
                @click="showPath = showPath === pathKey(v) ? '' : pathKey(v)"
              >
                {{ showPath === pathKey(v) ? '收起走势' : '公告后走势' }}
              </button>
            </div>
          </div>
          <button
            v-if="v.name"
            class="icon sm quote"
            :aria-label="'查看行情 ' + v.symbol"
            title="在日线事件中定位公告"
            @click="viewQuote(market, v.symbol, v)"
          >
            <ChartCandlestick />
          </button>
          <FilingPath
            v-if="showPath === pathKey(v)"
            :market="market"
            :symbol="v.symbol"
            :number="v.number"
            class="response"
          />
        </article>
      </div>
      <footer v-if="pages > 1" class="rows">
        <button class="btn sm" :disabled="page === 1" @click="find(1, true)">首页</button>
        <button class="btn sm" :disabled="page === 1" @click="find(page - 1, true)">上一页</button>
        <span>{{ page }} / {{ pages }}</span>
        <button class="btn sm" :disabled="page === pages" @click="find(page + 1, true)">下一页</button>
        <button class="btn sm" :disabled="page === pages" @click="find(pages, true)">尾页</button>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.filing-history {
  min-width: 0;
  container-type: inline-size;
  scroll-margin-top: 14px;
}
.history-head,
.tally,
.finder,
.period,
.lineage {
  gap: 10px;
}
.embedded .history-head h2 {
  font-size: 15px;
}
.lineage,
.period,
.finder,
.tally,
.dates,
.period label,
.tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.period,
.lineage,
.tally,
.guidance,
footer {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.6;
}
.lineage {
  margin-top: 9px;
  gap: 5px 18px;
}
.finder {
  margin-top: 16px;
}
.finder input,
.finder select,
.period input {
  font-size: 12.5px;
  height: 34px;
  min-width: 0;
  color: var(--text);
}
.search {
  position: relative;
  display: flex;
  align-items: center;
  flex: 1 1 255px;
  min-width: 0;
}
.search input {
  width: 100%;
  padding-left: 32px;
}
.search .lucide {
  position: absolute;
  left: 10px;
  width: 15px;
  height: 15px;
  color: var(--muted);
}
.period {
  margin: 12px 0;
}
.period label {
  gap: 7px;
}
.period input {
  height: 30px;
  padding: 3px 8px;
}
.dates {
  gap: 3px;
}
.dates button {
  font-size: 12px;
  padding: 4px 7px;
  border-radius: 6px;
  color: var(--brand);
}
.dates button:hover {
  background: var(--brand-bg);
}
.guidance {
  margin: 10px 0 15px;
}
.tally {
  background: var(--flat);
  border-block: 1px solid var(--line);
  padding: 8px 12px;
}
.tally b {
  color: var(--ink);
}
.tally .rows {
  gap: 6px;
}
.results article {
  display: grid;
  grid-template-columns: 123px 136px minmax(0, 1fr) 32px;
  align-items: center;
  gap: 16px;
  border-bottom: 1px solid var(--line);
  padding: 13px 10px;
}
.results article.single {
  grid-template-columns: 126px minmax(0, 1fr) 28px;
}
article:hover {
  background: var(--flat);
}
.when,
.ticker {
  display: grid;
  gap: 4px;
  text-align: left;
  min-width: 0;
}
.when time {
  font-size: 11.5px;
  color: var(--sub);
  font-variant-numeric: tabular-nums;
}
small {
  font-size: 11px;
  color: var(--sub);
}
.ticker {
  font-size: 13px;
}
.copy {
  min-width: 0;
}
.tags .path-link {
  font-size: 11.5px;
  min-height: 22px;
  padding: 2px 5px;
  border-radius: 4px;
  color: var(--brand);
  background: var(--brand-bg);
}
.results article .response {
  grid-column: 1/-1;
  min-width: 0;
  grid-row: auto;
}
.copy a {
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.copy a:hover,
.ticker:hover b {
  color: var(--brand);
}
.copy .lucide {
  display: inline;
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin-left: 5px;
  color: var(--sub);
}
.tags {
  gap: 4px 8px;
  margin-top: 4px;
  font-size: 11px;
  color: var(--sub);
  overflow-wrap: anywhere;
}
.tags span {
  background: var(--blue-bg);
  color: var(--blue);
  padding: 2px 5px;
  border-radius: 4px;
}
.tags span.critical {
  background: var(--red-bg);
  color: var(--danger);
}
.tags span.check {
  background: var(--gold-bg);
  color: var(--gold);
}
footer {
  justify-content: center;
  margin-top: 16px;
  flex-wrap: wrap;
}
@container (max-width:710px) {
  .results article,
  .results article.single {
    grid-template-columns: minmax(0, 1fr) auto 26px;
    gap: 7px;
    align-items: center;
    padding: 13px 0;
  }
  .results article.single .when {
    grid-column: 1/3;
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .copy {
    grid-column: 1/-1;
  }
  .ticker {
    grid-row: 1;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .when {
    grid-row: 1;
    grid-column: 2;
  }
  .when time,
  .when small {
    font-size: 11px;
  }
  .quote {
    grid-row: 1;
    grid-column: 3;
  }
  .finder,
  .period {
    gap: 6px;
  }
  .finder .search {
    flex-basis: 100%;
  }
  .finder select {
    flex: 1 1 90px;
  }
  .tally {
    padding: 7px 2px;
  }
}
@container (max-width:390px) {
  .period label {
    flex-basis: 100%;
    justify-content: space-between;
  }
  .period input {
    width: 70%;
  }
  .ticker small {
    display: none;
  }
  .when time {
    font-size: 10px;
  }
  .tally .rows {
    gap: 1px;
  }
  .tags small {
    max-width: 100%;
  }
}
</style>
