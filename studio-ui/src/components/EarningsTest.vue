<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDownToLine, FileChartColumn, RefreshCw, TriangleAlert } from '@lucide/vue'
import { api } from '../api'
import { csv, resource } from '../data'
import { num, pct, tone } from '../format'
import { active, horizon, job, market, startTask } from '../state'
import { caseNames, scopeNames, type Scenario, type Scope } from '../sorting'

const { value, loading, error, retry } = resource(api.sortingReports)
const scope = ref<Scope>('full')
const scenario = ref<Scenario>('ten')
const names: Record<string, string> = {
  blend: '量价融合',
  quality: '加盈利质量',
  growth: '加盈利增长',
  both: '质量与增长',
}
const eraTitles: Record<string, string> = {
  early: '2011–2016',
  middle: '2017–2022',
  recent: '2023 年以来',
  wide: '当前股票池',
}
const running = computed(
  () => job.value?.running && job.value.action === 'sorting_reports' && job.value.market === market.value,
)
const tape = computed(() => value.value?.scopes[scope.value])
const sample = computed(() => tape.value?.periods[horizon.value])
const weight = computed(() => value.value?.weights[horizon.value])
const measure = computed(() => (sample.value?.sufficient ? '年化' : '累计'))
const chart = computed(() => {
  const rows = sample.value?.methods || {}
  const scale = Math.max(0.00001, ...Object.values(rows).map((r) => Math.abs(r.difference)))
  return Object.entries(rows).map(([k, row]) => ({
    k,
    ...row,
    length: (50 * Math.abs(row.difference)) / scale,
  }))
})
const eras = computed(() => {
  if (market.value !== 'us' || horizon.value !== '63') return []
  const obj = { ...value.value?.scopes.full?.eras, ...value.value?.scopes.wide?.eras }
  return Object.entries(obj)
    .filter(([, r]) => r[scenario.value])
    .map(([k, r]) => ({ k, ...r[scenario.value] }))
})
watch(value, (v) => {
  if (v && !v.scopes[scope.value]) scope.value = 'wide'
})
watch(job, (j, before) => {
  if (
    before?.running &&
    !j?.running &&
    j?.action === 'sorting_reports' &&
    j.done.some((r) => r.market === market.value)
  )
    retry()
})
function run() {
  startTask(() => api.maintain(market.value, 'sorting_reports', 0, active.value.id))
}
function download() {
  const v = value.value,
    t = tape.value,
    s = sample.value
  if (!v || !t || !s) return
  csv(
    '财报增量-' + market.value + '-' + horizon.value + '日-' + scope.value + '-' + t.asOf,
    [
      '市场',
      '证券范围',
      '持有交易日',
      '来源',
      '首个入选信号',
      '最后退出日',
      '入选信号数',
      '总信号数',
      '常规往返基点',
      '加压往返基点',
      '方法',
      '收益口径',
      '常规',
      '加压',
      '同组比融合差值',
      '胜融合组数',
      '胜指数组数',
      '起点数',
      '最深回撤',
      '持有价格指数',
    ],
    chart.value.map((r) => [
      active.value.name,
      scopeNames[scope.value],
      horizon.value,
      v.source,
      s.first,
      s.end,
      s.included,
      s.seen,
      v.cost,
      v.cost + v.extra,
      names[r.k],
      measure.value,
      r.net,
      r.stress,
      r.k === 'blend' ? null : r.difference,
      r.k === 'blend' ? null : r.wins,
      r.indexWins,
      s.count,
      r.worst,
      s.hold,
    ]),
  )
}
</script>

