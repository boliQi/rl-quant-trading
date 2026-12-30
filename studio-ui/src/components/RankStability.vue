<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ArrowDownToLine,
  ArrowUpRight,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  Info,
  RefreshCw,
  Search,
} from '@lucide/vue'
import { active, market, horizon, job, openStock, startTask } from '../state'
import { labels, dt, num } from '../format'
import { api } from '../api'
import { resource, csv } from '../data'
import { titles } from '../sorting'
import { axes, rankTrial, type RankAxis } from '../rankStability'

const { value, loading, error, retry } = resource(api.rankStability)
const report = computed(() =>
  value.value?.snapshot === active.value?.id &&
  value.value?.market === market.value &&
  value.value?.asOf === active.value?.asOf &&
  !active.value?.coverage.provisional
    ? value.value
    : null,
)
const period = computed(() => report.value?.periods[horizon.value])
const running = computed(
  () => job.value?.action === 'rank_stability' && job.value.running && job.value.market === market.value,
)
const options = { joined: '入围过', plan: '计划名单', all: '全部评分' }
const scope = ref<keyof typeof options>('joined')
const axis = ref<RankAxis>('overall')
const top = ref('5')
const sort = ref('place')
const query = ref('')
const page = ref(1)
const selected = ref('')
const side = ref<HTMLElement>()
const matrix = ref<HTMLElement>()
function jump(el?: HTMLElement) {
  if (!el) return
  el.focus({ preventScroll: true })
  el.scrollIntoView({ block: 'nearest' })
}
async function choose(symbol: string) {
  selected.value = symbol
  await nextTick()
  if (window.matchMedia('(max-width:1060px)').matches) jump(side.value)
}
function returnToRow() {
  jump(matrix.value?.querySelector<HTMLButtonElement>('[aria-pressed=true]') || undefined)
}
const pageSize = 10
const plan = computed(() => new Set(active.value?.plans[horizon.value]?.items.map((x) => x.symbol) || []))
const threshold = computed(() =>
  top.value === 'tenth' ? Math.ceil((period.value?.rows.length || 0) / 10) : Number(top.value),
)
const data = computed(() =>
  period.value?.rows.length ? rankTrial(period.value, axis.value, threshold.value) : null,
)
const filtered = computed(() => {
  if (!data.value) return []
  const items =
    scope.value === 'joined'
      ? data.value.union
      : scope.value === 'plan'
        ? data.value.rows.filter((r) => plan.value.has(r.symbol))
        : data.value.rows
  const q = query.value.trim().toLowerCase()
  const result = items.filter(
    (r) => !q || [r.name, r.symbol, r.sector].some((s) => s.toLowerCase().includes(q)),
  )
  if (sort.value === 'span') result.sort((a, b) => b.span - a.span)
  if (sort.value === 'times') result.sort((a, b) => b.times - a.times)
  return result
})
const part = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const pages = computed(() => Math.ceil(filtered.value.length / pageSize))
const detail = computed(() => part.value.find((x) => x.symbol === selected.value) ?? part.value[0])
watch(job, (j, before) => {
  if (
    before?.running &&
    !j?.running &&
    j?.action === 'rank_stability' &&
    j.done.some((v) => v.market === market.value)
  )
    retry()
})
watch(
  period,
  (cur) => {
    if (!cur) return
    scope.value = 'joined'
    query.value = ''
    axis.value = cur.method === 'blend' ? 'overall' : 'blend'
    top.value = '5'
    sort.value = 'place'
  },
  { immediate: true },
)
watch(filtered, () => {
  page.value = 1
  selected.value = ''
})
watch(page, () => {
  selected.value = ''
})
function setScope(key: keyof typeof options) {
  scope.value = key
  query.value = ''
}
function compute() {
  startTask(() => api.maintain(market.value, 'rank_stability', 0, active.value.id))
}
function exportView() {
  const p = period.value
  if (!p || !data.value) return
  const seeds = p.seeds.map((seed, i) => (i ? '复算' + i : '原训练') + '(' + seed + ')')
  csv(
    '排名稳定性-' + market.value + '-' + active.value.asOf + '-' + horizon.value + '日-' + axes[axis.value],
    [
      '市场',
      '收盘日',
      '版本',
      '周期',
      '量价主方法',
      '代码',
      '名称',
      '行业',
      '在计划名单',
      '对照口径',
      '前几名',
      '入围次数',
      '最好名次',
      '最末名次',
      '跨度',
      ...seeds.map((x) => x + '综合名次'),
      ...seeds.map((x) => x + '综合分'),
      ...seeds.map((x) => x + '融合名次'),
      '五次树百分位平均后融合名次',
      '训练标签截至',
    ],
    filtered.value.map((r) => [
      labels[market.value],
      active.value.asOf,
      active.value.id,
      horizon.value,
      titles[p.method],
      r.symbol,
      r.name,
      r.sector,
      plan.value.has(r.symbol) ? '是' : '否',
      axes[axis.value],
      data.value!.n,
      r.times,
      r.best,
      r.last,
      r.span,
      ...r.overall,
      ...r.scores,
      ...r.blend,
      r.pooled,
      p.training.lastLabel,
    ]),
  )
}
</script>

