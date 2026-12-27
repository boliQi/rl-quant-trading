<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, ChevronDown, CircleHelp, Download, RefreshCw } from '@lucide/vue'
import { active, job, market, refresh } from '../state'
import { csv } from '../data'
import { names, num, pct } from '../format'
import type { Study, Method } from '../types'
const props = defineProps<{ study: Study }>()
const data = computed(() => props.study.monthly)
const useAlternative = ref(false)
const reports = computed(() =>
  useAlternative.value && data.value?.alternative ? data.value.alternative : data.value?.finance,
)
const keys: Method[] = ['rule', 'momentum', 'rolling', 'blend']
const visible = ref(false),
  confirm = ref(false)
const combos = computed(() =>
  keys
    .filter((key) => data.value?.lagged.metrics[key] && data.value.fixed.metrics[key])
    .map((key) => {
      const d = data.value!
      const first = d.lagged.metrics[key]!,
        last = d.fixed.metrics[key]!
      return { key, first, last, historical: d.lagged.timing[key]?.open, fixed: d.fixed.timing[key]?.open }
    }),
)
function exportReport() {
  if (!reports.value) return
  csv(
    '历史财报覆盖-' + market.value + '-' + props.study.horizon + '日',
    ['信号日', '当期有效财报覆盖率', '是否纳入对照', '来源'],
    reports.value.dates.map((r) => [r.day, r.coverage, r.included ? '是' : '否', reports.value?.source]),
  )
}
function run() {
  confirm.value = false
  refresh(market.value, 'replicate')
}
</script>
<template>
  <section class="card archive">
    <header class="card-heading wrap">
      <h2>换一份名单，结果还成立吗</h2>
      <div class="rows wrap">
        <small v-if="data" :class="{ warn: data.through < active.asOf }">复核至 {{ data.through }}</small>
        <button class="btn sm" :disabled="job?.running" @click="confirm = !confirm">
          <RefreshCw />
          {{ data ? '更新历史复核' : '补充历史复核' }}
        </button>
      </div>
    </header>
    <div class="hint caution" v-if="confirm">
      <CircleHelp />
      <div class="grow">
        将读取
        {{ study.benchmark }}
        的逐月成分档案和可用的历史财报，首次下载可能需要数分钟。请先在数据中心扩充日线，以免历史报价覆盖不足。本次复核不会改动当前计划。
      </div>
      <button class="btn sm" @click="confirm = false">取消</button>
      <button class="btn sm primary" @click="run">开始复核</button>
    </div>
    <template v-if="data">
      <div class="intro">
        <b>{{ study.benchmark }} · {{ data.start }} 至 {{ data.end }} · 首组 {{ data.periods }} 期</b>
        <span class="muted">
          平均报价覆盖 {{ pct(data.coverage, 1, false, false) }} · 单日最低
          {{ pct(data.coverageMin, 1, false, false) }}
        </span>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>方法</th>
              <th>逐月名单</th>
              <th>固定期末名单</th>
              <th>逐月减固定</th>
              <th>逐月最大回撤</th>
              <th>逐月加压中位数</th>
              <th>固定加压中位数</th>
              <th>同期基准</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="v in combos" :key="v.key" :class="{ chosen: v.key === study.selected }">
              <td>{{ names[v.key] }}</td>
              <td>{{ pct(v.first.return) }}</td>
              <td>{{ pct(v.last.return) }}</td>
              <td>{{ num((v.first.return - v.last.return) * 100, 1, true) }} 个百分点</td>
              <td>{{ pct(v.first.drawdown) }}</td>
              <td>{{ pct(v.historical?.medianStressed) }}</td>
              <td>{{ pct(v.fixed?.medianStressed) }}</td>
              <td>{{ pct(data.index.return) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="card-foot">
        <CircleHelp />
        <span>
          逐月名单在次月生效。固定组把最后一期名单用于全部历史，两组分别训练和排名，不使用结果重选当前方法。首组用累计收益比较，加压列为所有起始组的中位数。
          <button class="link" @click="visible = !visible">
            {{ visible ? '收起范围' : '查看数据范围' }}
            <ChevronDown />
          </button>
        </span>
      </div>
      <div v-if="visible" class="more">
        <p>
          {{ data.from }} 至 {{ data.through }} 共 {{ data.months }} 个月、{{
            num(data.sessions, 0)
          }}
          个交易日，{{ num(data.unique, 0) }} 个历史代码中载入 {{ num(data.series, 0) }} 个。逐月组每期可选
          {{ data.lagged.low }} – {{ data.lagged.high }} 只，固定组每期可选 {{ data.fixed.low }} –
          {{ data.fixed.high }} 只。旧代码、更名和退市缺价会影响两组结果。
        </p>
        <p v-if="data.gaps.length">
          以下 {{ data.gaps.length }} 个交易日的成分报价覆盖低于
          70%，两组均不在当天生成信号。原持仓的缺价继续按最近已知收盘估值。
        </p>
        <p v-if="data.gaps.length">{{ data.gaps.join('、') }}</p>
        <a
          class="link"
          href="https://github.com/yfiua/index-constituents"
          target="_blank"
          rel="noopener noreferrer"
        >
          查看成分档案来源
          <ArrowUpRight />
        </a>
      </div>
    </template>
    <div v-else class="intro">
      可用滞后一个月的历史指数成分做对照，检查将今天的名单套用回过去会带来多大偏差。
    </div>
  </section>
  <section v-if="reports" class="card archive">
    <header class="card-heading wrap">
      <h2>
        加入财报的影响
        <span class="pill">近似复核</span>
      </h2>
      <select v-if="data?.alternative" v-model="useAlternative" aria-label="切换财报对照来源">
        <option :value="false">{{ data.finance?.source }}</option>
        <option :value="true">{{ data.alternative.source }}</option>
      </select>
      <small v-else-if="reports.source">{{ reports.source }}</small>
      <button class="btn sm" @click="exportReport">
        <Download />
        导出披露覆盖
      </button>
    </header>
    <div class="intro">
      <b>保留 {{ reports.periods }} / {{ reports.n }} 期 · 跳过 {{ reports.skipped }} 期</b>
      <span v-if="reports.start">
        {{ reports.start }} 至 {{ reports.end }} · 保留期平均覆盖
        {{ pct(reports.includedCoverage, 1, false, false) }}
      </span>
    </div>
    <div class="table-scroll" v-if="reports.base && reports.overlay && reports.index">
      <table>
        <thead>
          <tr>
            <th>纯量价规则</th>
            <th>纳入财报后</th>
            <th>单期平均变化</th>
            <th>胜过原规则</th>
            <th>纳入后最大回撤</th>
            <th>同段指数</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>{{ pct(reports.base.return) }}</td>
            <td>{{ pct(reports.overlay.return) }}</td>
            <td>{{ num((reports.difference || 0) * 100, 2, true) }} 个百分点</td>
            <td>{{ reports.positive }} / {{ reports.periods }} 期</td>
            <td>{{ pct(reports.overlay.drawdown) }}</td>
            <td>{{ pct(reports.index.return) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="card-foot">
      <CircleHelp />
      <span>
        只选报告期在 180 天内且披露日、可用更新日均早于信号日的财报。逐月组当期有效覆盖须达到
        {{ pct(reports.required, 0, false, false) }}。
        <template v-if="reports.base">
          在固定规则中以 {{ reports.qualityWeight }}% 盈利质量与 {{ reports.growthWeight }}%
          成长性替换相应量价权重。只连接两组共有的合格周期，区间可能不连续。
        </template>
        <template v-else>保留期数不足 {{ reports.minPeriods }} 期，暂不展示表现。</template>
        <template v-if="data?.alternative">不同来源分别检验，覆盖日期和会计口径可能不同。</template>
        财报仍可能被事后修订，部分年份缺失，请谨慎解释。
      </span>
    </div>
  </section>
  <div v-else-if="market === 'hk' && data" class="hint">
    <CircleHelp />
    <span>本次复核未取得可用的港股披露日期档案。导入带日期的财报后可重新复核。</span>
  </div>
</template>
<style scoped>
.archive .intro {
  display: flex;
  gap: 6px 20px;
  justify-content: space-between;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--sub);
  padding: 0 22px 16px;
}
.intro b {
  font-weight: 570;
  color: var(--text);
}
.archive .hint {
  margin: 0 22px 16px;
}
.more {
  padding: 0 22px 18px;
  line-height: 1.8;
  font-size: 13px;
  color: var(--sub);
}
.more p {
  margin-bottom: 8px;
}
.chosen td {
  color: var(--brand);
  background: var(--brand-faint);
  font-weight: 570;
}
</style>
