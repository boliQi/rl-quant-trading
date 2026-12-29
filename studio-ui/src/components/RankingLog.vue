<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ArrowDownToLine, ArrowUpRight, CalendarCheck, Clock3, ShieldCheck } from '@lucide/vue'
import { api } from '../api'
import { csv } from '../data'
import { active, horizon, market, message, openStock, version } from '../state'
import { dt, num, pct, price, tone } from '../format'
import { titles, descriptions, type Log } from '../sorting'
import RankGroups from './RankGroups.vue'

const day = ref(''),
  method = ref('blend'),
  error = ref(''),
  pending = ref(false)
const log = shallowRef<Log | null>()
const props = defineProps<{ initialDays?: string; initialGroupDay?: string }>()
const poolDay = ref(props.initialGroupDay)
const inPool = computed(() => poolDay.value !== undefined)
const stages = ref(props.initialDays !== undefined)
const interval = ref(props.initialDays ?? '')
const options = computed(() => (horizon.value === '5' ? ['10', '20'] : ['126']))
const record = computed(() => log.value?.selected)
const slots = computed(() => record.value?.slots ?? 10)
const reference = computed(() => (stages.value ? 'primary' : 'blend'))
const group = computed(() => record.value?.top[method.value] ?? [])
const previous: Record<string, string> = { filtered: 'primary', composite: 'filtered', planned: 'composite' }
const prior = computed(() => (stages.value ? record.value?.top[previous[method.value]] : undefined))
const gone = computed(() => prior.value?.filter((s) => !group.value.includes(s)) ?? [])
const others = computed(() =>
  Object.entries(record.value?.top ?? {}).map(([key, rows]) => ({
    key,
    overlap: rows.filter((s) => record.value!.top[reference.value]?.includes(s)).length,
    retained: previous[key] ? rows.filter((s) => record.value!.top[previous[key]]?.includes(s)).length : null,
    result: log.value?.detail?.methods[key],
    overall: log.value?.summary?.methods[key],
  })),
)
const period = computed(() => log.value?.periods.find((p) => p.day === record.value?.day))
const phases = {
  waiting: '等待首日收盘',
  active: '观察中',
  complete: '已到期',
  missing: '报价待复核',
  overlap: '区间重叠',
}
watch([market, horizon], () => {
  if (inPool.value) poolDay.value = ''
})
function switchView(next: 'price' | 'steps' | 'groups') {
  if (next === 'groups') {
    if (!inPool.value) poolDay.value = ''
    return
  }
  poolDay.value = undefined
  stages.value = next === 'steps'
}
watch([market, horizon, stages], () => {
  day.value = ''
  interval.value = ''
  method.value = stages.value ? 'planned' : 'blend'
})
if (stages.value) method.value = 'planned'
watch(
  [market, horizon, day, version, stages, interval, inPool],
  async ([m, h, d, id, paired, days, pool], _prev, cleanup) => {
    if (pool) return
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    log.value = undefined
    error.value = ''
    pending.value = !!id
    if (!id) return
    try {
      const value = await api.sortingLog(m, h, d, ctrl.signal, paired, days)
      if (!ctrl.signal.aborted) log.value = value
    } catch (e) {
      if (!ctrl.signal.aborted) error.value = message(e)
    } finally {
      if (!ctrl.signal.aborted) pending.value = false
    }
  },
  { immediate: true },
)