<template>
  <section class="card stability" aria-label="当期排名稳定性">
    <header class="between wrap">
      <div>
        <h2 class="title-icon">
          <ChartNoAxesCombined />
          排名稳定性
        </h2>
        <p>
          {{ labels[market] }} · {{ horizon }} 日 · {{ active.asOf }} 收盘
          <span class="rated-size" v-if="period">· {{ num(period.rows.length, 0) }} 只评分股</span>
        </p>
      </div>
      <div v-if="data && period" class="between wrap controls">
        <div class="switch" role="group" aria-label="排名稳定性口径">
          <button v-for="(name, key) in axes" :key="key" :aria-pressed="axis === key" @click="axis = key">
            {{ name }}
          </button>
        </div>
        <label>
          入围范围
          <select v-model="top" aria-label="稳定性入围范围">
            <option value="5">前 5 名</option>
            <option value="10">前 10 名</option>
            <option value="tenth">前 10%</option>
          </select>
        </label>
      </div>
      <div class="rows wrap trial-actions">
        <button
          class="btn sm"
          v-if="period"
          :disabled="!filtered.length"
          @click="exportView"
          aria-label="导出对照"
          title="导出对照"
        >
          <ArrowDownToLine />
          <span>导出对照</span>
        </button>
        <button
          class="btn sm"
          :class="{ primary: !period }"
          :aria-label="running ? '正在复算' : period ? '重新计算' : '本机复算两个周期'"
          :title="running ? '正在复算' : period ? '重新计算' : '本机复算两个周期'"
          :disabled="loading || job?.running || active.coverage.provisional"
          @click="compute"
        >
          <RefreshCw />
          <span>{{ running ? '正在复算' : period ? '重新计算' : '本机复算两个周期' }}</span>
        </button>
      </div>
    </header>
    <div v-if="loading" class="empty">正在读取当前版本</div>
    <div v-else-if="error" class="empty">
      {{ error }}
      <button class="link" @click="retry">重试</button>
    </div>
    <div v-else-if="!data || !period" class="intro">
      <h3>
        {{
          active.coverage.provisional
            ? '等待完整收盘数据'
            : running
              ? '正在核对本期综合分与原名次'
              : '换一次训练，哪些股票仍在前列？'
        }}
      </h3>
      <p>
        保留相同的行情、股票和规则，复现原训练，再换四个固定随机种子重新训练树模型。可分别查看前五名、计划候选和全体评分股。
      </p>
      <small>离线运行，需安装 LightGBM。仅供检查排名对随机抽取特征的敏感程度，保留原评分和模拟计划。</small>
    </div>
    <template v-else>
      <div class="explain">
        <Info />
        <span v-if="period.method === 'blend'">
          本期量价采用模型融合，占综合分
          {{ period.priceWeight }}%。仅改变树模型的随机种子，财报、行业和各项扣分保持不变。
        </span>
        <span v-else>
          本期量价采用{{ titles[period.method] }}，树模型未参与评分。综合名次固定，融合名次仅作对照。
        </span>
      </div>
      <div class="figures" aria-label="全池名次统计">
        <div class="primary-stat">
          <span>五次都进前 {{ num(data.n, 0) }} 名</span>
          <b>
            {{ num(data.every.length, 0) }}
            <em>/ {{ num(data.n, 0) }} 只</em>
          </b>
        </div>
        <div>
          <span>至少一次入围</span>
          <b>
            {{ num(data.union.length, 0) }}
            <em>只</em>
          </b>
        </div>
        <div>
          <span>名次有变化</span>
          <b>
            {{ num(data.changed, 0) }}
            <em>/ {{ num(period.rows.length, 0) }} 只</em>
          </b>
        </div>
        <div>
          <span>名次跨度中位数</span>
          <b>
            {{ num(data.median, Number.isInteger(data.median) ? 0 : 1) }}
            <em>位</em>
          </b>
        </div>
      </div>
      <div class="filters between wrap">
        <div class="switch" role="group" aria-label="对照股票范围">
          <button
            v-for="(name, key) in options"
            :key="key"
            :aria-pressed="scope === key"
            @click="setScope(key)"
          >
            {{ name }}
          </button>
        </div>
        <div class="rows wrap search">
          <label>
            <Search />
            <input
              type="search"
              v-model="query"
              placeholder="名称 / 代码 / 行业"
              aria-label="在对照股票中搜索"
            />
          </label>
          <select v-model="sort" aria-label="稳定性排序">
            <option value="place">按原名次</option>
            <option value="times">入围多的在前</option>
            <option value="span">跨度大的在前</option>
          </select>
        </div>
      </div>
      <div class="compare" v-if="detail">
        <div class="matrix" ref="matrix">
          <div class="matrix-head strip">
            <span>股票 · {{ num(filtered.length, 0) }} 只</span>
            <span v-for="(_, i) in period.seeds" :key="i">{{ i ? '复算 ' + i : '原名次' }}</span>
            <span>入围</span>
          </div>
          <button
            v-for="r in part"
            :key="r.symbol"
            class="strip measure"
            :aria-pressed="detail.symbol === r.symbol"
            @click="choose(r.symbol)"
          >
            <span class="issuer">
              <strong class="ellipsis">{{ r.name }}</strong>
              <small>
                {{ r.symbol }}
                <span v-if="plan.has(r.symbol)">计划</span>
              </small>
            </span>
            <span
              v-for="(v, i) in r.values"
              :key="i"
              :class="{ cell: true, within: v <= data.n, original: i === 0 }"
              :title="'种子 ' + period.seeds[i] + ' · 第 ' + v + ' 名'"
            >
              {{ v }}
            </span>
            <b :class="{ brand: r.times === 5 }">
              {{ r.times }}
              <em>/5</em>
            </b>
          </button>
          <div class="pager-row between">
            <small>着色为入围 · 选股票看详情</small>
            <div class="rows" v-if="pages > 1">
              <button aria-label="对照上一页" :disabled="page === 1" @click="page--"><ChevronLeft /></button>
              {{ page }} / {{ pages }}
              <button aria-label="对照下一页" :disabled="page >= pages" @click="page++">
                <ChevronRight />
              </button>
            </div>
          </div>
        </div>
        <aside aria-label="个股复算详情" ref="side" tabindex="-1">
          <button class="stock-link" @click="openStock(market, detail.symbol)">
            <strong class="ellipsis">{{ detail.name }}</strong>
            <ArrowUpRight />
          </button>
          <small>{{ detail.symbol }} · {{ detail.sector }}</small>
          <div class="stat between">
            <div>
              <small>{{ axes[axis] }}范围</small>
              <b>
                {{ num(detail.best, 0) }}{{ detail.best === detail.last ? '' : ' – ' + num(detail.last, 0) }}
              </b>
            </div>
            <div>
              <small>跨度</small>
              <b>{{ num(detail.span, 0) }} 位</b>
            </div>
          </div>
          <table aria-label="五次评分与名次">
            <thead>
              <tr>
                <th>训练</th>
                <th>综合分</th>
                <th>综合名次</th>
                <th>融合名次</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(seed, i) in period.seeds" :key="seed" :title="'随机种子 ' + seed">
                <td>{{ i ? '复算 ' + i : '原训练' }}</td>
                <td>{{ num(detail.scores[i], 1) }}</td>
                <td :class="{ mark: axis === 'overall' }">{{ num(detail.overall[i], 0) }}</td>
                <td :class="{ mark: axis === 'blend' }">{{ num(detail.blend[i], 0) }}</td>
              </tr>
            </tbody>
          </table>
          <div class="pooled between">
            <span>五次平均后融合名次</span>
            <b>第 {{ num(detail.pooled, 0) }} 名</b>
          </div>
          <p>先平均五次树模型的百分位分数，再按原权重与规则融合。结果未用于计划。</p>
          <button class="link return" @click="returnToRow">
            <ChevronLeft />
            返回所选股票
          </button>
        </aside>
      </div>
      <p v-else class="empty">当前范围内没有匹配的股票。可切到「全部评分」查询。</p>
      <p class="foot">
        入围次数只衡量同一批数据下的排名变化，不能当作上涨概率。计划名单另需通过公告、行业和资金限制，含零股观察项。
      </p>
      <details>
        <summary>训练窗口与名次口径</summary>
        <p>
          训练使用 {{ num(period.training.sessions, 0) }} 个信号日的
          {{ num(period.training.rows, 0) }} 条样本。标签最晚在 {{ period.training.lastLabel }} 到期，早于
          {{ period.training.split }}。五次固定随机种子为 {{ period.seeds.join('、') }}，各树可用特征比例为
          85%。
        </p>
        <p>
          原融合用 65% 规则分与 35% 树模型分。先在全部
          {{ num(period.universe, 0) }} 只量价股中逐一核对评分股的原始位置，再在本期
          {{ num(period.rows.length, 0) }}
          只评分股内排名。两处名次可能不同。同分按代码排序。跨度取五次最末名次减最好名次。上方统计覆盖整个评分池。
        </p>
        <small>复算 {{ dt(report?.created, true) }} · 版本 {{ active.id }} · 数据更新后需重新计算</small>
      </details>
    </template>
  </section>
