<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import {
  Archive,
  Bookmark,
  ChevronDown,
  ClipboardCheck,
  Download,
  NotebookTabs,
  RotateCcw,
  Trash2,
  ArrowRight,
  Check,
  CircleHelp,
} from '@lucide/vue'
import { change, saved, go, openStock, batchRequest, openCalendar, market, horizon } from '../state'
import { labels, markets, num, pct, price, planDate, dt, horizonName } from '../format'
import type { Saved, Market } from '../types'
import { csv } from '../data'
import PlanDetail from '../components/PlanDetail.vue'
import FollowUp from '../components/FollowUp.vue'
import ForwardPanel from '../components/ForwardPanel.vue'
import type { FirstPlan } from '../reviewDates'
const ReviewSchedule = defineAsyncComponent(() => import('../components/ReviewSchedule.vue'))
const request = batchRequest.value
batchRequest.value = undefined
const fromDay = ref(request?.m === market.value && request.h === horizon.value ? request.day : undefined)
const view = ref<'personal' | 'system' | 'candidates' | 'path' | 'calendar'>(
  fromDay.value ? 'path' : openCalendar.value ? 'calendar' : 'personal',
)
openCalendar.value = false
const visited = ref(view.value === 'calendar')
watch(
  [market, horizon, view],
  () => {
    if (view.value === 'calendar') visited.value = true
    fromDay.value = undefined
  },
  { flush: 'sync' },
)
function showBatch(batch: FirstPlan) {
  go('journal', batch.market)
  horizon.value = batch.h
  view.value = 'path'
  fromDay.value = batch.day
}
const filter = ref<Market | 'all'>('all')
const current = ref('tracking')
const editing = ref<number>(),
  note = ref(''),
  remove = ref<number>(),
  expanded = ref(false)
