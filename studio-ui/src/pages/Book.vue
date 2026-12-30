<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import {
  ArrowUpRight,
  CalendarClock,
  ChartPie,
  ChevronDown,
  CircleHelp,
  Download,
  Info,
  ChartNoAxesCombined,
  Printer,
  Smartphone,
  SlidersHorizontal,
  TriangleAlert,
} from '@lucide/vue'
import { go, home, openStock, saved, savedPlan, horizon, inspectJoint, inspectCalendar } from '../state'
import { dt, horizonName, labels, markets, num, pct, price, planDate, shortDate } from '../format'
import ExistingPositions from '../components/ExistingPositions.vue'
import OpeningCheck from '../components/OpeningCheck.vue'
import ReadingList from '../components/ReadingList.vue'
import MethodCheck from '../components/MethodCheck.vue'
import { csv } from '../data'
import type { Horizon, Market, MarketData, Plan, Portfolio } from '../types'

const data = computed(() => home.value!)
const shock = ref(5)
const advanced = ref(false)
const testing = ref(false)
const PressureDesk = defineAsyncComponent(() => import('../components/PressureDesk.vue'))
const reading = ref(false)
const pocket = ref(false)
const PocketDesk = defineAsyncComponent(() => import('../components/PocketDesk.vue'))
const positionsOpen = ref(false)
const held = computed(() => books.value.flatMap((d) => d.holdings.items))
const warnings = computed(() =>
  books.value.flatMap((d) => d.holdings.warnings.map((msg) => d.name + ' · ' + msg)),
)
const scope = ref<Market | 'all'>('all')
const time = ref<Horizon | 'all'>('all')
const funded = ref(false)
const horizons: Horizon[] = ['5', '63']
const books = computed(() => markets.map((m) => data.value.markets[m]).filter((d) => d.id && d.portfolio))
const lists = computed(() =>
  books.value
    .filter((d) => scope.value === 'all' || scope.value === d.market)
    .map((d) => ({
      ...d,
      groups: horizons
        .filter((h) => time.value === 'all' || time.value === h)
        .map((h) => {
          const b = d.plans[h]
          return { ...b, h, show: b.items.filter((p) => !funded.value || p.sizing.shares > 0) }
        }),
    })),
)
const visible = computed(() => lists.value.flatMap((d) => d.groups.flatMap((g) => g.show)))
const signals = computed(() =>
  books.value.flatMap((d) => horizons.flatMap((h) => d.plans[h].items.filter((p) => p.sizing.shares > 0))),
)
const outOfSync = computed(() =>
  signals.value.filter((p) => {
    const prior = savedPlan(p)
    return prior && prior.status === 'tracking' && prior.payload.sizing.shares !== p.sizing.shares
  }),
)
const potentialOverlap = computed(() => {
  const names = new Map<string, Pick<Plan, 'name' | 'symbol' | 'market' | 'issuer'>[]>()
  for (const p of [...signals.value, ...held.value]) {
    const id = p.name
      .replace(/[-－](S?W|S|B|H|U|WR|SS|R)$/i, '')
      .trim()
      .toUpperCase()
    const key = p.issuer?.startsWith('em:') ? p.issuer : id
    if (key.length < 3) continue
    names.set(key, [...(names.get(key) || []), p])
  }
  return [...names.entries()].filter(([, items]) => new Set(items.map((x) => x.market)).size > 1)
})
const overlaps = computed(() =>
  saved.value.filter(
    (r) =>
      r.status === 'tracking' &&
      ['pending', 'active', 'stale', 'missing', 'adjusted'].includes(r.review.state) &&
      !signals.value.some(
        (p) => p.market === r.market && r.symbol === p.symbol && r.day === p.asOf && r.horizon === p.horizon,
      ),
  ),
)
const forecast = (p: Portfolio) =>
  p.cash == null ? null : -((p.notional * shock.value) / 100 + p.costReserve)