</template>
<style scoped>
.stability {
  padding: 21px 23px;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
.stability :is(header, .controls, .filters) {
  gap: 12px;
}
.stability small,
.stability p {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.65;
}
.stability p {
  margin: 5px 0 0;
}
.return {
  display: none;
}
.controls {
  flex-shrink: 0;
}
.trial-actions {
  gap: 7px;
}
.stability header {
  row-gap: 10px;
}
.measure,
.compare aside {
  scroll-margin-block: 76px 15px;
}
.compare aside:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: 1px;
}
.controls label,
.search label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--sub);
}
.stability select,
.search input {
  border: 1px solid var(--edge);
  border-radius: 7px;
  height: 34px;
  font-size: 12px;
  color: var(--ink);
  background: var(--surface);
  padding: 0 9px;
  max-width: 100%;
  min-width: 0;
}
.search label {
  position: relative;
  min-width: 0;
}
.search label svg {
  position: absolute;
  width: 15px;
  left: 10px;
  pointer-events: none;
}
.search input {
  padding-left: 31px;
  width: 192px;
}
.switch {
  display: flex;
  align-items: center;
  background: var(--soft);
  border-radius: 8px;
  padding: 3px;
  gap: 2px;
}
.switch button {
  border-radius: 6px;
  color: var(--sub);
  font-size: 12px;
  line-height: 29px;
  padding: 0 13px;
  white-space: nowrap;
}
.switch button[aria-pressed='true'] {
  color: var(--brand);
  background: var(--surface);
  font-weight: 630;
  box-shadow: 0 1px 4px #071a3112;
}
.explain {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin: 12px 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--sub);
}
.explain svg {
  width: 15px;
  height: 15px;
  margin-top: 2px;
  flex-shrink: 0;
  color: var(--brand);
}
.figures {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.figures > div {
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 12px 15px;
}
.figures span {
  font-size: 12px;
  color: var(--sub);
}
.figures b {
  display: block;
  font-size: 24px;
  margin-top: 7px;
  line-height: 1.1;
}
.figures em,
.measure em {
  font-size: 12px;
  font-style: normal;
  color: var(--sub);
  font-weight: 450;
}
.figures .primary-stat {
  background: var(--brand-bg);
  border-color: transparent;
  color: var(--brand);
}
.filters {
  margin: 14px 0 10px;
}
.compare {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr) minmax(285px, 30%);
  align-items: start;
}
.matrix,
.compare aside {
  min-width: 0;
  border: 1px solid var(--edge);
  border-radius: 10px;
  overflow: hidden;
}
.strip {
  display: grid;
  grid-template-columns: minmax(106px, 1.7fr) repeat(5, minmax(44px, 1fr)) 52px;
  gap: 6px;
  align-items: center;
  width: 100%;
  text-align: center;
  font-size: 12px;
}
.matrix-head {
  background: var(--soft);
  padding: 10px 12px;
  color: var(--sub);
}
.matrix-head span:first-child {
  text-align: left;
}
.measure {
  position: relative;
  padding: 8px 12px;
  border-top: 1px solid var(--line);
}
.measure:hover {
  background: var(--soft);
}
.measure[aria-pressed='true'] {
  background: var(--brand-bg);
  box-shadow: inset 3px 0 0 var(--brand);
}
.measure:focus-visible {
  outline: 2px solid var(--brand);
  outline-offset: -2px;
}
.issuer {
  text-align: left;
  min-width: 0;
}
.issuer strong {
  display: block;
  font-size: 13px;
  font-weight: 610;
}
.issuer small {
  display: block;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
  overflow: hidden;
}
.issuer small span {
  color: var(--brand);
}
.cell {
  display: block;
  padding: 7px 2px;
  border-radius: 5px;
  color: var(--sub);
}
.cell.original {
  font-weight: 680;
  color: var(--ink);
}
.cell.within {
  color: var(--brand);
  background: color-mix(in srgb, var(--brand) 12%, transparent);
  font-weight: 640;
}
.cell.within.original {
  background: var(--brand);
  color: var(--surface);
}
.measure b {
  font-size: 14px;
}
.pager-row {
  border-top: 1px solid var(--line);
  padding: 8px 12px;
  font-size: 12px;
}
.pager-row button {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  background: var(--soft);
}
.pager-row svg {
  width: 15px;
  height: 15px;
}
.compare aside {
  padding: 16px;
}
.stock-link {
  display: flex;
  gap: 6px;
  align-items: center;
  max-width: 100%;
  text-align: left;
}
.stock-link:hover {
  color: var(--brand);
}
.stock-link strong {
  font-size: 16px;
}
.stock-link svg {
  height: 15px;
  width: 15px;
  color: var(--brand);
  flex-shrink: 0;
}
.stat {
  margin: 13px 0;
  padding: 12px;
  border-radius: 7px;
  background: var(--soft);
  gap: 10px;
}
.stat b {
  display: block;
  margin-top: 3px;
  font-size: 16px;
}
.stat > div:nth-child(2) {
  text-align: right;
}
.compare table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.compare :is(th, td) {
  text-align: right;
  height: 35px;
  padding: 0 2px;
  white-space: nowrap;
  border-bottom: 1px solid var(--line);
}
.compare :is(th, td):first-child {
  text-align: left;
}
.compare th {
  font-size: 12px;
  color: var(--sub);
  font-weight: 500;
}
.compare .mark {
  color: var(--brand);
  font-weight: 630;
}
.pooled {
  font-size: 12px;
  margin-top: 15px;
}
.stability .foot {
  margin: 14px 0 8px;
}
.stability summary {
  font-size: 12px;
  color: var(--brand);
  cursor: pointer;
}
.stability .intro {
  margin: 18px 0 0;
  background: var(--soft);
  border-radius: 8px;
  padding: 24px;
}
.intro p {
  max-width: 600px;
  margin: 8px 0;
}
@media (max-height: 840px) and (min-width: 1000px) {
  .stability {
    padding: 13px 16px;
  }
  .explain {
    margin: 7px 0;
  }
  .figures > div {
    padding: 8px 12px;
  }
  .figures b {
    font-size: 20px;
    margin-top: 4px;
  }
  .filters {
    margin: 9px 0;
  }
  .measure {
    padding-block: 5px;
  }
  .matrix-head {
    padding-block: 7px;
  }
}
@media (max-width: 1230px) {
  .compare {
    grid-template-columns: minmax(0, 1fr) 268px;
    gap: 10px;
  }
  .compare aside {
    padding: 12px;
  }
  .strip {
    grid-template-columns: minmax(100px, 1.5fr) repeat(5, minmax(38px, 1fr)) 38px;
    gap: 3px;
    padding-inline: 8px;
  }
}
@media (max-width: 1060px) {
  .return {
    display: flex;
    margin-top: 10px;
    align-items: center;
    font-size: 12px;
  }
  .return svg {
    width: 15px;
    height: 15px;
  }
  .compare {
    grid-template-columns: minmax(0, 1fr);
  }
  .compare aside {
    padding: 16px;
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(270px, 1.3fr);
    column-gap: 24px;
  }
  .compare aside table {
    grid-area: 1/2/7/3;
  }
  .figures > div {
    padding: 11px;
  }
  .figures b {
    font-size: 21px;
  }
}
@media (max-width: 960px) {
  .stability .controls {
    order: 3;
    width: 100%;
  }
}
@media (max-width: 690px) {
  .stability {
    padding: 15px;
  }
  .compare aside {
    display: block;
  }
  .figures {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 7px;
  }
  .strip {
    grid-template-columns: minmax(76px, 1.6fr) repeat(5, minmax(29px, 1fr)) 34px;
    gap: 2px;
    padding-inline: 7px;
    font-size: 11px;
  }
  .filters .search {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    width: 100%;
    gap: 6px;
  }
  .filters .switch {
    width: 100%;
  }
  .switch button {
    padding-inline: 7px;
    flex: 1;
  }
  .search input {
    width: 100%;
  }
  .issuer strong {
    font-size: 12px;
  }
  .measure b,
  .measure em {
    font-size: 11px;
  }
  .stability .intro {
    padding: 14px;
  }
}
@media (max-width: 500px) {
  .rated-size {
    display: none;
  }
  .trial-actions button:not(.primary) span {
    display: none;
  }
  .trial-actions button:not(.primary) {
    width: 33px;
    height: 33px;
    padding: 0;
    justify-content: center;
  }
  .stability header > div:first-child {
    flex: 1;
    min-width: 140px;
  }
  .stability :is(.controls, header) {
    gap: 8px;
  }
  .explain {
    margin: 8px 0;
  }
  .stability .figures > div {
    padding-block: 8px;
  }
  .stability .figures b {
    margin-top: 4px;
  }
}
@media (max-width: 450px) {
  .stability {
    padding: 12px 10px;
  }
  .strip {
    grid-template-columns: repeat(5, minmax(0, 1fr)) 37px;
    column-gap: 4px;
    padding: 8px 10px;
  }
  .matrix-head span:first-child {
    display: none;
  }
  .issuer {
    grid-column: 1/-1;
    display: flex;
    gap: 6px;
    align-items: baseline;
  }
  .issuer small {
    flex-shrink: 0;
  }
  .cell {
    padding: 6px 0;
  }
  .figures > div {
    padding: 10px 8px;
  }
  .figures span {
    font-size: 11px;
  }
  .figures b {
    font-size: 19px;
  }
  .compare aside {
    padding: 12px;
  }
  .stability .filters {
    gap: 8px;
  }
  .pager-row {
    flex-wrap: wrap;
    gap: 6px;
  }
}
</style>