const flagged = ref(false)
const group = computed(() =>
  saved.value.filter(
    (v) =>
      (filter.value === 'all' || filter.value === v.market) &&
      (current.value === 'all' || current.value === v.status),
  ),
)
const focus = computed(() => group.value.filter((x) => x.followUp.attention))
const rows = computed(() => (flagged.value ? focus.value : group.value))
const complete = computed(() => rows.value.filter((x) => x.review.state === 'complete'))
const triggered = computed(() => rows.value.filter((x) => x.review.return != null))
const categories = [
  ['tracking', '跟踪中'],
  ['reviewed', '已复盘'],
  ['archived', '已归档'],
  ['all', '全部'],
]
function toggle(v: Saved) {
  if (editing.value === v.id) {
    editing.value = undefined
    return
  }
  editing.value = v.id
  note.value = v.note
  expanded.value = false
  remove.value = undefined
}
watch([current, filter], () => {
  flagged.value = false
})
watch([current, filter, flagged], () => {
  editing.value = undefined
  remove.value = undefined
})
async function update(v: Saved, status: string) {
  const ok = await change(
    'journal',
    { id: v.id, status, note: note.value },
    status === 'delete' ? '计划已移除' : status === v.status ? '已保存复盘笔记' : '已更新计划状态',
  )
  if (ok && status !== v.status) {
    editing.value = undefined
    remove.value = undefined
  }
}
function download() {
  csv(
    '知衡-计划复盘',
    [
      '保存时间',
      '市场',
      '股票代码',
      '名称',
      '周期',
      '基准日',
      '观察日',
      '开盘北京时间',
      '首次复核日',
      '二次复核日',
      '到期日',
      '币种',
      '区间下沿',
      '区间上沿',
      '失效线',
      '复核线',
      '股数上限',
      '状态',
      '开盘价',
      '最新日期',
      '模拟收益率',
      '基准收益率',
      '原分数',
      '最新分数',
      '最新行情日',
      '核查提示',
      '笔记',
    ],
    rows.value.map((r) => [
      r.created,
      r.market,
      r.symbol,
      r.payload.name,
      r.horizon,
      r.day,
      r.payload.entry,
      dt(r.payload.opening, true),
      r.payload.midReview,
      r.payload.secondReview,
      r.payload.expires,
      r.payload.currency,
      r.payload.levels.low,
      r.payload.levels.high,
      r.payload.levels.invalid,
      r.payload.levels.review,
      r.payload.sizing.shares,
      r.review.label,
      r.review.opening,
      r.review.last,
      r.review.return,
      r.review.index,
      r.payload.score,
      r.followUp.score,
      r.followUp.asOf || '',
      r.followUp.labels.join('、'),
      r.note,
    ]),
  )
}
</script>
<template>
  <div class="between wrap">
    <div class="segment journal-tabs" aria-label="复盘视图">
      <button
        :class="{ on: view === 'personal' }"
        :aria-pressed="view === 'personal'"
        @click="view = 'personal'"
      >
        我保存的计划
      </button>
      <button :class="{ on: view === 'system' }" :aria-pressed="view === 'system'" @click="view = 'system'">
        系统首版跟踪
      </button>
      <button
        :class="{ on: view === 'candidates' }"
        :aria-pressed="view === 'candidates'"
        @click="view = 'candidates'"
      >
        候选检验
      </button>
      <button :class="{ on: view === 'path' }" :aria-pressed="view === 'path'" @click="view = 'path'">
        逐日复盘
      </button>
      <button
        :class="{ on: view === 'calendar' }"
        :aria-pressed="view === 'calendar'"
        @click="view = 'calendar'"
      >
        复核日历
      </button>
    </div>
    <small v-if="view !== 'calendar'">以收盘后取得的实际报价复核</small>
  </div>
  <ReviewSchedule
    v-if="visited"
    v-show="view === 'calendar'"
    :visible="view === 'calendar'"
    @select="showBatch"
  />
  <ForwardPanel
    v-if="view !== 'personal' && view !== 'calendar'"
    :candidates="view === 'candidates'"
    :path="view === 'path'"
    :day="fromDay"
  />
  <template v-else-if="view === 'personal'">
    <div class="between wrap">
      <div class="segment">
        <button :class="{ on: filter === 'all' }" @click="filter = 'all'">全部市场</button>
        <button v-for="m in markets" :key="m" :class="{ on: filter === m }" @click="filter = m">
          {{ labels[m] }}
        </button>
      </div>
      <div class="rows">
        <button
          class="btn"
          @click="flagged = !flagged"
          :class="{ tint: flagged }"
          :aria-pressed="flagged"
          :disabled="!flagged && !focus.length"
        >
          <ClipboardCheck />
          需复核 {{ focus.length }}
        </button>
        <button class="btn" @click="download" :disabled="!rows.length">
          <Download />
          导出复盘
        </button>
      </div>
    </div>
    <section class="card card-pad journal-head">
      <div class="between wrap">
        <h2 class="title-icon">
          <NotebookTabs />
          我的计划
        </h2>
        <small>按首次保存的价格条件跟踪</small>
      </div>
      <div class="summary">
        <div>
          <small>当前记录</small>
          <strong>{{ rows.length }}</strong>
        </div>
        <div>
          <small>开盘已触发</small>
          <strong>{{ triggered.length }}</strong>
        </div>
        <div>
          <small>已到期并有结果</small>
          <strong>{{ complete.length }}</strong>
        </div>
        <div>
          <small>到期正收益占比</small>
          <strong>
            {{
              pct(
                complete.length
                  ? complete.filter((v) => v.review.return! > 0).length / complete.length
                  : null,
                1,
                false,
                false,
              )
            }}
          </strong>
        </div>
      </div>
      <div class="hint">
        <CircleHelp />
        按下一个交易日开盘价机械判断是否进入观察区间，收盘更新后计算扣费表现。复核线和失效线只做标记，不假设可以按线成交。独立记录可能互相重叠，不能相加作为账户收益。
      </div>
    </section>
    <section class="card journal">
      <div class="tabs">
        <button v-for="[id, t] in categories" :key="id" :class="{ on: current === id }" @click="current = id">
          {{ t }}
        </button>
      </div>
      <div v-if="!rows.length" class="empty empty-plans">
        <Bookmark />
        <h3>{{ saved.length ? '当前分类没有记录' : '在第一次跟踪前保存计划' }}</h3>
        <p>保存时锁定股数、价格区间、风险假设和到期日。开盘后才保存的计划只留档，不会补记收益。</p>
        <button v-if="flagged" class="btn" @click="flagged = false">查看全部记录</button>
        <button v-else class="btn primary" @click="go('home')">
          查看今日计划
          <ArrowRight />
        </button>
      </div>
      <article v-for="r in rows" :key="r.id" class="entry">
        <button class="entry-head" :aria-expanded="editing === r.id" @click="toggle(r)">
          <span class="symbol left">
            <b class="ellipsis">{{ r.payload.name }}</b>
            <small>{{ labels[r.market] }} · {{ r.symbol }}</small>
          </span>
          <span>
            <b>{{ horizonName(r.horizon) }} · {{ r.horizon }} 日</b>
            <small>{{ r.day }}</small>
          </span>
          <span>
            <b>{{ price(r.payload.levels.low, r.market) }} – {{ price(r.payload.levels.high, r.market) }}</b>
            <small>
              {{ planDate(r.payload.entry, r.payload.asOf) }} 至
              {{ planDate(r.payload.expires, r.payload.asOf) }}
            </small>
          </span>
          <span>
            <span
              class="pill"
              :class="{ positive: r.review.state === 'complete', caution: r.review.invalidOn }"
            >
              {{ r.review.label }}
            </span>
            <small v-if="r.followUp.attention" class="warn">{{ r.followUp.labels[0] }}</small>
          </span>
          <span class="right">
            <b>{{ pct(r.review.return) }}</b>
            <small>{{ r.review.last || '待跟踪' }}</small>
          </span>
          <ChevronDown :class="{ flipped: editing === r.id }" />
        </button>
        <section v-if="editing === r.id" class="entry-body">
          <div class="between wrap original-info">
            <small>
              保存于 {{ dt(r.created, true) }} · {{ r.payload.currency }} · {{ r.payload.sizing.shares }} 股
            </small>
            <button
              v-if="!r.followUp.unavailable"
              class="link"
              @click="openStock(r.market, r.symbol, 'plan', String(r.horizon) as '5' | '63')"
            >
              查看最新研究
              <ArrowRight />
            </button>
          </div>
          <div v-if="r.review.return != null" class="metrics">
            <div>
              <small>首日开盘</small>
              <b>{{ price(r.review.opening, r.market) }}</b>
            </div>
            <div>
              <small>同段基准</small>
              <b>{{ pct(r.review.index) }}</b>
            </div>
            <div>
              <small>模拟盈亏</small>
              <b>{{ num(r.review.gain, 2, true) }}</b>
            </div>
            <div>
              <small>最差收盘</small>
              <b>{{ pct(r.review.worst) }}</b>
            </div>
            <div>
              <small>最好收盘</small>
              <b>{{ pct(r.review.best) }}</b>
            </div>
          </div>
          <p class="sub" v-if="r.review.invalidOn">首次收盘落至失效线或更低 {{ r.review.invalidOn }}</p>
          <p class="sub" v-if="r.review.reviewOn">首次收盘触及上方复核线 {{ r.review.reviewOn }}</p>
          <p class="sub" v-if="r.review.state === 'missed'">
            实际开盘 {{ price(r.review.opening, r.market) }}，没有模拟进入。
          </p>
          <FollowUp :record="r" />
          <button class="link view-original" @click="expanded = !expanded">
            <Bookmark />
            {{ expanded ? '隐藏' : '查看' }}当时计划
            <ChevronDown :class="{ flipped: expanded }" />
          </button>
          <div class="original" v-if="expanded"><PlanDetail :plan="r.payload" historical /></div>
          <textarea
            v-model="note"
            maxlength="2400"
            rows="4"
            aria-label="复盘笔记"
            placeholder="记录判断、实际变化、失效原因和下次需要调整的地方…"
          ></textarea>
          <div class="rows actions wrap">
            <button class="btn primary sm" @click="update(r, r.status)">
              <Check />
              保存笔记
            </button>
            <button class="btn sm" @click="update(r, 'reviewed')" v-if="r.status !== 'reviewed'">
              <ClipboardCheck />
              标记已复盘
            </button>
            <button class="btn sm" @click="update(r, 'tracking')" v-if="r.status !== 'tracking'">
              <RotateCcw />
              恢复跟踪
            </button>
            <button class="btn sm" @click="update(r, 'archived')" v-if="r.status !== 'archived'">
              <Archive />
              归档
            </button>
            <button
              class="icon danger push"
              @click="remove = r.id"
              v-if="remove !== r.id"
              aria-label="移除记录"
            >
              <Trash2 />
            </button>
            <span class="rows push" v-else>
              <button class="btn sm danger" @click="update(r, 'delete')">确认移除计划和笔记</button>
              <button class="btn sm" @click="remove = undefined">取消</button>
            </span>
          </div>
        </section>
      </article>
    </section>
  </template>
