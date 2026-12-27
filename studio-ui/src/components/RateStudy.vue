<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, ArrowUpRight, ChartNoAxesCombined, Download, LoaderCircle, RefreshCw } from '@lucide/vue'
import { active, market, message, go, home } from '../state'
import { num, labels, safeLink, dt, pct, tone } from '../format'
import { api } from '../api'
import { csv } from '../data'
import { chart, bucket, iso, level, rule, sameStudy, delta, type Study, type Point } from '../rates'
import ChartFrame from './ChartFrame.vue'
import RateValidation from './RateValidation.vue'
import { exportValidation } from '../rateValidation'

defineEmits<{ back: [] }>()
const data = shallowRef<Study>()
const error = ref('')
const loading = ref(false)
const exportError = ref('')
const saving = ref(false)
const retry = ref(0)
const indexCode = ref('')
const series = ref('')
const h = ref(63)
const since = ref(0)
const validating = ref(false)
const selected = ref(-1)
const cursor = ref<number>()
const query = computed(() => ({
  m: market.value,
  index: indexCode.value,
  series: series.value,
  h: String(h.value),
  validation: validating.value ? '1' : '0',
  since: String(since.value),
}))
let fileRequest: AbortController | undefined
const years = computed(() =>
  [1960, 1970, 1980, 1990, 2000, 2005, 2010, 2015, 2020, 2022, 2024, 2025].filter(
    (n) => n <= +active.value.asOf.slice(0, 4),
  ),
)
watch(
  [query, () => active.value.id, () => home.value?.revision, retry],
  async ([args], _, onCleanup) => {
    fileRequest?.abort()
    saving.value = false
    exportError.value = error.value = ''
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    loading.value = true
    cursor.value = undefined
    try {
      const fresh = await api.rates(args, ac.signal)
      if (!ac.signal.aborted) {
        data.value = fresh
        selected.value = fresh.result?.current?.group ?? -1
      }
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => fileRequest?.abort())
const measure = computed(() => data.value?.catalog.find((s) => s.key === data.value?.series))
const result = computed(() => data.value?.result)
const exportable = computed(() =>
  validating.value ? !!result.value?.validation?.tested : !!result.value?.first,
)
const title = computed(() => data.value?.indexes.find((s) => s.key === data.value?.index)?.name ?? '')
const topic = computed(() => result.value?.current)
const benchmark = computed(() => result.value?.rows[0])
const chosen = computed(() => result.value?.rows.find((r) => r.group === selected.value))
const options = computed(() =>
  measure.value && result.value?.chart.length
    ? chart(result.value.chart, measure.value, title.value)
    : undefined,
)
const reading = computed<Point | undefined>(() =>
  cursor.value == null ? result.value?.chart.at(-1) : result.value?.chart[cursor.value],
)
const examples = computed(
  () => result.value?.examples.filter((row) => selected.value === -1 || row.group === selected.value) ?? [],
)
const groupName = (tag: number) => (measure.value ? bucket(measure.value, tag) : '')
const value = (n: number | undefined | null) => (measure.value ? level(measure.value, n) : '—')
const score = (n: number) => (measure.value ? delta(measure.value, n) : '—')
const pp = (n: number | undefined) => (n == null ? '—' : num(n * 100, 2, true) + ' 个百分点')
async function saveRows() {
  const info = data.value
  const metric = measure.value
  if (!info || !metric || !result.value?.first || saving.value || loading.value) return
  exportError.value = ''
  saving.value = true
  const ac = new AbortController()
  fileRequest = ac
  try {
    const updated = await api.rates({ ...query.value, detail: '1' }, ac.signal)
    if (ac.signal.aborted) return
    if (!sameStudy(info, updated)) {
      exportError.value = '资料版本已变化，请先重新读取。'
      return
    }
    if (updated.result?.validation) {
      return exportValidation(info, title.value, metric, updated.result.validation)
    }
    if (!updated.result?.details?.length) throw new Error('所选样本已变化，请重新读取。')
    csv(
      labels[info.market] +
        '-' +
        title.value.replaceAll('/', '_') +
        '-' +
        metric.name.replaceAll('/', '_') +
        '-' +
        info.h +
        '日宏观对照-' +
        info.asOf,
      [
        '指数',
        '代码',
        '外部指标',
        '来源',
        '来源链接',
        '指标说明',
        '资料更新UTC',
        '对齐日',
        '指标日期',
        '读数',
        '对比日期',
        '对比读数',
        metric.rule === 'slope' ? '利差bp' : metric.rule === 'rate' ? '变动bp' : '变动百分数',
        '分组',
        '偏移交易日',
        '基准起点',
        '起点收盘',
        '基准终点',
        '终点收盘',
        '周期天数',
        '指数涨跌率',
      ],
      updated.result.details.map((r) => [
        title.value,
        info.index,
        metric.name,
        metric.source,
        safeLink(metric.url),
        metric.note,
        info.fetched,
        iso(r[0]),
        iso(r[1]),
        r[2],
        iso(r[3]),
        r[4],
        r[5],
        bucket(metric, r[6]),
        r[7],
        iso(r[8]),
        r[9],
        iso(r[10]),
        r[11],
        info.h,
        r[12],
      ]),
    )
  } catch (e) {
    if (!ac.signal.aborted) exportError.value = message(e)
  } finally {
    if (!ac.signal.aborted) saving.value = false
  }
}
</script>
<template>
  <section class="card card-pad rates" aria-label="宏观环境对照">
    <header class="between wrap">
      <div class="rows wrap">
        <button class="icon edge-button" aria-label="返回信息追踪" @click="$emit('back')">
          <ArrowLeft />
        </button>
        <div>
          <h2 class="title-icon">
            <ChartNoAxesCombined />
            宏观对照
          </h2>
          <small>
            {{ labels[market] }} ·
            {{ validating ? '逐年比较加入指标前后的方向误差' : '按利率、利差或汇率分组，比较后续指数表现' }}
          </small>
        </div>
      </div>
      <div class="rows wrap">
        <div v-if="data?.catalog.length" class="segment compact" role="group" aria-label="宏观研究方式">
          <button :class="{ on: !validating }" :aria-pressed="!validating" @click="validating = false">
            分组观察
          </button>
          <button :class="{ on: validating }" :aria-pressed="validating" @click="validating = true">
            滚动验证
          </button>
        </div>
        <button class="btn sm" :disabled="loading" @click="retry++">
          <RefreshCw :class="{ spin: loading }" />
          重新读取
        </button>
        <button class="btn sm" :disabled="!exportable || !!error || loading || saving" @click="saveRows">
          <LoaderCircle v-if="saving" class="spin" />
          <Download v-else />
          {{ validating ? '导出验证明细' : '导出全部窗口' }}
        </button>
      </div>
    </header>
    <div v-if="data?.catalog.length" class="choices">
      <label>
        股票指数
        <select
          aria-label="对照股票指数"
          :value="indexCode || data.index"
          @change="indexCode = ($event.target as HTMLSelectElement).value"
        >
          <option v-for="v in data.indexes" :value="v.key" :key="v.key" :disabled="!v.count">
            {{ v.name }}{{ v.count ? '' : ' · 待补' }}
          </option>
        </select>
      </label>
      <label>
        外部指标
        <select
          aria-label="对照外部指标"
          :value="series || data.series"
          @change="series = ($event.target as HTMLSelectElement).value"
        >
          <option v-for="v in data.catalog" :key="v.key" :value="v.key">{{ v.name }}</option>
        </select>
      </label>
      <label>
        对齐日起点
        <select aria-label="对照起始年份" v-model.number="since">
          <option :value="0">全部年份</option>
          <option v-for="n in years" :key="n" :value="n">{{ n }} 年起</option>
        </select>
      </label>
      <div class="segment compact" role="group" aria-label="宏观对照周期">
        <button v-for="d in [5, 63]" :aria-pressed="h === d" :key="d" :class="{ on: h === d }" @click="h = d">
          {{ d }} 日
        </button>
      </div>
    </div>
    <div v-if="exportError" class="hint caution">{{ exportError }}</div>
    <div v-if="loading" class="empty">
      <LoaderCircle class="spin" />
      正在对齐指标日期与指数收盘…
    </div>
    <div v-else-if="error" class="empty">
      {{ error }}
      <button class="btn" @click="retry++">重试</button>
    </div>
    <div v-else-if="!data || !measure || !result" class="empty">
      <h3>{{ !measure ? '本机还没有利率与汇率历史' : '指数历史待补' }}</h3>
      <p>
        在「数据中心 → 历史库管理 → 资料更新」中更新{{
          !measure ? '利率与汇率' : '指数行情'
        }}，然后重新打开对照。
      </p>
      <button class="btn" @click="go('sources')">前往数据中心</button>
    </div>
    <template v-else>
      <div v-if="data.failed || data.asOf !== data.end || active.stale" class="hint caution">
        <span v-if="data.failed">上次宏观更新失败，沿用原资料。</span>
        <span v-if="data.asOf !== data.end || active.stale">
          指数或市场行情尚未对齐最新收盘，请先核对日期。
        </span>
      </div>
      <RateValidation
        v-if="result.validation"
        :report="result.validation"
        :title="title || data.index"
        :h="data.h"
        :indicator="measure.name"
        :lag="data.lag"
      />
      <template v-else>
        <div class="summary-grid">
          <div>
            <small>指数截至 {{ data.end }} · 对齐环境</small>
            <strong>{{ topic ? groupName(topic.group) : '暂缺' }}</strong>
            <span v-if="topic">{{ topic.fixing }} · {{ value(topic.value) }}</span>
            <span v-else>近期读数缺失或跨统计口径</span>
          </div>
          <div>
            <small>{{ measure.rule === 'slope' ? '当期利差' : '约 ' + data.lookback + ' 天变动' }}</small>
            <strong>{{ topic ? score(topic.metric) : '—' }}</strong>
            <span v-if="topic?.prior">{{ topic.prior }} · {{ value(topic.previous) }}</span>
            <span v-else>
              {{ measure.rule === 'slope' ? '10 年期减 2 年期' : '至少滞后 ' + data.lag + ' 个自然日' }}
            </span>
          </div>
          <div class="accent">
            <small>{{ groupName(selected) }} · {{ h }} 日涨跌中位</small>
            <strong :class="tone(chosen?.median)">{{ pct(chosen?.median) }}</strong>
            <span>全部环境 {{ pct(benchmark?.median) }}</span>
          </div>
          <div>
            <small>所选组 · 上涨窗口占比中位</small>
            <strong>{{ pct(chosen?.positive, 1, false, false) }}</strong>
            <span>
              {{ num(chosen?.windows, 0) }} 个窗口 · {{ chosen?.offsets ?? 0 }} / {{ h }} 个起点可比
            </span>
          </div>
        </div>
        <p class="method">
          {{ rule(measure) }} 只比较已走完的指数区间。窗口有重叠，上涨比例不能当作未来概率。
        </p>
        <div class="between wrap section-row">
          <h3>{{ title }} · 分组表现</h3>
          <small v-if="result.first">
            {{ result.first }} 至 {{ result.last }} 对齐 · 收盘计至 {{ result.end }}
          </small>
        </div>
        <div v-if="!result.first" class="hint caution">所选区间没有完整可比窗口，可切换起始年份或周期。</div>
        <template v-else>
          <div class="table-scroll">
            <table aria-label="外部环境与指数表现">
              <thead>
                <tr>
                  <th>分组</th>
                  <th>窗口</th>
                  <th>有效起点</th>
                  <th>涨跌中位</th>
                  <th>相对全部</th>
                  <th>上涨占比</th>
                  <th>中位数范围</th>
                  <th>最差单窗</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in result.rows" :key="row.group" :class="{ picked: selected === row.group }">
                  <td>
                    <button class="link" :aria-pressed="selected === row.group" @click="selected = row.group">
                      {{ groupName(row.group) }}
                    </button>
                  </td>
                  <td>{{ num(row.windows, 0) }}</td>
                  <td :title="'各起点 ' + row.minCount + ' 至 ' + row.maxCount + ' 个窗口'">
                    {{ row.offsets }} / {{ h }}
                  </td>
                  <td :class="tone(row.median)">{{ pct(row.median) }}</td>
                  <td>{{ row.group === -1 ? '—' : pp(row.relative) }}</td>
                  <td>{{ pct(row.positive, 1, false, false) }}</td>
                  <td>{{ row.median == null ? '样本不足' : pct(row.low) + ' ～ ' + pct(row.high) }}</td>
                  <td>{{ pct(row.worst) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p>
            每个起点每隔 {{ h }} 个指数收盘日取一次，组内至少
            {{ data.minimum }}
            个窗口才统计。先算各起点中位数或上涨占比，再取起点之间的中位数。相对全部按同起点配对，最差单窗取该组所有窗口的最低涨跌。
          </p>
          <p v-if="result.rows.some((r) => r.offsets < h)" class="warn">
            部分起点样本不足，请核对可比起点数。空白收益表示没有足够样本。
          </p>
          <div class="between wrap section-row">
            <h3>历史走势</h3>
            <small>上方为指数，下方为对齐读数 · 拖动底部滑块缩放</small>
          </div>
          <div v-if="reading" class="readout rows wrap">
            <b>{{ iso(reading[0]) }}</b>
            <span>
              {{ title }}
              <strong>{{ num(reading[3]) }}</strong>
            </span>
            <span>
              {{ measure.name }}
              <strong>{{ value(reading[2]) }}</strong>
            </span>
            <small>{{ reading[1] ? '观测 ' + iso(reading[1]) : '缺少可比读数' }}</small>
          </div>
          <div v-if="options" class="plot">
            <ChartFrame label="外部指标与指数历史" :options="options" @cursor="cursor = $event" />
          </div>
          <div class="between wrap section-row">
            <h3>最近完整窗口 · {{ groupName(selected) }}</h3>
            <small>点上方分组名切换 · 各组列出最近 5 个可用窗口</small>
          </div>
          <div v-if="examples.length" class="table-scroll">
            <table aria-label="宏观对照近期窗口">
              <thead>
                <tr>
                  <th>对齐日</th>
                  <th>指标日期</th>
                  <th>读数</th>
                  <th>{{ measure.rule === 'slope' ? '利差' : '变动' }}</th>
                  <th>环境</th>
                  <th>指数起点</th>
                  <th>终点</th>
                  <th>涨跌</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="v in examples" :key="v.day">
                  <td>{{ v.day }}</td>
                  <td>{{ v.fixing }}</td>
                  <td>{{ value(v.value) }}</td>
                  <td :title="v.prior ? v.prior + ' · ' + value(v.previous) : ''">{{ score(v.metric) }}</td>
                  <td>{{ groupName(v.group) }}</td>
                  <td>{{ v.entry }}</td>
                  <td>{{ v.exit }}</td>
                  <td :class="tone(v.change)">{{ pct(v.change) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else>所选环境暂无完整窗口。</p>
        </template>
      </template>
      <div class="notes">
        <h3>时间口径和来源</h3>
        <p>
          指标读数至少落后对齐日 {{ data.lag }} 个自然日。{{
            result.validation
              ? '延后组至少落后 ' + result.validation.delay + ' 个自然日。' + rule(measure)
              : ''
          }}{{
            measure.rule === 'slope' ? '' : '变化从指标日往前找 ' + data.lookback + ' 天的读数。'
          }}目标日期缺数据时仅向前查找，最多 {{ data.maxAge }} 天。以对齐日之后的下一次指数收盘为起点，再经过
          {{ h }} 次收盘计算涨跌。
        </p>
        <p>
          排除缺少前段历史 {{ num(result.uncovered, 0) }} 窗，读数不足或跨统计口径
          {{ num(result.missing, 0) }} 窗，指数收盘记录相隔超过 {{ data.maxGap }} 天
          {{ num(result.gaps, 0) }} 窗。另有 {{ result.pending }} 个已对齐但未走完的窗口。
        </p>
        <p>
          指数数据来自{{ data.source }}，本机可查 {{ data.start }} 至
          {{ data.end }}。部分指数含发布前回溯值。{{
            result.validation ? '' : '图形抽样展示，各组计算使用完整日线。'
          }}只统计指数点位，未计成本与分红，不模拟个股成交。
        </p>
        <p>
          <a class="link" :href="safeLink(measure.url)" target="_blank" rel="noopener noreferrer">
            {{ measure.source }}
            <ArrowUpRight />
          </a>
          · {{ measure.first }} 至 {{ measure.last }} · {{ num(measure.count, 0) }} 个读数 · 最近更新
          {{ dt(data.fetched, true) }}。{{ measure.note }}
        </p>
        <p>
          采用当前能取得的历史版本，可能包含修订。观测日不等同于发布日。分组和门槛用于观察历史差异，不代表因果或可交易信号，不进入评分与计划。
        </p>
      </div>
    </template>
  </section>
</template>
<style scoped>
.rates {
  container-type: inline-size;
  min-width: 0;
  font-size: 13px;
  overflow: hidden;
  font-variant-numeric: tabular-nums;
}
header,
.rows,
.between {
  gap: 10px;
}
small,
.rates p {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.75;
}
.rates p.warn {
  color: var(--gold);
}
.rates p {
  margin: 8px 0 0;
}
header small {
  display: block;
  margin-top: 3px;
}
.choices {
  display: grid;
  grid-template-columns: minmax(158px, 1.1fr) minmax(192px, 1.3fr) minmax(124px, 0.8fr) auto;
  gap: 13px;
  align-items: end;
  margin: 19px 0 16px;
}
.choices label {
  display: grid;
  color: var(--sub);
  font-size: 12px;
  gap: 6px;
  min-width: 0;
}
.choices select {
  width: 100%;
  min-width: 0;
  font-size: 13px;
}
.choices .segment button {
  min-width: 52px;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.summary-grid > div {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 13px;
  background: var(--flat);
  min-width: 0;
}
.summary-grid > div.accent {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
}
.summary-grid span {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.55;
}
.summary-grid strong {
  font-size: 21px;
  font-weight: 620;
  overflow-wrap: anywhere;
}
.rates .method {
  margin-top: 11px;
}
.section-row {
  margin: 20px 0 10px;
  padding-top: 17px;
  border-top: 1px solid var(--line);
}
h3 {
  font-size: 15px;
  margin: 0;
  line-height: 1.5;
}
td button {
  font-size: 13px;
}
.picked td {
  background: var(--brand-faint);
}
.plot {
  height: 375px;
  min-width: 0;
}
.readout {
  font-size: 12px;
  min-height: 29px;
}
.readout span:first-of-type strong {
  color: var(--blue);
}
.readout span:last-of-type strong {
  color: var(--brand);
}
.notes {
  background: var(--flat);
  border-radius: 10px;
  padding: 14px;
  margin-top: 17px;
}
.notes .link {
  font-size: 12px;
  white-space: normal;
  overflow-wrap: anywhere;
}
.notes .lucide {
  width: 13px;
}
@container (max-width:860px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .choices {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .choices .segment {
    justify-self: start;
  }
}
@container (max-width:480px) {
  .summary-grid {
    gap: 6px;
  }
  .summary-grid strong {
    font-size: 17px;
  }
  .summary-grid > div {
    padding: 9px;
    gap: 4px;
  }
  .summary-grid small,
  .summary-grid span {
    font-size: 11px;
  }
  .choices {
    gap: 8px;
    grid-template-columns: 1fr auto;
  }
  .choices label:nth-child(-n + 2) {
    grid-column: 1/-1;
  }
  .choices .segment button {
    min-width: 45px;
  }
  .plot {
    height: 300px;
  }
  .notes {
    padding: 10px;
  }
}
</style>