const portion = (d: MarketData, h: Horizon) => {
  const b = d.plans[h]
  return d.portfolio.budget ? (b.budget - b.remaining) / d.portfolio.budget : 0
}
function select(m: Market) {
  scope.value = scope.value === m ? 'all' : m
}
function review(m: Market, h: Horizon) {
  horizon.value = h
  go('validation', m)
}
function download() {
  csv(
    '知衡三地计划-' + dt(data.value.now, true).slice(0, 10),
    [
      '市场',
      '币种',
      '数据日期',
      '信号周期',
      '股票代码',
      '名称',
      '行业',
      '观察开盘日',
      '当地开盘时间',
      '北京时间',
      '首次复核日',
      '二次复核日',
      '截止日',
      '收盘价',
      '区间下沿',
      '区间上沿',
      '失效线',
      '上方复核',
      '综合分',
      '模拟股数',
      '资金占用',
      '占总预算比例',
      '到失效线估算损失',
      '模拟限制',
      '历史验证提示',
      '观察条件',
      '复核要求',
      '支持理由',
      '关注风险',
      '计划生成时间',
    ],
    visible.value.map((p) => [
      labels[p.market],
      p.currency,
      p.asOf,
      p.horizon,
      p.symbol,
      p.name,
      p.sector,
      p.entry,
      p.opening,
      dt(p.opening, true),
      p.midReview,
      p.secondReview,
      p.expires,
      p.price,
      p.levels.low,
      p.levels.high,
      p.levels.invalid,
      p.levels.review,
      p.score,
      p.sizing.shares,
      p.sizing.cost,
      p.sizing.exposure,
      p.sizing.loss,
      p.sizing.reason,
      data.value.markets[p.market].plans[String(p.horizon) as Horizon].diagnostic.notes.join(' | '),
      p.condition,
      p.exit,
      p.reason.join(' | '),
      p.warnings.join(' | '),
      data.value.markets[p.market].created,
    ]),
  )
}
const printPage = () => window.print()
</script>

