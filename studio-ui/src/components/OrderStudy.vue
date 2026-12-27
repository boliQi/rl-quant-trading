<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, ArrowLeftRight, LoaderCircle, Info } from '@lucide/vue'
import { api } from '../api'
import { resource, csv } from '../data'
import { active } from '../state'
import { methods, type ExecutionCheck } from '../joint'
import { tone, pct, num } from '../format'
import ExitDiagnostics from './ExitDiagnostics.vue'
const { value, loading, error, retry } = resource(api.jointStudy)
const source = computed(() => value.value?.report)
const expanded = ref(false)
const report = computed(() =>
  source.value?.expanded && expanded.value ? source.value.expanded : source.value,
)
const dataset = computed(() => (source.value?.expanded && expanded.value ? '增强档案' : '历史成分'))
const mode = ref<'budget' | 'blend'>('budget')
const groups = computed(() => report.value?.orders?.[mode.value])
const horizon = ref('5')
const rows = computed(() => Object.entries(groups.value || {}))
const focus = computed(() => groups.value?.[horizon.value] || rows.value[0]?.[1])
const arms = ['full', 'net'] as const
const label = { full: '全部重建', net: '差额调整' }
const points = (x: number) => num(x * 100, 2, true) + ' 个百分点'
const percent = (x: number | null) => pct(x, 1, false, false)
const reduction = (q: ExecutionCheck) => (q.full.traded > 0 ? 1 - q.net.traded / q.full.traded : null)
function download() {
  const r = report.value
  if (!r) return
  csv(
    '知衡-' + r.market + '-换手检验-' + dataset.value + '-' + mode.value + '-' + r.asOf,
    [
      '市场',
      '口径',
      '周期',
      '起日',
      '止日',
      '起始偏移',
      '重建年化',
      '差额年化',
      '重建压力年化',
      '差额压力年化',
      '重建成交倍数',
      '差额成交倍数',
      '重建最大回撤',
      '差额最大回撤',
      '持有指数年化',
      '往返基点',
      '附加压力基点',
    ],
    rows.value.flatMap(([h, q]) =>
      q.phases.map((p, i) => [
        r.name + ' · ' + dataset.value,
        methods[mode.value],
        h,
        q.start,
        q.end,
        i,
        ...p,
        q.baseline,
        r.cost,
        r.stress,
      ]),
    ),
  )
}
</script>
<template>
  <section v-if="error || loading" class="card empty">
    <LoaderCircle class="spin" v-if="loading" />
    {{ error || '正在读取换手检验…' }}
    <button class="link" @click="retry" v-if="error">重试</button>
  </section>
  <section v-else-if="!report || !focus" class="card empty">
    <ArrowLeftRight />
    <h3>这个市场还没有换手报告</h3>
    <p>需准备历史成分和日线，再运行双周期组合检验。</p>
    <button class="btn" @click="retry">重新读取</button>
  </section>
  <template v-else>
    <section class="card card-pad turnover">
      <header class="between wrap">
        <div>
          <h2 class="title-icon">
            <ArrowLeftRight />
            {{ report.name }} · 连续入选时如何调仓
          </h2>
          <p>
            两种执行方式使用相同的历史排名和开盘时点，分别测算两个周期。
            <span class="warn" v-if="active.asOf !== report.asOf">
              研究截至 {{ report.asOf }}，与当前行情不同。
            </span>
          </p>
        </div>
        <div class="rows wrap">
          <select v-if="source?.expanded" v-model="expanded" aria-label="换手样本档案">
            <option :value="false">历史成分</option>
            <option :value="true">标普增强档案</option>
          </select>
          <select aria-label="换手检验方法" v-model="mode">
            <option value="budget">{{ methods.budget }}</option>
            <option value="blend">{{ methods.blend }}</option>
          </select>
          <button class="btn" @click="download">
            <Download />
            导出起点明细
          </button>
        </div>
      </header>
      <div class="boards">
        <button v-for="[h, q] in rows" :key="h" :aria-pressed="focus === q" @click="horizon = h">
          <div class="between wrap">
            <b>{{ h === '5' ? '短期' : '长期' }} · {{ h }} 日</b>
            <small>{{ q.start }} 至 {{ q.end }}</small>
          </div>
          <div class="impact">
            <div>
              年化变化中位
              <strong :class="tone(q.delta)">{{ points(q.delta) }}</strong>
            </div>
            <div>
              年成交额降幅
              <strong>{{ pct(reduction(q), 1, false, false) }}</strong>
            </div>
          </div>
          <div v-for="k of arms" :key="k" class="scale">
            <span>{{ label[k] }}</span>
            <div>
              <i
                :class="k"
                :style="{ width: (100 * q[k].traded) / Math.max(q.full.traded, q.net.traded, 0.001) + '%' }"
              ></i>
            </div>
            <b>{{ num(q[k].traded) }} 倍</b>
          </div>
          <p>
            差额调整年化更高的起点 {{ q.better }} / {{ q.phases.length }} · 相邻两期重复入选
            {{ percent(q.shared) }}
          </p>
        </button>
      </div>
      <p>
        选择周期查看明细。年成交额按买卖合计相对上日净值逐日累加，再折算为每年倍数。降幅用两组中位数计算，年化变化取各起点配对差的中位数。
      </p>
    </section>
    <section class="card card-pad turnover">
      <div class="between wrap">
        <h3>{{ focus.phases.length }} 日调仓 · 起点中位数</h3>
        <span>
          同期持有指数年化
          <b :class="tone(focus.baseline)">{{ pct(focus.baseline) }}</b>
        </span>
      </div>
      <div class="table-scroll">
        <table aria-label="调仓方式对照">
          <thead>
            <tr>
              <th>执行方式</th>
              <th>年化收益</th>
              <th>压力年化</th>
              <th>最大回撤</th>
              <th>估计年成本</th>
              <th>期末未售占比</th>
              <th>跑赢指数</th>
              <th>压力下跑赢</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="k of arms" :key="k">
              <th>{{ label[k] }}</th>
              <td :class="tone(focus[k].annual)">{{ pct(focus[k].annual) }}</td>
              <td :class="tone(focus[k].pressure)">{{ pct(focus[k].pressure) }}</td>
              <td class="down">{{ pct(focus[k].draw) }}</td>
              <td>{{ pct(focus[k].fees, 2, false, false) }}</td>
              <td :class="{ warn: focus[k].unreleased > 0 }">{{ percent(focus[k].unreleased) }}</td>
              <td>{{ focus[k].beat }} / {{ focus.phases.length }}</td>
              <td>{{ focus[k].stressBeat }} / {{ focus.phases.length }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="Math.max(focus.full.unreleased, focus.net.unreleased) > 0.001" class="caution">
        <Info />
        部分持仓的报价在期末前中断。常规年化保留最后估值，这部分资金无法用于再投资。压力情景将未售部分按零回收处理。实际退市、换股或收购结算可能差异很大。
      </p>
      <p>
        在每次往返另加 {{ report.stress }} 个基点并计入未售损失后，差额调整相对重建的年化变化为
        <b :class="tone(focus.stressDelta)">{{ points(focus.stressDelta) }}</b>
        。
      </p>
      <details>
        <summary>交易假设与逐起点结果</summary>
        <p>
          信号日收盘确定前 {{ report.slots }} 名和目标股数，次日开盘调仓，持有至第
          {{ focus.phases.length + 1 }}
          个交易日开盘。全部重建尝试卖掉旧股后等权重买，差额调整保留可续持的部分。{{
            mode === 'budget' ? '按过去 60 日波动调整总仓位。' : ''
          }}目标用前收估算，分数股成交，开盘资金不足时同比例缩减买入。
        </p>
        <p>
          模型假设同一开盘可先卖后买，未计集合竞价容量和整手限制。A
          股优先使用档案的开盘涨跌停记录，缺失期按板块估算。卖出受阻时在随后可成交的开盘重试，到下次调仓重新判断。实际成交按往返
          {{ report.cost }} 个基点、两边各半收费。
        </p>
        <p>
          未出现完整持有窗口时不再建仓。估计年成本为年成交额倍数乘单边费率。全部起点使用同一日历，初始和尾部可能留有现金。不同起点互相重叠，不能作为独立试验。与持有期末收盘卖出的跨年代检验存在隔夜收益差别。
        </p>
        <div class="table-scroll offsets">
          <table aria-label="调仓起点明细">
            <thead>
              <tr>
                <th>起始偏移</th>
                <th>重建年化</th>
                <th>差额年化</th>
                <th>重建压力年化</th>
                <th>差额压力年化</th>
                <th>重建年成交额</th>
                <th>差额年成交额</th>
                <th>重建回撤</th>
                <th>差额回撤</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(phase, i) in focus.phases" :key="i">
                <th>{{ i }} 日</th>
                <td v-for="(n, j) in phase" :key="j">{{ j === 4 || j === 5 ? num(n) + ' 倍' : pct(n) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </section>
    <ExitDiagnostics
      v-if="focus.residual && (focus.residual.length || focus.settlements)"
      :key="dataset + mode + horizon"
      :sample="focus"
      :name="report.name + ' · ' + dataset + ' · ' + methods[mode]"
    />
  </template>
  <style scoped>
    .turnover {
      color: var(--text);
      font-size: 13px;
    }
    header,
    .impact {
      gap: 12px;
    }
    p,
    small {
      font-size: 12px;
      color: var(--sub);
      line-height: 1.65;
    }
    p {
      margin-top: 9px;
    }
    .boards {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
      margin-block: 18px 12px;
    }
    .boards > button {
      border: 1px solid var(--edge);
      border-radius: 10px;
      padding: 18px;
      text-align: left;
      color: var(--text);
      background: var(--flat);
    }
    .boards > button:hover,
    .boards > button[aria-pressed='true'] {
      border-color: var(--brand);
      background: var(--brand-faint);
    }
    .between b {
      color: var(--brand);
      font-size: 15px;
    }
    .impact {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      color: var(--sub);
      font-size: 12px;
      margin: 15px 0;
    }
    strong {
      font-size: 19px;
      color: var(--ink);
      display: block;
      line-height: 1.7;
    }
    .scale {
      display: grid;
      grid-template-columns: 56px 1fr 74px;
      gap: 10px;
      align-items: center;
      font-size: 12px;
      margin: 8px 0;
    }
    .scale b {
      text-align: right;
    }
    .scale div,
    .scale i {
      height: 9px;
      border-radius: 2px;
    }
    .scale div {
      background: var(--line);
    }
    .scale i {
      display: block;
      background: var(--blue);
    }
    .scale .net {
      background: var(--brand);
    }
    .table-scroll {
      margin-top: 15px;
    }
    th,
    td {
      white-space: nowrap;
      padding: 10px;
      text-align: right;
    }
    th:first-child {
      text-align: left;
    }
    .caution {
      display: flex;
      gap: 8px;
      padding: 10px 13px;
      border-radius: 6px;
      color: var(--gold);
      background: var(--gold-bg);
    }
    .caution svg {
      flex-shrink: 0;
      width: 16px;
    }
    summary {
      color: var(--brand);
      cursor: pointer;
      margin-top: 12px;
    }
    .offsets {
      max-height: 360px;
    }
    @media (max-width: 980px) {
      .boards {
        grid-template-columns: 1fr;
      }
    }
    @media (max-width: 510px) {
      .boards > button {
        padding: 12px;
      }
      strong {
        font-size: 16px;
      }
      .scale {
        gap: 4px;
      }
    }
  </style>
</template>
