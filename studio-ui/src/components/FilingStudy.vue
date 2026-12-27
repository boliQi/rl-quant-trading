<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import {
  ArrowLeft,
  ChartNoAxesCombined,
  ClipboardList,
  Download,
  Info,
  FileSearch,
  ListFilter,
} from '@lucide/vue'
import { api } from '../api'
import { resource, csv } from '../data'
import { active, market, go } from '../state'
import { dt, labels, num, pct, tone } from '../format'
import type { FilingScope, Span } from '../filingStudy'

defineEmits<{ list: [topic?: string]; back: [] }>()
const { value, loading, error, retry } = resource(api.filingStudy)
const data = computed(() =>
  value.value?.id === active.value.id && value.value.report?.market === market.value
    ? value.value.report
    : null,
)
const stats = computed(() => data.value?.stats)
const spans: Span[] = ['1', '5', '20', '63']
const h = ref<Span>('5')
const topic = ref('全部分类')
const scope = ref<FilingScope>('all')
const rows = computed(() =>
  Object.entries(data.value?.results[h.value] ?? {}).map(([key, groups]) => ({
    key,
    group: groups[scope.value],
  })),
)
const selected = computed(() => data.value?.results[h.value][topic.value]?.[scope.value])
const daily = computed(() => selected.value?.daily ?? [])
const i = ref(0)
watch(
  daily,
  (v) => {
    i.value = Math.max(v.length - 1, 0)
  },
  { immediate: true },
)
const pick = computed(() => daily.value[i.value])
const maxDelta = computed(() =>
  Math.max(0.00001, ...rows.value.map((r) => Math.abs(r.group.summary.excess ?? 0))),
)
const maxBar = computed(() => Math.max(0.00001, ...daily.value.map((r) => Math.abs(r[3]))))
const gap = (x?: number) => (x == null ? '—' : num(x * 100, 2, true))
const rate = (x?: number) => pct(x, 1, false, false)
const count = (n: number) => num(n, 0)
const activeScope = computed(() => (scope.value === 'single' ? '单份公告' : '全部窗口'))
function hover(e: PointerEvent) {
  const bounds = (e.currentTarget as HTMLElement).getBoundingClientRect()
  i.value = Math.max(
    0,
    Math.min(
      daily.value.length - 1,
      Math.floor(((e.clientX - bounds.left) / bounds.width) * daily.value.length),
    ),
  )
}
function writeDaily() {
  const report = data.value
  if (!report || !daily.value.length) return
  csv(
    '知衡-' +
      labels[market.value] +
      '-' +
      topic.value +
      '-' +
      activeScope.value +
      '-' +
      h.value +
      '日-' +
      report.asOf,
    [
      '市场',
      '基准',
      '收盘截至',
      '主题',
      '窗口范围',
      '交易日数',
      '基准收盘日',
      '可比较股票数',
      '当日个股涨跌中位数（%）',
      '与指数涨跌差（百分点）',
      '事后对照',
    ],
    daily.value.map(([day, n, move, delta]) => [
      labels[market.value],
      report.benchmark,
      report.asOf,
      topic.value,
      activeScope.value,
      h.value,
      day,
      n,
      move * 100,
      delta * 100,
      '按来源展示时间事后分组，可能包含事后补录资料',
    ]),
  )
}
function writeOverview() {
  const report = data.value
  if (!report) return
  csv(
    '知衡-' + labels[market.value] + '-公告分类对照-' + activeScope.value + '-' + report.asOf,
    [
      '市场',
      '基准',
      '收盘截至',
      '公告日起',
      '公告日止',
      '范围',
      '主题',
      '交易日数',
      '可比较窗口',
      '多文件窗口（含未完成）',
      '有效起点日',
      '首个起点',
      '末个起点',
      '涨跌中位数（%）',
      '相对基准中位数（百分点）',
      '跑赢天数占比（%）',
      '未到期',
      '起点缺价',
      '终点缺价',
      '异常跳变',
      '首个收盘已完成的公告',
      '收盘后采集',
      '按展示时间事后统计',
    ],
    spans.flatMap((span) =>
      Object.entries(report.results[span]).map(([key, groups]) => {
        const { summary: s, counts: c, multiple } = groups[scope.value]
        const units = (x?: number) => (x == null ? null : x * 100)
        return [
          labels[market.value],
          report.benchmark,
          report.asOf,
          report.from,
          report.to,
          activeScope.value,
          key,
          span,
          c.ok,
          multiple,
          s.days,
          s.first,
          s.last,
          units(s.median),
          units(s.excess),
          units(s.beat),
          c.pending,
          c.base,
          c.missing,
          c.jump,
          report.stats.available,
          report.stats.late,
          '同日先取股票中位数，跨日起点重叠',
        ]
      }),
    ),
  )
}
</script>
<template>
  <section class="card card-pad compare-filings" aria-label="公告分类对照">
    <div class="between wrap head">
      <h2 class="title-icon">
        <ChartNoAxesCombined />
        {{ labels[market] }} · 公告分类对照
      </h2>
      <div class="rows wrap">
        <button class="btn sm" @click="$emit('list')">
          <ClipboardList />
          回到公告检索
        </button>
        <button class="link" @click="$emit('back')">
          <ArrowLeft />
          返回资讯追踪
        </button>
      </div>
    </div>
    <p v-if="loading" role="status">正在读取本机对照结果…</p>
    <div v-else-if="error" class="rows wrap warn" role="alert">
      {{ error }}
      <button class="btn sm" @click="retry">重试</button>
    </div>
    <div v-else-if="!data || !stats || !selected" class="hint">
      <FileSearch />
      <div>
        <strong>尚无本市场的公告对照结果</strong>
        <p>在「历史库管理」中更新历史公告和长历史，再从「本机回测」重算公告分类对照。</p>
      </div>
      <button class="btn" @click="go('sources')">打开数据中心</button>
    </div>
    <template v-else>
      <div class="stamp-row">
        <span>公告日 {{ data.from }} 至 {{ data.to }}</span>
        <span>{{ count(stats.kept) }} 份文件合并为 {{ count(stats.windows) }} 个窗口</span>
        <span>{{ data.benchmark }} · {{ data.asOf }} 收盘</span>
        <button v-if="value?.stale" class="link warn" @click="go('sources')">资料已变动，前往重算</button>
      </div>
      <div class="reading">
        <Info />
        <span>
          同股两次收盘之间的公告只计一次。
          <template v-if="stats.available && stats.available === stats.late">
            已过首个收盘的 {{ count(stats.available) }} 份文件均在此后才采集。
          </template>
          <template v-else-if="stats.available">
            已过首个收盘的 {{ count(stats.available) }} 份文件中，{{ count(stats.late) }} 份在此后才采集。
          </template>
          按来源展示时间事后对照，不能据此推断因果或可交易收益。
        </span>
      </div>
      <div class="between wrap switches">
        <div class="rows wrap">
          <div class="segment compact" aria-label="公告观察期">
            <button
              v-for="t in spans"
              :key="t"
              :class="{ on: t === h }"
              :aria-pressed="h === t"
              @click="h = t"
            >
              {{ t }} 日
            </button>
          </div>
          <div class="segment compact" aria-label="同一窗口的文件数量">
            <button
              v-for="k in ['all', 'single'] as const"
              :key="k"
              :class="{ on: scope === k }"
              :aria-pressed="scope === k"
              @click="scope = k"
            >
              {{ k === 'all' ? '全部窗口' : '仅单份公告' }}
            </button>
          </div>
        </div>
        <button class="btn sm" @click="writeOverview">
          <Download />
          导出各期统计
        </button>
      </div>
      <div class="split">
        <div class="groups">
          <div class="group caption">
            <span>标题分类</span>
            <span>有效窗口</span>
            <span class="days">起点日</span>
            <span>涨跌中位</span>
            <span>
              相对指数
              <span class="wide">· 百分点</span>
            </span>
            <span class="beats">跑赢日占比</span>
          </div>
          <button
            class="group"
            v-for="{ key, group: g } in rows"
            :key="key"
            :aria-pressed="key === topic"
            :aria-label="key + '，' + count(g.summary.count) + ' 个有效窗口'"
            @click="topic = key"
          >
            <span>{{ key }}</span>
            <span>{{ count(g.summary.count) }}</span>
            <span class="days">{{ count(g.summary.days) }}</span>
            <span :class="tone(g.summary.median)">{{ pct(g.summary.median) }}</span>
            <span class="delta" :class="tone(g.summary.excess)">
              <i>
                <b
                  v-if="g.summary.excess"
                  :style="{
                    width: (Math.abs(g.summary.excess) * 50) / maxDelta + '%',
                    left: (g.summary.excess < 0 ? 50 + (g.summary.excess * 50) / maxDelta : 50) + '%',
                  }"
                ></b>
              </i>
              <span>{{ gap(g.summary.excess) }}</span>
            </span>
            <span class="beats">{{ rate(g.summary.beat) }}</span>
          </button>
          <p>
            各起点先取个股中位数，再跨日取中位数。有效起点不足
            {{ data.minimum }} 天时隐藏汇总值。含多种主题的窗口可出现在多行，各行不能相加。
          </p>
        </div>
        <section class="detail" aria-label="分类明细">
          <div class="between wrap">
            <h3>{{ topic }} · {{ h }} 日</h3>
            <button
              class="link"
              @click="$emit('list', topic)"
              title="查看此分类的全部可检索文件，包含不纳入统计的公告"
            >
              <ListFilter />
              查同类公告
            </button>
          </div>
          <div class="figures">
            <div>
              <span>相对指数中位</span>
              <strong :class="tone(selected.summary.excess)">
                {{ gap(selected.summary.excess) }}
                <small>百分点</small>
              </strong>
            </div>
            <div>
              <span>跑赢日占比</span>
              <strong>{{ rate(selected.summary.beat) }}</strong>
            </div>
            <div>
              <span>有效起点</span>
              <strong>
                {{ count(selected.summary.days) }}
                <small>天</small>
              </strong>
            </div>
          </div>
          <template v-if="pick">
            <div class="between wrap graph-title">
              <h4>各起点相对指数涨跌差</h4>
              <button class="link" @click="writeDaily">
                <Download />
                导出逐日
              </button>
            </div>
            <div class="hover-read" aria-live="polite">
              <time>{{ pick[0] }}</time>
              · {{ count(pick[1]) }} 只
              <span :class="tone(pick[3])">{{ gap(pick[3]) }} 个百分点</span>
            </div>
            <div class="chart" @pointermove="hover" @pointerdown="hover">
              <i v-for="(v, n) in daily" :key="v[0]" :class="[tone(v[3]), { picked: i === n }]">
                <b
                  :style="{
                    height: Math.max((Math.abs(v[3]) * 48) / maxBar, 0.4) + '%',
                    top: 50 - (Math.max(v[3], 0) * 48) / maxBar + '%',
                  }"
                ></b>
              </i>
              <input
                class="probe"
                type="range"
                aria-label="查看起点日"
                :aria-valuetext="pick[0]"
                min="0"
                :max="daily.length - 1"
                step="1"
                v-model.number="i"
              />
            </div>
            <div class="between dates">
              <span>{{ selected.summary.first }}</span>
              <span>{{ selected.summary.last }}</span>
            </div>
          </template>
          <p v-else class="hint">没有满足当前条件且已经到期的有效窗口。</p>
          <div class="audit">
            <div>
              可比较
              <b>{{ count(selected.counts.ok) }}</b>
            </div>
            <div>
              未到期
              <b>{{ count(selected.counts.pending) }}</b>
            </div>
            <div>
              起点缺价
              <b>{{ count(selected.counts.base) }}</b>
            </div>
            <div>
              终点缺价
              <b>{{ count(selected.counts.missing) }}</b>
            </div>
            <div>
              异常跳变
              <b>{{ count(selected.counts.jump) }}</b>
            </div>
            <div title="含尚未到期、无法核对的窗口">
              多文件窗口
              <b>{{ count(selected.multiple) }}</b>
            </div>
          </div>
        </section>
      </div>
      <details class="foot">
        <summary>
          核对样本与统计口径 · {{ count(stats.headers) }} 条索引 · {{ dt(data.created, true) }} 生成
        </summary>
        <p>
          以公告展示时最近一次完成的交易所收盘为起点，比较其后第 {{ h }} 个交易日的复权收盘涨跌和{{
            data.benchmark
          }}涨跌。恰逢收盘计入下一窗口。零成交不作有效收盘。跑赢日占比为当日股票涨跌中位数高于同期基准的起点天数占比。
        </p>
        <p>
          最近最多一年内，本地有 {{ stats.days }} 个公告日，期间缺 {{ stats.missing }} 日，{{
            stats.incomplete
          }}
          日不完整。{{ count(stats.symbols) }} 只相关证券中
          {{ count(stats.matched) }}
          只匹配到行情。单份公告只表示在已纳入统计的文件中没有同窗文件，仍可能存在其他消息。各窗口互有重叠，不能当作独立样本。
        </p>
        <p>
          未纳入的文件包括标识缺失或冲突 {{ count(stats.identity) }} 份，上市前
          {{ count(stats.unlisted) }} 份，时间异常 {{ count(stats.time) }} 份，行情范围外
          {{ count(stats.outside) }} 份，公告日不完整 {{ count(stats.partial) }} 份，其余证券不适用
          {{ count(stats.unsupported) }} 份。
          <span class="warn" v-if="stats.noListing">
            另有 {{ count(stats.noListing) }} 份缺上市日期，无法据此剔除上市前文件。
          </span>
        </p>
        <p>
          样本来自本机名录可关联的公告标题，按规则归类，未覆盖全部公司或所有公告。点「查同类公告」可查看该分类的全部索引，包含未纳入统计的文件。
        </p>
      </details>
    </template>
  </section>