<template>
  <section class="card filing-study">
    <header class="between wrap">
      <div>
        <h2 class="title-icon">
          <FileChartColumn />
          财报能改善量价排名吗？
        </h2>
        <p v-if="value">
          {{ value.source }} ·
          <span class="as-of">档案披露截至 {{ value.through }}</span>
        </p>
        <p v-else>同一批交易日，比较加入盈利质量与增长前后的表现。</p>
      </div>
      <div class="rows wrap">
        <button v-if="chart.length" class="btn" @click="download">
          <ArrowDownToLine />
          导出对照
        </button>
        <button class="btn" :disabled="loading || job?.running" @click="run">
          <RefreshCw :class="{ spin: running }" />
          {{ running ? '正在检验' : value ? '在本机重算' : '开始本机检验' }}
        </button>
      </div>
    </header>
    <div v-if="loading" class="empty">正在核对财报日期</div>
    <div v-else-if="error" class="hint caution">
      {{ error }}
      <button class="link" @click="retry">重试</button>
    </div>
    <div v-else-if="!value" class="empty">
      <FileChartColumn />
      <h3>{{ running ? '正在匹配各期可用报告' : '尚无财报增量对照' }}</h3>
      <p>需要已导入的带披露日期的历史财报。只有覆盖足够的日子才会比较四份名单。</p>
    </div>
    <template v-else-if="tape && sample && weight">
      <div class="hint caution" v-if="value.stale || value.note">
        <TriangleAlert />
        <span>
          {{ value.stale ? '行情或财报已更新，当前为 ' + value.asOf + ' 的检验。' : '' }}{{ value.note }}
        </span>
      </div>
      <div class="between wrap scope-row">
        <div class="tabs" role="group" aria-label="财报股票范围">
          <button
            v-for="(name, key) in scopeNames"
            :key="key"
            :class="{ on: scope === key }"
            :aria-pressed="scope === key"
            :disabled="!value.scopes[key]"
            @click="scope = key"
          >
            {{ name }}
          </button>
        </div>
        <small>
          {{ num(tape.symbols, 0) }} 只证券 · {{ num(tape.records, 0) }} 份财报 · 行情至 {{ tape.asOf }}
        </small>
      </div>
      <div class="coverage-strip">
        <div>
          <span>入选信号日 / 可比较日</span>
          <strong>
            {{ num(sample.included, 0) }}
            <small>/ {{ num(sample.seen, 0) }}</small>
          </strong>
          <div class="coverage-rail">
            <i :style="{ width: (100 * sample.included) / Math.max(1, sample.seen) + '%' }" />
          </div>
        </div>
        <div>
          <span>入选日平均覆盖</span>
          <strong>{{ pct(sample.includedCoverage, 1, false, false) }}</strong>
          <small>最低要求 {{ pct(value.required, 0, false, false) }}</small>
        </div>
        <div v-if="chart.length">
          <span>各组有效轮次</span>
          <strong>
            {{ sample.least }}
            <template v-if="sample.least !== sample.most">–{{ sample.most }}</template>
            <small>轮</small>
          </strong>
          <small>{{ sample.count }} 个重叠起点</small>
        </div>
        <div v-if="chart.length">
          <span>同期持有价格指数</span>
          <strong :class="tone(sample.hold)">{{ pct(sample.hold) }}</strong>
          <small>{{ measure }}中位数 · 未计费</small>
        </div>
      </div>
      <template v-if="chart.length">
        <div class="between wrap period">
          <b>{{ sample.first }} 至 {{ sample.end }}</b>
          <span>
            持有 {{ horizon }} 个交易日 · 往返费率 {{ value.cost }} → {{ value.cost + value.extra }} 基点
          </span>
        </div>
        <p v-if="!sample.sufficient" class="warn">
          有起点不足一年或有效轮次少于 {{ sample.minimum }} 轮，仅显示累计结果。
        </p>
        <p v-if="scope === 'wide'" class="warn">按当前股票池回看，有存续偏差。与历史成分分开解读。</p>
        <p
          v-else-if="scope === 'recent' && sample.first === value.scopes.full?.periods[horizon].first"
          class="warn"
        >
          首个达标日与完整历史相同，两组使用相同样本。
        </p>
        <div class="compare-wrap">
          <table aria-label="财报增量比较">
            <thead>
              <tr>
                <th>前 10 名</th>
                <th>常规{{ measure }}</th>
                <th>加压{{ measure }}</th>
                <th>比融合（百分点）</th>
                <th>胜融合</th>
                <th>胜指数</th>
                <th>最深回撤</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in chart" :key="r.k">
                <th>{{ names[r.k] }}</th>
                <td>{{ pct(r.net) }}</td>
                <td>
                  <b :class="tone(r.stress)">{{ pct(r.stress) }}</b>
                </td>
                <td>
                  <div v-if="r.k !== 'blend'" class="diff" :class="tone(r.difference)">
                    <div>
                      <i
                        :style="{
                          width: r.length + '%',
                          left: (r.difference < 0 ? 50 - r.length : 50) + '%',
                        }"
                      />
                    </div>
                    {{ num(100 * r.difference, 2, true) }}
                  </div>
                  <small v-else>参照</small>
                </td>
                <td>{{ r.k === 'blend' ? '—' : r.wins + ' / ' + sample.count }}</td>
                <td>{{ r.indexWins }} / {{ sample.count }}</td>
                <td>{{ pct(r.worst, 1) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p>
          常规和加压收益取各组中位数。差值先按同一起点相减再取中位数。胜出组数按加压结果统计，回撤取常规费用下最差一组。
        </p>
      </template>
      <p class="hint caution" v-else>观察期内没有达到覆盖要求的完整持有期。缺失的部分不会填入零收益。</p>
      <details>
        <summary>测试怎么做的 · 质量占 {{ weight.quality }}%，增长占 {{ weight.growth }}%</summary>
        <p>
          每次从量价融合中拿出对应比重，分别加入净资产收益率、营收和净利润增长，或同时加入两者。缺失指标作中性处理。各方法使用相同有效日期，下一交易日开盘尝试进入，持有期末收盘尝试退出。
        </p>
        <p>
          报告公开和已知修订后才可用，报告期末距当时最多 180
          天。指标来源或历史修订仍可能有偏差。覆盖不足时不新建仓。试验不含估值、行业、新闻和实际资金限制，不直接修改计划。
        </p>
      </details>
    </template>
  </section>
  <section v-if="eras.length" class="card filing-study era-study">
    <header class="between wrap">
      <div>
        <h2>增长指标 · 分年代复核</h2>
        <p>独立从现金开始，比较 82% 融合加 18% 增长与原融合。固定持有 63 日。</p>
      </div>
      <select aria-label="增长复核持仓条件" v-model="scenario">
        <option v-for="(title, k) in caseNames" :key="k" :value="k">{{ title }}</option>
      </select>
    </header>
    <div class="compare-wrap">
      <table aria-label="美股分年代比较">
        <thead>
          <tr>
            <th>区间</th>
            <th>融合年化</th>
            <th>加增长年化</th>
            <th>持有指数</th>
            <th>胜融合</th>
            <th>胜指数</th>
            <th>最深回撤 · 融合 / 加增长</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in eras" :key="r.k">
            <th :title="r.start + ' 至 ' + r.end">{{ eraTitles[r.k] }}</th>
            <td>{{ pct(r.blend) }}</td>
            <td>
              <b :class="tone(r.growth)">{{ pct(r.growth) }}</b>
            </td>
            <td>{{ pct(r.hold) }}</td>
            <td>{{ r.wins }} / 63</td>
            <td>{{ r.indexWins }} / 63</td>
            <td>{{ pct(r.referenceDrawdown, 1) }} / {{ pct(r.drawdown, 1) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>
      表中策略均按加压年化比较。分段是看到整体结果后的追加复核，不能视作独立验证。当前股票池从 2025
      年开始，与近期样本重叠。
    </p>
  </section>
</template>
<style scoped>
.filing-study {
  min-width: 0;
  padding: 20px 24px;
  line-height: 1.6;
}
.filing-study p,
.filing-study small,
.filing-study .period {
  font-size: 12.5px;
  color: var(--sub);
}
.filing-study header p {
  margin-top: 4px;
}
.as-of {
  white-space: nowrap;
}
.filing-study header,
.period,
.scope-row {
  gap: 10px;
}
.scope-row {
  margin-block: 15px;
}
.filing-study p.warn {
  color: var(--gold);
  margin-block: 5px;
}
.filing-study .hint {
  margin: 13px 0;
}
.coverage-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  background: var(--flat);
  border-radius: 11px;
  margin-bottom: 14px;
  padding: 16px 0;
}
.coverage-strip > div {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  padding: 0 clamp(12px, 1.6vw, 24px);
  color: var(--sub);
  font-size: 12px;
}
.coverage-strip > div + div {
  border-left: 1px solid var(--line);
}
.coverage-strip strong {
  color: var(--text);
  font-weight: 630;
  font-size: 21px;
  line-height: 1.45;
}
.coverage-strip small {
  font-size: 12px;
  font-weight: 480;
}
.coverage-rail {
  height: 5px;
  background: var(--edge);
  border-radius: 8px;
  margin-top: 7px;
}
.coverage-rail i {
  height: 100%;
  display: block;
  background: var(--brand);
  border-radius: 8px;
}
.compare-wrap {
  max-width: 100%;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 10px;
  margin: 12px auto;
}
table {
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13px;
  text-align: right;
  white-space: nowrap;
  width: 100%;
}
th,
td {
  text-align: right;
  padding: 13px 12px;
  border-bottom: 1px solid var(--line);
}
th:first-child {
  text-align: left;
  position: sticky;
  left: 0;
  background: var(--surface);
  z-index: 1;
  font-weight: 560;
}
thead th,
thead th:first-child {
  color: var(--sub);
  background: var(--flat);
  font-weight: 480;
  font-size: 12px;
}
tbody tr:last-child > * {
  border-bottom: 0;
}
tbody tr:hover > * {
  background: var(--flat);
}
.diff {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 146px;
  margin-left: auto;
  font-weight: 550;
}
.diff div {
  height: 5px;
  background: var(--flat);
  position: relative;
  border-radius: 4px;
  width: 82px;
}
.diff div::before {
  position: absolute;
  content: '';
  top: -3px;
  left: 50%;
  height: 11px;
  width: 1px;
  background: var(--muted);
}
.diff i {
  position: absolute;
  top: 0;
  height: 100%;
  background: currentColor;
  border-radius: 4px;
}
details {
  margin-top: 13px;
  border-top: 1px solid var(--line);
  padding-top: 12px;
}
details p {
  margin-top: 8px;
}
summary {
  cursor: pointer;
  font-size: 13px;
  color: var(--brand);
  font-weight: 540;
}
.era-study select {
  padding: 6px 10px;
  border: 1px solid var(--edge);
  border-radius: 7px;
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
}
@media (max-width: 1180px) {
  .filing-study {
    padding: 16px;
  }
  th,
  td {
    padding: 11px 9px;
  }
}
@media (max-width: 760px) {
  .coverage-strip {
    grid-template-columns: 1fr 1fr;
    row-gap: 18px;
  }
  .coverage-strip > div:nth-child(3) {
    border: 0;
  }
  .coverage-strip strong {
    font-size: 18px;
  }
  .coverage-strip small {
    font-size: 11px;
  }
  .filing-study {
    padding: 14px 12px;
  }
  .filing-study h2 {
    font-size: 15px;
  }
  .scope-row button,
  .filing-study .btn {
    font-size: 12px;
    padding-inline: 8px;
  }
  .compare-wrap th,
  .compare-wrap td {
    font-size: 12px;
  }
  th:first-child {
    box-shadow: 2px 0 6px #09152808;
  }
  .period {
    gap: 3px;
  }
}
</style>