</template>
<style scoped>
@media (max-width: 650px) {
  .journal-tabs {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    width: 100%;
  }
  .journal-tabs button {
    grid-column: span 2;
    padding-inline: 3px;
    font-size: 12px;
  }
  .journal-tabs button:first-child,
  .journal-tabs button:nth-child(2) {
    grid-column: span 3;
  }
  .journal-tabs button {
    min-height: 36px;
  }
}
.summary,
.metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 18px;
  margin: 18px 0;
}
.summary strong {
  display: block;
  font-size: 25px;
  font-weight: 635;
}
.journal {
  overflow: hidden;
}
.tabs {
  padding: 4px 22px 0;
}
.entry {
  border-bottom: 1px solid var(--edge);
}
.entry:last-child {
  border: 0;
}
.entry-head {
  display: grid;
  width: 100%;
  grid-template-columns: minmax(140px, 1.35fr) 1fr 1.25fr 1fr 0.8fr 20px;
  align-items: center;
  gap: 16px;
  text-align: left;
  padding: 16px 22px;
  font-size: 13px;
}
.entry-head:hover,
.entry-head[aria-expanded='true'] {
  background: var(--flat);
}
.entry-head b,
.entry-head small,
.metrics b {
  display: block;
}
.entry-head small {
  margin-top: 2px;
}
.symbol {
  min-width: 0;
}
.symbol b {
  font-size: 14px;
}
.entry-body {
  padding: 18px 22px;
  border-top: 1px solid var(--line);
}
.view-original {
  margin: 16px 0;
}
.original {
  max-width: 720px;
  padding-bottom: 18px;
}
.flipped {
  transform: rotate(180deg);
}
textarea {
  width: 100%;
  min-height: 90px;
  display: block;
}
.actions {
  margin-top: 12px;
}
.metrics {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.empty-plans {
  min-height: 260px;
}
@media (max-width: 790px) {
  .entry-head {
    grid-template-columns: 1fr 1fr 1fr;
    padding: 13px;
    gap: 12px;
  }
  .entry-head .right {
    text-align: left;
  }
  .summary,
  .metrics {
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .tabs {
    padding-inline: 15px;
    gap: 16px;
  }
  .entry-body {
    padding: 14px;
  }
}
</style>