function download() {
  if (!record.value || !log.value) return
  const r = record.value
  csv(
    (stages.value ? '计划分步-' : '发布后跟踪-') +
      market.value +
      '-' +
      horizon.value +
      '日-' +
      (interval.value ? '观察' + interval.value + '日-' : '') +
      r.day,
    [
      '市场',
      '周期',
      '信号日',
      '记录时间',
      '首次开盘',
      '原到期日',
      '观察交易日数',
      '观察截止日',
      '版本',
      '独立窗口',
      '方法',
      '名次',
      '证券代码',
      '当时名称',
      '当时收盘价',
      stages.value ? '在量价前五' : '在融合前十',
      ...(stages.value ? ['在上一步名单'] : []),
      '该组常规收益率',
      '该组加压收益率',
      '同期指数收益率',
    ],
    Object.entries(r.top).flatMap(([k, syms]) =>
      Array.from({ length: slots.value }, (_, i) => syms[i]).map((s, i) => [
        active.value.name,
        horizon.value,
        r.day,
        r.created,
        r.entry,
        r.originalExpiry ?? r.expires,
        r.holdingDays ?? horizon.value,
        r.expires,
        r.revision,
        r.independent ? '是' : '否',
        titles[k],
        i + 1,
        s ?? '',
        s ? r.pool[s].name : '保留现金',
        s ? r.pool[s].price : undefined,
        s ? (r.top[reference.value].includes(s) ? '是' : '否') : '',
        ...(stages.value ? [s && previous[k] ? (r.top[previous[k]]?.includes(s) ? '是' : '否') : ''] : []),
        log.value!.detail?.methods[k].net,
        log.value!.detail?.methods[k].stress,
        log.value!.detail?.index,
      ]),
    ),
  )
}
</script>
<template>
  <div class="log-picker between wrap">
    <div class="rows wrap" role="group" aria-label="发布后对照范围">
      <button class="btn sm" :aria-pressed="!inPool && !stages" @click="switchView('price')">量价前十</button>
      <button class="btn sm" :aria-pressed="!inPool && stages" @click="switchView('steps')">计划分步</button>
      <button class="btn sm" :aria-pressed="inPool" @click="switchView('groups')">全池分组</button>
    </div>
    <label class="rows" v-if="stages && !inPool">
      <small>固定名单</small>
      <select aria-label="固定名单观察长度" v-model="interval">
        <option value="">原计划 · {{ horizon }} 日</option>
        <option v-for="days in options" :value="days" :key="days">延长观察 · {{ days }} 日</option>
      </select>
    </label>
    <small v-else>用锁定时的名单检验排序，后续更新不改写</small>
  </div>
  <RankGroups v-if="inPool" :initial-day="poolDay" />
  <article v-else-if="pending" class="card empty">正在核对开盘前保存的记录</article>
  <article v-else-if="error" class="hint caution">{{ error }}</article>
  <article class="card empty" v-else-if="!record || !log || !period">
    <CalendarCheck />
    <h3>
      {{
        interval
          ? '没有覆盖这段日期的可用名单'
          : stages
            ? '还没有开盘前锁定的计划对照'
            : '还没有开盘前锁定的排名'
      }}
    </h3>
    <p v-if="interval">延长观察需要原始名单及可核实的交易日历，请切回原周期核对。</p>
    <p v-else>行情核定且模型完整后，在下次开盘前更新研究即可保存首份名单。不会根据已经走完的行情补记名单。</p>
  </article>
  <template v-else>
    <article class="card log-header">
      <header class="between wrap">
        <h2 class="title-icon">
          <CalendarCheck />
          发布后跟踪
        </h2>
        <div class="rows wrap">
          <select
            :value="record.day"
            aria-label="选择排名记录日"
            @change="day = ($event.target as HTMLSelectElement).value"
          >
            <option v-for="p in log.periods.slice().reverse()" :key="p.day" :value="p.day">
              {{ p.day }} · {{ phases[p.status] }}
            </option>
          </select>
          <button class="btn" @click="download">
            <ArrowDownToLine />
            导出首份名单
          </button>
        </div>
      </header>
      <div class="timeline-metrics">
        <div>
          <small>信号收盘 · 当地日期</small>
          <strong>{{ record.day }}</strong>
        </div>
        <div>
          <small>首次开盘</small>
          <strong>{{ record.entry }}</strong>
        </div>
        <div>
          <small>{{ interval ? interval + ' 日观察截止' : horizon + ' 日到期' }}</small>
          <strong>{{ record.expires }}</strong>
        </div>
        <div>
          <small>已完成不重叠窗口</small>
          <strong>{{ log.count }} 期</strong>
        </div>
      </div>
      <p class="annotation rows">
        <ShieldCheck />
        <span>
          {{ dt(record.created, true) }} 北京时间锁定 {{ others.length }}
          {{ stages ? '组名单' : '种方法' }}。记录后不随重算改写。行情核对至 {{ log.through }}，共记录
          {{ log.periods.length }} 期。
        </span>
      </p>
      <p v-if="record.originalExpiry" class="trace-note">
        原 {{ horizon }} 日计划于 {{ record.originalExpiry }} 到期。这里只观察同一名单至第
        {{ record.holdingDays }} 日，不改变原计划或股数。各观察长度单独选择不重叠窗口，样本数可能不同。
      </p>
      <p class="hint caution" v-if="log.missing">
        {{ log.missing }} 个到期窗口缺少完整报价或无法确认退出，已暂停展示跨期平均。
      </p>
    </article>
    <section class="traces">
      <article class="card">
        <header class="between wrap">
          <h2>{{ stages ? '从量价前五到工作台名单' : '每种方法的前 10 名' }}</h2>
          <span class="pill">{{ phases[period.status] }}</span>
        </header>
        <p v-if="stages">
          以当时选用的{{ titles[record.method] }}前五为参照。中间两组在同一批
          {{ num(record.reviewed, 0) }} 只候选中选股，行业和发行人均不重复。点选各行查看名单。
        </p>
        <p v-else>共同入选的数量以模型融合为参照。点选一行可查看该期锁定的股票。</p>
        <div class="log-table">
          <table>
            <thead>
              <tr>
                <th>方法</th>
                <th v-if="stages">沿用上一步</th>
                <th>{{ stages ? '同量价前五' : '共同入选' }}</th>
                <th>该期常规</th>
                <th>该期加压</th>
                <th>跨期加压均值</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in others"
                :key="item.key"
                @click="method = item.key"
                :class="{ picked: item.key === method }"
              >
                <th>
                  <button
                    :aria-pressed="item.key === method"
                    :title="descriptions[item.key]"
                    @click.stop="method = item.key"
                  >
                    {{ titles[item.key] }}
                  </button>
                </th>
                <td v-if="stages">{{ item.retained === null ? '—' : item.retained + ' / ' + slots }}</td>
                <td>
                  <i v-if="!stages" class="gauge">
                    <i :style="{ width: (100 * item.overlap) / slots + '%' }"></i>
                  </i>
                  {{ item.overlap }} / {{ slots }}
                </td>
                <td :class="tone(item.result?.net)">{{ pct(item.result?.net) }}</td>
                <td :class="tone(item.result?.stress)">{{ pct(item.result?.stress) }}</td>
                <td :class="tone(item.overall?.stress)">{{ pct(item.overall?.stress) }}</td>
              </tr>
              <tr>
                <th>持有价格指数</th>
                <td v-if="stages">—</td>
                <td>—</td>
                <td>{{ pct(log.detail?.index) }}</td>
                <td>—</td>
                <td>{{ pct(log.summary?.index) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!log.detail" class="rows trace-note">
          <Clock3 />
          {{
            period.status === 'missing'
              ? '该期报价或退出待核对，保留全组名额。'
              : '未到期结果留空，避免把中间涨跌当成完整周期收益。'
          }}
        </p>
        <p v-if="stages" class="annotation">
          本项单独保存首次可用的同版对照，时间可能与个人首版或量价前十不同。未选满的名额留现金。工作台名单含零股观察，统一按开盘价核对，不套用计划区间或模拟资金。
        </p>
        <p v-if="!record.independent" class="warn">与前一期窗口重叠，本期不参与跨期均值。</p>
        <p class="annotation">
          从最早记录开始选择不重叠窗口，每期各股等额。按次日开盘至到期收盘估算，往返成本
          {{ record.cost }} 个基点，加压额外 {{ record.extra }} 个基点。A
          股近似涨停买不到时保留现金，近似跌停卖不出时暂停结算。指数不计费。均值按期计算，未年化。
        </p>
      </article>
      <article class="card frozen-list">
        <header class="between wrap">
          <h2>{{ titles[method] }}</h2>
          <small>当时量价池 {{ num(record.universe, 0) }} 只</small>
        </header>
        <p v-if="stages">{{ descriptions[method] }} 价格为信号日收盘。</p>
        <p v-else>仅用于量价检验，未做计划中的财务、公告与仓位检查。价格为信号日收盘。</p>
        <button
          v-for="(code, i) in group"
          :key="code"
          class="frozen-item"
          :disabled="!record.pool[code].available"
          @click="openStock(market, code)"
          :title="
            record.pool[code].name +
            (record.pool[code].available ? ' · 查看当前资料' : ' · 当前没有对应证券资料')
          "
        >
          <small class="new-label" title="相对上一步新增" v-if="prior && !prior.includes(code)">新</small>
          <small v-else>{{ String(i + 1).padStart(2, '0') }}</small>
          <span class="ellipsis">{{ record.pool[code].name }}</span>
          <small>{{ code }}</small>
          <b>{{ price(record.pool[code].price, market) }}</b>
          <ArrowUpRight />
        </button>
        <p v-if="group.length < slots" class="trace-note">另外 {{ slots - group.length }} 个名额保留现金。</p>
        <div v-if="prior" class="stage-change">
          <strong>相对{{ titles[previous[method]] }}</strong>
          <p v-if="gone.length">未再入选的 {{ gone.length }} 只</p>
          <p v-else-if="group.length === prior.length">这一组名单没有换股。</p>
          <p v-else>上一步的股票全部保留。</p>
          <div v-if="gone.length">
            <button
              v-for="s in gone"
              :key="s"
              :disabled="!record.pool[s].available"
              @click="openStock(market, s)"
              :title="record.pool[s].name + ' · ' + s"
            >
              {{ record.pool[s].name }}
              <small>{{ s }}</small>
            </button>
          </div>
        </div>
      </article>
    </section>
  </template>
</template>
<style scoped>
.log-picker {
  gap: 10px;
}
.log-picker button[aria-pressed='true'] {
  color: var(--brand);
  border-color: var(--brand);
  background: var(--brand-faint);
}
article.card {
  padding: 21px 24px;
  min-width: 0;
}
article p {
  font-size: 13px;
  color: var(--sub);
  line-height: 1.7;
  margin: 10px 0;
}
article p:last-child {
  margin-bottom: 0;
}
article p.warn {
  color: var(--gold);
}
article p.annotation {
  font-size: 12px;
}
.annotation svg {
  color: var(--brand);
  width: 16px;
}
.timeline-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px;
  border-block: 1px solid var(--line);
  padding: 14px 0;
  margin-top: 15px;
}
.timeline-metrics > div + div {
  border-left: 1px solid var(--line);
  padding-left: 18px;
}
.timeline-metrics strong {
  font-size: 18px;
  display: block;
}
.traces {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(333px, 1fr);
  gap: var(--space);
}
select {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--edge);
  background: var(--surface);
  font-size: 13px;
  color: var(--text);
}
.log-table {
  overflow: auto;
  margin-block: 16px;
}
table {
  width: 100%;
  font-size: 13px;
  white-space: nowrap;
  border-collapse: collapse;
}
td,
th {
  padding: 12px 8px;
  border-bottom: 1px solid var(--line);
  text-align: right;
}
th {
  text-align: left;
  font-weight: 550;
}
th:not(:first-child) {
  text-align: right;
}
thead th {
  font-size: 12px;
  color: var(--sub);
  background: var(--flat);
}
tbody tr:not(:last-child) {
  cursor: pointer;
}
tbody tr:not(:last-child):hover > * {
  background: var(--hover);
}
.picked > * {
  background: var(--brand-faint) !important;
}
.picked th {
  color: var(--brand);
  box-shadow: inset 3px 0 var(--brand);
}
.gauge {
  display: inline-block;
  width: 50px;
  height: 5px;
  background: var(--line);
  margin-right: 10px;
  vertical-align: middle;
  border-radius: 4px;
  overflow: hidden;
}
.gauge i {
  display: block;
  height: 100%;
  background: var(--blue);
}
.trace-note {
  background: var(--blue-bg);
  color: var(--blue);
  padding: 10px;
  border-radius: 8px;
}
.trace-note svg {
  width: 16px;
}
.frozen-item {
  display: grid;
  align-items: center;
  grid-template-columns: 20px 1fr minmax(66px, auto) minmax(62px, auto) 15px;
  gap: 7px;
  width: 100%;
  padding: 9px 2px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  text-align: left;
}
.frozen-item b {
  text-align: right;
}
.stage-change {
  margin-top: 15px;
  font-size: 13px;
}
.stage-change p {
  font-size: 12px;
  margin: 3px 0 7px;
}
.stage-change div {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.stage-change button {
  max-width: 100%;
  font-size: 12px;
  background: var(--flat);
  color: var(--sub);
  padding: 6px 9px;
  border-radius: 6px;
  overflow-wrap: anywhere;
}
.stage-change button:enabled:hover {
  background: var(--brand-faint);
  color: var(--brand);
}
.new-label {
  font-size: 11px;
  color: var(--brand);
  background: var(--brand-bg);
  text-align: center;
  border-radius: 4px;
  font-weight: 600;
}
.frozen-item svg {
  color: var(--muted);
  width: 14px;
  height: 14px;
}
.frozen-item:hover {
  color: var(--brand);
  background: var(--brand-faint);
}
@media (max-width: 1290px) {
  .gauge {
    display: none;
  }
  .traces article.card {
    padding: 16px;
  }
}
@media (max-width: 1130px) {
  .traces {
    grid-template-columns: minmax(0, 1fr);
  }
  .gauge {
    display: inline-block;
  }
}
@media (max-width: 680px) {
  .timeline-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .timeline-metrics > div:nth-child(3) {
    border: none;
    padding: 0;
  }
  .timeline-metrics strong {
    font-size: 16px;
  }
  article.card {
    padding: 14px;
  }
  .gauge {
    display: none;
  }
  .frozen-item {
    gap: 4px;
  }
  .log-header .btn,
  select {
    padding-inline: 8px;
    font-size: 12px;
  }
}
</style>