<template>
  <PocketDesk v-if="pocket" @close="pocket = false" />
  <div v-else class="book-page stack" :class="{ reading }">
    <header class="between wrap book-top" :class="{ 'no-print': reading }">
      <div class="segment no-print" v-if="books.length" role="group" aria-label="计划视图">
        <button :class="{ on: !reading }" :aria-pressed="!reading" @click="reading = false">资金计划</button>
        <button :class="{ on: reading }" :aria-pressed="reading" @click="reading = true">核查依据</button>
        <button @click="pocket = true">
          <Smartphone />
          随身简报
        </button>
        <button @click="inspectCalendar">
          <CalendarClock />
          复核日历
        </button>
      </div>
      <div v-if="reading" class="reading-caption">
        按计划并排核对财务、公告、新闻与行业线索。点击标题查看原文。
      </div>
      <div v-else class="print-only">
        <h2 class="title-icon">
          <ChartPie />
          双周期资金安排
        </h2>
        <p>按下次开盘条件均满足测算，三地预算分别计价。预算包含手动登记的已有仓位。</p>
      </div>
      <div v-if="!reading" class="rows wrap no-print">
        <button
          class="btn"
          v-if="books.length"
          :aria-expanded="positionsOpen"
          @click="positionsOpen = !positionsOpen"
        >
          <ChartPie />
          已有仓位{{ held.length ? ' · ' + held.length : '' }}
          <ChevronDown :class="{ rotate: positionsOpen }" />
        </button>
        <button class="btn" @click="go('settings')">
          <SlidersHorizontal />
          调整预算
        </button>
        <button class="btn" :disabled="!visible.length" @click="printPage">
          <Printer />
          打印
        </button>
        <button class="btn primary" :disabled="!visible.length" @click="download">
          <Download />
          导出清单
        </button>
      </div>
    </header>
    <section v-if="!books.length" class="card empty">
      <CalendarClock />
      <h3>还没有市场计划</h3>
      <p>先选择市场，更新行情和公开资料。</p>
      <button class="btn" @click="go('sources')">前往数据中心</button>
    </section>
    <template v-else>
      <template v-if="!reading">
        <ExistingPositions v-if="positionsOpen" :books="books" class="no-print" />
        <div class="hint caution" v-if="warnings.length">
          <TriangleAlert />
          <div class="grow">
            <p v-for="w in warnings" :key="w">{{ w }}</p>
          </div>
          <button class="link no-print" @click="positionsOpen = true">核对仓位</button>
        </div>
        <section class="book-cards" aria-label="双周期资金安排">
          <template v-for="m in markets" :key="m">
            <article
              v-if="data.markets[m].portfolio"
              v-for="d in [data.markets[m]]"
              :key="d.market"
              class="card allocation-card"
              :class="{ current: scope === m }"
            >
              <button class="between card-label" @click="select(m)" :aria-pressed="scope === m">
                <h3>
                  {{ labels[m] }}
                  <small>{{ d.currency }}</small>
                </h3>
                <span :class="['pill', d.stale ? 'caution' : '']">
                  {{ d.stale ? '行情滞后' : shortDate(d.asOf) + ' 收盘' }}
                  <ArrowUpRight />
                </span>
              </button>
              <div class="between figures">
                <div>
                  <small>{{ d.holdings.items.length ? '已知市值与模拟占用' : '模拟占用' }}</small>
                  <strong>{{ num(d.portfolio.cost, 0) }}</strong>
                </div>
                <div>
                  <small>保留现金</small>
                  <b>{{ num(d.portfolio.cash, 0) }}</b>
                </div>
              </div>
              <div class="bar">
                <div
                  class="existing"
                  v-if="d.holdings.value"
                  :style="{
                    width: Math.min(100, (100 * d.holdings.value) / (d.portfolio.budget || 1)) + '%',
                  }"
                ></div>
                <div class="quick" :style="{ width: portion(d, '5') * 100 + '%' }"></div>
                <div class="patient" :style="{ width: portion(d, '63') * 100 + '%' }"></div>
              </div>
              <div class="between legend">
                <span>
                  <i class="quick" />
                  短期 {{ pct(portion(d, '5'), 1, false, false) }}
                </span>
                <span>
                  <i class="patient" />
                  长期 {{ pct(portion(d, '63'), 1, false, false) }}
                </span>
                <small>{{ d.portfolio.count }} 只模拟</small>
              </div>
              <div v-if="d.holdings.items.length" class="between cap-line">
                <small>
                  <i class="existing" />
                  已有 · {{ d.holdings.items.length }} 只
                </small>
                <span>
                  {{ d.holdings.missing ? '估值不全' : num(d.holdings.value, 0) }} · 风险预留
                  {{ num(d.holdings.risk, 0) }}
                </span>
              </div>
              <div class="between cap-line">
                <small>{{ d.holdings.items.length ? '已用风险 / 总额度' : '至失效线 / 风险额度' }}</small>
                <span>{{ num(d.portfolio.loss, 0) }} / {{ num(d.portfolio.cap, 0) }}</span>
              </div>
            </article>
            <button class="card empty" v-else @click="go('sources', m)">
              {{ labels[m] }} · 待更新
              <ArrowUpRight />
            </button>
          </template>
        </section>
        <OpeningCheck class="no-print" :books="books" />
        <section class="card stress">
          <div class="between wrap stress-head">
            <header class="rows">
              <b>若已有和模拟仓位同时下跌</b>
              <select aria-label="同时下跌幅度" v-model.number="shock">
                <option v-for="v in [3, 5, 10, 15, 20]" :key="v" :value="v">{{ v }}%</option>
              </select>
            </header>
            <div class="rows wrap risk-estimates">
              <span v-for="d in books" :key="d.market">
                {{ d.currency }}
                <b>{{ num(forecast(d.portfolio), 0) }}</b>
              </span>
            </div>
            <div class="rows wrap">
              <button class="btn tint sm no-print" @click="testing = !testing" :aria-expanded="testing">
                <ChartNoAxesCombined />
                历史压力测试
              </button>
              <button class="link no-print" @click="advanced = !advanced" :aria-expanded="advanced">
                {{ advanced ? '收起' : '风险明细' }}
                <ChevronDown :class="{ rotate: advanced }" />
              </button>
            </div>
          </div>
          <template v-if="advanced">
            <div class="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>市场</th>
                    <th>最大行业</th>
                    <th>行业占预算</th>
                    <th>组合年化波动</th>
                    <th>基准 β</th>
                    <th>最差单日</th>
                    <th>共同样本</th>
                    <th>联动较强</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="d in books" :key="d.market">
                    <td>{{ d.name }}</td>
                    <td>{{ d.portfolio.sectors[0]?.name || '—' }}</td>
                    <td>{{ pct(d.portfolio.sectors[0]?.weight, 1, false, false) }}</td>
                    <td>{{ pct(d.portfolio.stats.vol, 2, false, false) }}</td>
                    <td>{{ num(d.portfolio.stats.beta, 2) }}</td>
                    <td :title="d.portfolio.stats.worstDay">{{ pct(d.portfolio.stats.worst) }}</td>
                    <td>
                      {{
                        d.portfolio.stats.span
                          ? d.portfolio.stats.samples + ' / ' + d.portfolio.stats.span
                          : '—'
                      }}
                    </td>
                    <td>{{ d.portfolio.stats.maxPair ? d.portfolio.stats.pairs.length + ' 对' : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="pairs" v-for="d in books.filter((b) => b.portfolio.stats.maxPair)" :key="d.market">
              <span class="sub">{{ d.name }} · 相关性最高</span>
              <b>{{ d.portfolio.stats.maxPair?.a }} / {{ d.portfolio.stats.maxPair?.b }}</b>
              <span :class="{ warn: d.portfolio.stats.pairs.length }">
                {{ num(d.portfolio.stats.maxPair?.rho, 2) }}
              </span>
            </div>
            <div class="card-foot">
              <CircleHelp />
              <span>
                已有仓位从收盘价估算，新增计划从观察上沿估算，损失含费用预留。用当前权重和最近 126
                个交易日的复权涨跌测算波动、相对于各自基准的敏感度 β
                和联动性，现金收益按零计算。共同有效样本少于 60 日时不展示统计值。收益相关系数 ≥ 0.70
                计为联动较强。历史情景无法限制实际损失。
              </span>
            </div>
          </template>
        </section>
        <PressureDesk
          v-if="testing"
          class="no-print"
          :books="books"
          :revision="data.revision"
          @close="testing = false"
        />
        <div v-if="potentialOverlap.length || overlaps.length || outOfSync.length" class="hint caution">
          <TriangleAlert />
          <div class="grow">
            <p v-for="[key, pair] in potentialOverlap" :key="key">
              {{ pair.map((x) => x.name + ' ' + x.symbol).join('、') }}
              {{
                key.startsWith('em:')
                  ? '匹配同一机构编号，请核对跨市场重复敞口。'
                  : '名称相近，请核对是否为同一发行人。'
              }}
            </p>
            <p v-if="overlaps.length">
              另有 {{ overlaps.length }} 条跟踪记录未合入本次预算，请先核对已有风险。
            </p>
            <p v-if="outOfSync.length">
              {{ outOfSync.length }} 条已保存计划的股数与本次重算不同，复盘仍使用原记录。
            </p>
          </div>
          <button class="link" @click="go('journal')">查看复盘</button>
        </div>
      </template>
      <div class="between wrap book-filters no-print">
        <div class="rows wrap">
          <div class="segment compact">
            <button :class="{ on: scope === 'all' }" @click="scope = 'all'">全部市场</button>
            <button
              v-for="d in books"
              :key="d.market"
              :class="{ on: scope === d.market }"
              @click="scope = d.market"
            >
              {{ d.name }}
            </button>
          </div>
          <div class="segment compact">
            <button :class="{ on: time === 'all' }" @click="time = 'all'">双周期</button>
            <button v-for="h in horizons" :key="h" :class="{ on: time === h }" @click="time = h">
              {{ horizonName(h) }} {{ h }} 日
            </button>
          </div>
        </div>
        <label class="rows">
          <input type="checkbox" v-model="funded" />
          只看有模拟股数的计划
        </label>
      </div>
      <ReadingList v-if="reading" :plans="visible" />
      <template v-else>
        <p class="print-only">
          知衡投研 · 生成于 {{ dt(data.now, true) }} · 按本机已更新的行情及偏好设置计算
        </p>
        <section v-for="d in lists" :key="d.market" class="card sheet">
          <header class="between wrap card-heading">
            <h2>
              {{ d.name }}
              <small>{{ d.currency }} · {{ d.asOf }} 收盘</small>
            </h2>
            <span class="print-only" v-if="d.preopen">
              观察开盘 · 北京 {{ dt(d.preopen.opening, true)
              }}{{ d.preopen.status === 'ready' ? '' : ' · 本期窗口不可用' }}
            </span>
            <span class="rows sub">
              <CalendarClock />
              {{ d.timezone }} · {{ d.stale ? '行情滞后' : d.clock.state }}
              <button class="link no-print" @click="inspectJoint(d.market)">
                双周期检验
                <ArrowUpRight />
              </button>
            </span>
          </header>
          <article v-for="g in d.groups" :key="g.h" class="group">
            <div class="between wrap group-head">
              <h3>
                <i :class="g.h === '5' ? 'quick' : 'patient'" />
                {{ horizonName(g.h) }} {{ g.h }} 日
                <small>{{ g.h === '5' ? '约一周' : '约三个月' }}</small>
              </h3>
              <button class="link" :class="{ warn: !g.diagnostic.scale }" @click="review(d.market, g.h)">
                {{ g.diagnostic.notes[0] || '查看历史验证' }}
                <ArrowUpRight />
              </button>
            </div>
            <div v-if="g.show.length" class="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>候选 / 行业</th>
                    <th>代码</th>
                    <th>开盘日</th>
                    <th>观察区间</th>
                    <th>失效线</th>
                    <th>上方复核</th>
                    <th>复核 / 到期</th>
                    <th>模拟股数</th>
                    <th>占用资金</th>
                    <th>估算损失</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="p in g.show"
                    :key="p.symbol"
                    @click="openStock(p.market, p.symbol, undefined, g.h)"
                  >
                    <td>
                      <button class="name" :title="p.name">
                        <b>{{ p.name }}</b>
                        <small>{{ p.sector }}</small>
                      </button>
                    </td>
                    <td>{{ p.symbol }}</td>
                    <td>{{ planDate(p.entry, p.asOf) }}</td>
                    <td>{{ price(p.levels.low, d.market) }} – {{ price(p.levels.high, d.market) }}</td>
                    <td>{{ price(p.levels.invalid, d.market) }}</td>
                    <td>{{ price(p.levels.review, d.market) }}</td>
                    <td class="review-dates">
                      <span>
                        {{ planDate(p.midReview, p.asOf) }}
                        <template v-if="p.secondReview">、{{ planDate(p.secondReview, p.asOf) }}</template>
                      </span>
                      <small>到期 {{ planDate(p.expires, p.asOf) }}</small>
                    </td>
                    <template v-if="p.sizing.shares">
                      <td>
                        <b>{{ num(p.sizing.shares, 0) }}</b>
                      </td>
                      <td>{{ num(p.sizing.cost) }}</td>
                      <td>{{ num(p.sizing.loss) }}</td>
                    </template>
                    <td v-else colspan="3" class="muted">
                      <span class="reason" :title="p.sizing.reason">{{ p.sizing.reason }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="unfilled">
              <Info />
              当前范围暂无符合条件的计划，本周期保留现金。
            </div>
            <MethodCheck :market="d.market" :h="g.h" compact />
          </article>
          <section class="print-only print-notes">
            <p v-for="g in d.groups" :key="g.h">
              <b>{{ horizonName(g.h) }}验证</b>
              {{ g.diagnostic.notes.join('。') || '仅供模拟，过往表现不能保证未来收益' }}。
            </p>
            <p>
              量价回测按往返 {{ d.constraints.costBps }} 个基点估算成本，加压情景另计 20
              个基点。当前计划还受财报、公告、仓位和整手限制影响。
            </p>
          </section>
        </section>
        <div class="hint">
          <Info />
          <span>
            所有开盘与复核日期均按交易所当地时间。价格越过开盘区间即放弃该次模拟，失效线用于人工复核，不保证能按该价退出。上方资金和风险始终按三地完整计划分别测算，筛选仅影响下方清单和导出。
          </span>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.existing {
  background: var(--blue);
}
.cap-line i.existing {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 2px;
  margin-right: 6px;
}
.book-page {
  min-width: 0;
}
.reading-caption {
  font-size: 13px;
  color: var(--sub);
}
.book-top p {
  font-size: 13px;
  color: var(--sub);
  margin-top: 4px;
}
.book-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space);
}
.allocation-card {
  padding: 18px 21px 14px;
}
.current {
  border-color: var(--brand);
}
.card-label {
  width: 100%;
}
.card-label small,
.group-head small,
.card-heading small {
  font-size: 12px;
  font-weight: 450;
  color: var(--sub);
  margin-left: 5px;
}
.card-label .lucide {
  width: 13px;
  height: 13px;
}
.figures {
  margin: 14px 0 11px;
  align-items: end;
}
.figures strong,
.figures b {
  display: block;
  line-height: 1.3;
  letter-spacing: -0.55px;
}
.figures strong {
  font-size: clamp(19px, 1.7vw, 27px);
  font-weight: 640;
  color: var(--ink);
}
.figures b {
  font-weight: 530;
  font-size: 17px;
}
.figures div:last-child {
  text-align: right;
}
.bar {
  height: 7px;
  display: flex;
  border-radius: 8px;
  overflow: hidden;
  background: var(--edge);
}
.bar div {
  transition: width 0.25s;
}
.quick {
  background: var(--blue);
}
.patient {
  background: var(--accent);
}
.legend {
  font-size: 12px;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--sub);
  margin-top: 9px;
}
.legend i,
.group-head i {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 6px;
  border-radius: 3px;
}
.cap-line {
  border-top: 1px solid var(--line);
  margin-top: 12px;
  padding-top: 10px;
  font-size: 13px;
  gap: 5px;
  flex-wrap: wrap;
}
.stress-head {
  padding: 14px 21px;
}
.stress select {
  width: 83px;
  font-weight: 550;
  height: 32px;
  padding-block: 0;
}
.stress table td,
.stress table th {
  white-space: nowrap;
}
.rotate {
  transform: rotate(180deg);
}
.risk-estimates {
  gap: 24px;
  color: var(--sub);
  font-size: 12px;
}
.risk-estimates b {
  color: var(--ink);
  font-size: 15px;
  margin-left: 6px;
}
.pairs {
  padding: 9px 20px;
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 13px;
}
.book-filters label {
  font-size: 13px;
  cursor: pointer;
  color: var(--sub);
}
.book-filters input {
  accent-color: var(--brand);
}
.sheet .card-heading {
  padding: 17px 21px;
  border-bottom: 1px solid var(--edge);
}
.card-heading .sub {
  font-size: 12px;
}
.card-heading .lucide,
.unfilled .lucide {
  width: 15px;
  height: 15px;
}
.group-head {
  padding: 13px 21px;
}
.group-head h3 {
  font-size: 14px;
}
.group-head .link {
  font-size: 12px;
}
.group + .group {
  border-top: 1px solid var(--edge);
}
.group tbody tr {
  cursor: pointer;
}
.group td,
.group th {
  padding: 10px 8px;
  text-align: right;
  font-size: 13px;
  white-space: nowrap;
}
.group th {
  font-size: 12px;
}
.group td:first-child,
.group th:first-child {
  padding-left: 21px;
  text-align: left;
}
.group td:last-child,
.group th:last-child {
  padding-right: 21px;
}
.name {
  display: block;
  text-align: left;
  max-width: 145px;
}
.name b,
.name small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.name:hover b {
  color: var(--brand);
}
.reason {
  max-width: 230px;
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  margin-left: auto;
}
.review-dates small {
  display: block;
  font-size: 11px;
  color: var(--sub);
  margin-top: 2px;
}
.unfilled {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 21px 20px;
  font-size: 13px;
  color: var(--sub);
}
.print-only {
  display: none;
}
@media (max-width: 1280px) {
  .allocation-card {
    padding: 16px 16px 12px;
  }
  .group th,
  .group td {
    font-size: 12px;
  }
  .name {
    max-width: 120px;
  }
  .reason {
    max-width: 187px;
  }
}
@media (max-width: 930px) {
  .book-cards {
    grid-template-columns: 1fr;
  }
  .risk-estimates {
    gap: 12px;
  }
}
</style>
<style>
@media print {
  @page {
    size: A4 landscape;
    margin: 10mm 10mm 13mm;
    @bottom-left {
      content: '知衡投研     /     研究模拟     ·     不构成交易指令';
      color: #526674;
      font:
        8pt 'Microsoft YaHei',
        sans-serif;
    }
    @bottom-right {
      content: '第 ' counter(page) ' / ' counter(pages) ' 页';
      color: #526674;
      font:
        8pt 'Microsoft YaHei',
        sans-serif;
    }
  }
  :root:has(.book-page) {
    color-scheme: light;
    /* Static faces keep exported figures selectable without Chromium's Type 3 glyphs. */
    font-family: Arial, 'Microsoft YaHei UI', 'Microsoft YaHei', 'PingFang SC', sans-serif;
    --ink: #182931;
    --text: #25394b;
    --sub: #41525f;
    --edge: #becdd4;
    --muted: #4a5b6b;
    --brand: #087b70;
    --blue: #476cb0;
    --surface: #fff;
    --canvas: #fff;
    --soft: #f8fafa;
    --flat: #fff;
    --space: 8px;
  }
  .book-page .stress select {
    appearance: none;
    border: 0;
    padding-inline: 0;
  }
  html:has(.book-page),
  body:has(.book-page),
  #app:has(.book-page),
  .shell:has(.book-page),
  .app-body:has(.book-page),
  #workspace:has(.book-page),
  .content:has(.book-page),
  .book-page .table-scroll {
    display: block !important;
    position: static !important;
    overflow: visible !important;
    width: 100% !important;
    max-width: none !important;
    height: auto !important;
    min-height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .shell:has(.book-page)
    :is(
      .sidebar,
      .app-head,
      .btn,
      .no-print,
      .toasts,
      .icon,
      .disclaimer,
      .nav-mask,
      .lucide,
      .job-capsule,
      .drawer,
      .filter-tools
    ) {
    display: none !important;
  }
  .book-page.stack {
    display: flex;
    flex-direction: column;
    gap: 7px;
    font-size: 9pt;
  }
  .book-page .print-only {
    display: block;
    font-size: 9pt;
    order: -1;
  }
  .book-page .print-notes {
    border-top: 1px solid var(--edge);
    padding: 7px 14px;
    font-size: 8.5pt;
    line-height: 1.55;
    color: var(--sub);
    break-inside: avoid;
  }
  .book-page .print-notes b {
    margin-right: 5px;
    color: var(--ink);
  }
  .book-page .book-top {
    order: -2;
  }
  .book-page > .hint:last-child {
    order: -1;
    background: #eef4f5;
    font-size: 9pt;
    padding: 6px 9px;
  }
  .book-page .stress-head {
    padding: 5px 14px;
  }
  .book-page .stress td,
  .book-page .stress th {
    padding: 6px 14px;
    font-size: 9pt;
    height: auto;
  }
  .book-page .stress .pairs {
    padding: 4px 14px;
    font-size: 9pt;
  }
  .book-page .card-foot {
    padding: 7px 14px;
    font-size: 9pt;
  }
  .book-page .allocation-card {
    padding: 9px 12px;
  }
  .book-page .figures {
    margin: 6px 0;
  }
  .book-page .book-cards {
    grid-template-columns: repeat(3, 1fr);
  }
  .book-page .sheet {
    break-before: page;
  }
  .book-page .card {
    box-shadow: none;
    overflow: visible;
  }
  .book-page .sheet .card-heading,
  .book-page .group .group-head {
    padding: 9px 14px;
  }
  .book-page .group th,
  .book-page .group td,
  .book-page .group button {
    font-size: 9pt;
    white-space: normal;
    line-height: 1.3;
    height: auto;
  }
  .book-page .group tr td,
  .book-page .group tr th {
    padding-top: 4px;
    padding-bottom: 4px;
  }
  .book-page .group .name {
    max-width: 160px;
  }
  .book-page .group .name *,
  .book-page .group .reason {
    white-space: normal;
    max-width: none;
    line-height: 1.3;
  }
  .book-page tr,
  .book-page .group-head {
    break-inside: avoid;
  }
  .book-page .group-head {
    break-after: avoid;
  }
}
</style>