</template>
<style scoped>
.compare-filings {
  min-width: 0;
  container-type: inline-size;
  font-variant-numeric: tabular-nums;
}
.head,
.switches,
.rows {
  gap: 9px;
}
.stamp-row,
.reading,
.hint {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  line-height: 1.65;
}
.stamp-row {
  flex-wrap: wrap;
  gap: 5px 18px;
  color: var(--sub);
  margin: 9px 0 14px;
}
.reading {
  background: var(--blue-bg);
  color: var(--blue);
  padding: 9px 12px;
  border-radius: 7px;
  align-items: flex-start;
}
.reading svg {
  margin-top: 2px;
  flex: none;
  width: 16px;
  height: 16px;
}
.switches {
  margin: 17px 0 12px;
}
.hint {
  padding: 24px 8px;
  flex-wrap: wrap;
}
.hint svg {
  color: var(--sub);
  margin-right: 8px;
}
.hint p {
  margin: 4px 0;
}
.split {
  display: grid;
  grid-template-columns: minmax(0, 1.7fr) minmax(335px, 1fr);
  gap: 18px;
  align-items: start;
}
.groups {
  min-width: 0;
}
.group {
  display: grid;
  grid-template-columns: minmax(91px, 1.1fr) 0.85fr 0.68fr 0.93fr minmax(97px, 1.55fr) 0.95fr;
  gap: 5px;
  width: 100%;
  align-items: center;
  min-height: 37px;
  border-bottom: 1px solid var(--line);
  text-align: right;
  padding: 3px 9px;
  font-size: 12px;
  line-height: 1.35;
  border-radius: 0;
  transition: none;
}
.group span:first-child {
  text-align: left;
}
button.group span:first-child {
  font-weight: 550;
}
.caption {
  color: var(--sub);
  background: var(--flat);
  border-radius: 6px 6px 0 0;
  min-height: 33px;
}
button.group:hover {
  background: var(--hover);
}
button.group[aria-pressed='true'] {
  background: var(--brand-bg);
  box-shadow: inset 3px 0 var(--brand);
}
button.group[aria-pressed='true'] > span:first-child {
  color: var(--brand);
}
.delta {
  display: flex;
  gap: 5px;
  align-items: center;
}
.delta i {
  flex: 1;
  height: 7px;
  position: relative;
  background: var(--line);
}
.delta i:before {
  content: '';
  position: absolute;
  height: 11px;
  top: -2px;
  left: 50%;
  border-left: 1px solid var(--muted);
}
.delta b {
  color: inherit;
  position: absolute;
  height: 100%;
  background: currentColor;
}
.delta span {
  min-width: 53px;
}
.groups p,
.foot p,
.detail p {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.7;
  margin: 9px 0 0;
}
.detail {
  padding: 15px;
  background: var(--flat);
  border-radius: 9px;
  border: 1px solid var(--edge);
  min-width: 0;
}
.detail h3,
.detail h4 {
  font-weight: 600;
  color: var(--ink);
  font-size: 15px;
  margin: 0;
}
.detail h4,
.detail .link {
  font-size: 12px;
}
.detail .link svg {
  width: 14px;
  height: 14px;
}
.figures {
  display: grid;
  grid-template-columns: 1.35fr 1fr 0.85fr;
  gap: 8px;
  margin: 15px 0;
  font-size: 12px;
  color: var(--sub);
}
.figures strong {
  display: block;
  font-size: 18px;
  line-height: 1.55;
  font-weight: 600;
}
.figures small {
  font-size: 11px;
  font-weight: 450;
}
.figures strong:not(.up, .down) {
  color: var(--ink);
}
.graph-title {
  padding-top: 12px;
  border-top: 1px solid var(--edge);
}
.hover-read {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  flex-wrap: wrap;
  margin: 9px 0 3px;
}
.hover-read span {
  margin-left: auto;
  font-weight: 600;
}
.chart {
  position: relative;
  display: flex;
  align-items: stretch;
  height: 109px;
  cursor: crosshair;
  touch-action: pan-y;
}
.chart:before {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  top: 50%;
  border-top: 1px solid var(--edge);
}
.chart i {
  position: relative;
  flex: 1;
  min-width: 0;
  opacity: 0.72;
}
.chart b {
  color: inherit;
  position: absolute;
  width: 84%;
  left: 8%;
  background: currentColor;
}
.chart i.picked {
  opacity: 1;
  background: var(--brand-bg);
  box-shadow: 0 0 0 1px var(--brand-edge);
}
.probe {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  pointer-events: none;
}
.chart:focus-within {
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}
.dates {
  font-size: 11px;
  color: var(--sub);
  margin: 6px 0;
}
.audit {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 20px;
  margin-top: 16px;
  padding-top: 11px;
  border-top: 1px solid var(--edge);
  color: var(--sub);
  font-size: 12px;
}
.audit div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
}
.audit b {
  color: var(--ink);
  font-weight: 550;
}
.foot {
  margin-top: 16px;
  border-top: 1px solid var(--edge);
  padding-top: 12px;
}
.foot summary {
  cursor: pointer;
  font-size: 12px;
  color: var(--brand);
}
@container (max-width:1010px) {
  .split {
    grid-template-columns: minmax(0, 1fr);
  }
  .audit {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@container (max-width:630px) {
  .group {
    grid-template-columns: minmax(80px, 1.2fr) 0.9fr 0.9fr minmax(83px, 1.4fr) 0.9fr;
    gap: 4px;
    padding-inline: 6px;
  }
  .group .days,
  .wide {
    display: none;
  }
}
@container (max-width:480px) {
  .group {
    grid-template-columns: minmax(78px, 1.1fr) 1fr 1fr minmax(61px, 1.08fr);
    font-size: 11px;
    gap: 2px;
  }
  .beats,
  .delta i {
    display: none;
  }
  .delta {
    justify-content: flex-end;
  }
  .detail {
    padding: 10px;
  }
  .audit {
    grid-template-columns: 1fr 1fr;
    gap: 6px 10px;
  }
  .figures {
    gap: 5px;
  }
  .figures strong {
    font-size: 15px;
  }
  .figures small {
    display: block;
  }
}
</style>
