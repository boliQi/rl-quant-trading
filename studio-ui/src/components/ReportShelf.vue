<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import {
  Archive,
  ArrowUpRight,
  BookOpen,
  ChevronRight,
  CircleCheck,
  ChartNoAxesCombined,
  Database,
  FileText,
  FolderOpen,
  Layers3,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldCheck,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { labels, markets } from '../format'
import { message } from '../state'
import { available, fileLabel, topics } from '../reportShelf'
import type { Shelf, LocalReport, Topic, Operation, FilePair } from '../reportShelf'
import type { Market, Horizon } from '../types'

const icons = { overview: Layers3, data: Database, signal: ChartNoAxesCombined, risk: ShieldCheck }
const data = ref<Shelf>()
const search = ref('')
const topic = ref<Topic | ''>('')
const venue = ref<Market | ''>('')
const period = ref<Horizon | ''>('')
const selected = ref('')
const loading = ref(false)
const problem = ref('')
const pending = ref<Operation>()
const checked = ref<Record<string, FilePair>>({})
const result = ref<{ id: string; text: string; error: boolean }>()
let controller: AbortController | undefined
const reports = computed(() => data.value?.reports ?? [])
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return reports.value.filter(
    (r) =>
      (!topic.value || r.topic === topic.value) &&
      (!venue.value || r.markets.includes(venue.value)) &&
      (!period.value || r.periods.includes(period.value)) &&
      (!query ||
        [r.title, r.question, r.finding, r.limit, r.day, topics[r.topic], r.file].some((text) =>
          text.toLowerCase().includes(query),
        )),
  )
})
const current = computed(() => filtered.value.find((r) => r.id === selected.value) ?? filtered.value[0])
const files = computed(() => current.value && (checked.value[current.value.id] ?? current.value))
watch(current, (entry) => {
  if (entry) selected.value = entry.id
})
function reset() {
  search.value = ''
  topic.value = ''
  venue.value = ''
  period.value = ''
}
function marketLabel(r: LocalReport) {
  return r.markets.length === markets.length ? '三地' : r.markets.map((m) => labels[m]).join(' / ')
}
async function refresh() {
  controller?.abort()
  const task = new AbortController()
  controller = task
  loading.value = true
  problem.value = ''
  result.value = undefined
  checked.value = {}
  try {
    const info = await api.reportShelf(task.signal)
    if (!task.signal.aborted) data.value = info
  } catch (exc) {
    if (!task.signal.aborted) problem.value = message(exc)
  } finally {
    if (!task.signal.aborted) loading.value = false
  }
}
async function perform(operation: Operation) {
  const id = current.value?.id
  const before = files.value
  if (!id || !before || pending.value || loading.value) return
  pending.value = operation
  result.value = undefined
  try {
    const res = await api.localReport(id, operation)
    if ('opened' in res) {
      if (operation === 'open') {
        checked.value[id] = { page: { ...before.page, state: 'verified' }, bundle: before.bundle }
      }
      result.value = {
        id,
        text: operation === 'open' ? '页面核验相符，已请求系统打开报告。' : '已请求打开本机 output 文件夹。',
        error: false,
      }
    } else {
      checked.value[id] = res
      const good = res.page.state === 'verified' && (!res.bundle || res.bundle.state === 'verified')
      result.value = {
        id,
        text: good ? '与登记时的文件内容一致。' : '部分文件缺失或有变化，请查看下方状态。',
        error: !good,
      }
    }
  } catch (exc) {
    if (operation === 'open') delete checked.value[id]
    result.value = { id, text: message(exc), error: true }
  } finally {
    pending.value = undefined
  }
}
onMounted(refresh)
onUnmounted(() => controller?.abort())
</script>
<template>
  <section class="card shelf" aria-label="本机研究报告">
    <div class="between wrap shelf-head">
      <div class="row">
        <div class="symbol"><BookOpen /></div>
        <div>
          <h2>本机研究报告</h2>
          <p v-if="reports.length">共 {{ reports.length }} 份 · 记录当时的研究结果，独立于今天的计划</p>
          <p v-else>查看保存在这台电脑的专题研究</p>
        </div>
      </div>
      <button class="btn sm" @click="refresh" :disabled="loading || !!pending">
        <RefreshCw :class="{ spin: loading }" />
        刷新目录
      </button>
    </div>
    <div class="empty" role="status" v-if="loading">
      <LoaderCircle class="spin" />
      正在读取报告目录
    </div>
    <div v-else-if="problem" class="hint caution" role="alert">
      <TriangleAlert />
      {{ problem }}
    </div>
    <div v-else-if="!reports.length" class="shelf-empty">
      <FolderOpen />
      <h3>还没有登记研究报告</h3>
      <p>仅列出已登记的本机 HTML 报告。请参阅项目使用手册中的「研究报告」，完成登记后刷新目录。</p>
    </div>
    <template v-else>
      <div class="shelf-controls">
        <div class="shelf-topics" role="group" aria-label="研究主题">
          <button :aria-pressed="!topic" @click="topic = ''">全部</button>
          <button v-for="(name, key) in topics" :key="key" :aria-pressed="key === topic" @click="topic = key">
            {{ name }}
          </button>
        </div>
        <div class="shelf-filter">
          <select aria-label="报告市场" v-model="venue">
            <option value="">全部市场</option>
            <option v-for="m in markets" :key="m" :value="m">{{ labels[m] }}</option>
          </select>
          <select aria-label="报告周期" v-model="period">
            <option value="">全部周期</option>
            <option value="5">5 日</option>
            <option value="63">63 日</option>
          </select>
          <label class="report-search">
            <Search />
            <input
              type="search"
              aria-label="搜索报告"
              maxlength="80"
              placeholder="标题、日期或内容"
              v-model="search"
            />
          </label>
        </div>
      </div>
      <div v-if="!current || !files" class="shelf-empty">
        <Search />
        <h3>没有匹配的报告</h3>
        <button class="btn" @click="reset">清除筛选</button>
      </div>
      <div v-else class="library">
        <div class="shelf-list">
          <div class="between count">
            <span>找到 {{ filtered.length }} 份</span>
            <span>按日期排列</span>
          </div>
          <select
            class="mobile-choice"
            aria-label="选择研究报告"
            :value="current.id"
            @change="selected = ($event.target as HTMLSelectElement).value"
          >
            <option v-for="r in filtered" :key="r.id" :value="r.id">{{ r.day }} · {{ r.title }}</option>
          </select>
          <div class="shelf-scroll" role="group" aria-label="报告列表">
            <button
              v-for="r in filtered"
              :key="r.id"
              :aria-pressed="current.id === r.id"
              @click="selected = r.id"
            >
              <span class="report-icon" :class="r.topic"><component :is="icons[r.topic]" /></span>
              <span class="grow">
                <strong>{{ r.title }}</strong>
                <small>{{ r.day }} · {{ marketLabel(r) }} · {{ topics[r.topic] }}</small>
              </span>
              <ChevronRight />
            </button>
          </div>
        </div>
        <article class="shelf-detail" aria-label="报告摘要">
          <div class="between wrap meta">
            <span class="row wrap">
              <span class="pill" :class="current.stage === 'interim' ? 'caution' : 'positive'">
                {{ current.stage === 'interim' ? '阶段结果' : '归档结果' }}
              </span>
              <span>{{ current.markets.map((m) => labels[m]).join(' / ') }}</span>
              <span>{{ current.periods.join('、') }} 日</span>
            </span>
            <time>{{ current.day }}</time>
          </div>
          <h3>{{ current.title }}</h3>
          <p class="shelf-question">{{ current.question }}</p>
          <div class="finding">
            <h4>
              <ChartNoAxesCombined />
              研究结果
            </h4>
            <p>{{ current.finding }}</p>
          </div>
          <div class="limit">
            <h4>
              <TriangleAlert />
              解读限制
            </h4>
            <p>{{ current.limit }}</p>
          </div>
          <div class="shelf-actions">
            <button
              class="btn primary"
              v-if="data?.canOpen"
              :disabled="!!pending || !available(files.page)"
              @click="perform('open')"
            >
              <LoaderCircle v-if="pending === 'open'" class="spin" />
              <ArrowUpRight v-else />
              打开报告
            </button>
            <button class="btn" @click="perform('verify')" :disabled="!!pending">
              <LoaderCircle v-if="pending === 'verify'" class="spin" />
              <ShieldCheck v-else />
              核验文件
            </button>
            <button class="btn" v-if="data?.canOpen" @click="perform('folder')" :disabled="!!pending">
              <FolderOpen />
              所在文件夹
            </button>
          </div>
          <div aria-live="polite">
            <div class="shelf-note" v-if="result?.id === current.id" :class="{ warn: result.error }">
              <TriangleAlert v-if="result.error" />
              <CircleCheck v-else />
              {{ result.text }}
            </div>
          </div>
          <div class="shelf-files" aria-label="文件状态">
            <div class="wrap row">
              <span :class="{ warn: !available(files.page) }">
                <FileText />
                HTML {{ fileLabel(files.page) }}
              </span>
              <span v-if="files.bundle" :class="{ warn: !available(files.bundle) }">
                <Archive />
                ZIP {{ fileLabel(files.bundle) }}
              </span>
            </div>
            <p>output / {{ current.file }}</p>
            <p v-if="!available(files.page)" class="warn">页面不可用，请核对本机文件后刷新目录。</p>
            <p v-else-if="data?.canOpen">
              打开前自动核验 HTML，随后交给系统默认应用。
              <template v-if="files.bundle">同名 ZIP 位于同一文件夹。</template>
            </p>
            <p v-else>请从项目目录打开上面的文件。</p>
          </div>
        </article>
      </div>
    </template>
  </section>
</template>
<style scoped src="./report-shelf.css"></style>
