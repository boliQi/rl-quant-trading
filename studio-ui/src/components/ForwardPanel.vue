<script setup lang="ts">
import { ref, watch } from 'vue'
import { ChevronDown, CircleHelp, Download, History, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { api } from '../api'
import { csv, resource, paginate } from '../data'
import { dt, names, num, pct, price, planDate } from '../format'
import { horizon, market, openStock } from '../state'
import MarketToggle from './MarketToggle.vue'
import PeriodToggle from './PeriodToggle.vue'
import Pager from './Pager.vue'
import CandidateReview from './CandidateReview.vue'
import OpeningReview from './OpeningReview.vue'
import BatchPanel from './BatchPanel.vue'
defineProps<{ candidates: boolean; path?: boolean; day?: string }>()
const { value: result, error, loading, retry } = resource((m, abort) => api.forward(m, horizon.value, abort))
const opened = ref<number>(),
  onlyGrid = ref(false)
watch(horizon, retry)
watch([horizon, market], () => {
  opened.value = undefined
})
const { page, size, count, subset } = paginate(
  () => result.value?.rows.filter((v) => !onlyGrid.value || v.independent) || [],
  15,
)
function save() {
  if (!result.value) return
  csv(
    '系统首版跟踪-' + market.value + '-' + horizon.value + '日',
    [
      '市场',
      '周期',
      '信号日',
      '发布时间',
      '开盘日',
      '到期日',
      '不重叠组',
      '模型',
      '模型版本',
      '币种',
      '当期预算',
      '状态',
      '拟参与',
      '触发',
      '未触发',
      '缺价',
      '实际触发金额',
      '模拟损益',
      '预算收益率',
      '同投入指数回报率',
    ],
    result.value.rows.map((r) => [
      r.market,
      r.horizon,
      r.day,
      r.created,
      r.entry,
      r.expires,
      r.independent ? '是' : '否',
      names[r.method],
      r.revision,
      result.value!.currency,
      r.budget,
      r.label,
      r.funded,
      r.triggered,
      r.missed,
      r.missing,
      r.deployed,
      r.gain,
      r.net,
      r.index,
    ]),
  )
}
</script>
<template>
  <div class="between wrap">
    <MarketToggle />
    <PeriodToggle />
  </div>
  <div class="card empty" v-if="loading">
    <LoaderCircle class="spin" />
    正在复核各期计划
  </div>
  <div v-else-if="error" class="card empty">
    {{ error }}
    <button class="btn" @click="retry">重试</button>
  </div>
  <BatchPanel v-else-if="result && path" :result="result" :day="day" />
  <CandidateReview v-else-if="result && candidates" :result="result" />
  <template v-else-if="result">
    <section class="card card-pad">
      <header class="between wrap">
        <h2 class="title-icon">
          <History />
          每日首次生成的组合
        </h2>
        <div class="rows wrap">
          <OpeningReview v-if="result.count" />
          <button class="btn sm" :disabled="!result.count" @click="save">
            <Download />
            导出首版记录
          </button>
        </div>
      </header>
      <p>
        记录每个收盘日第一份在次日开盘前生成的完整方案。保留当时的预算、模拟限制与零股观察，不受后续重算和个人收藏影响。
      </p>
      <div class="facts">
        <div>
          <small>记录批次</small>
          <b>{{ result.count }}</b>
        </div>
        <div>
          <small>全部触发 / 拟参与</small>
          <b>{{ result.triggered }} / {{ result.funded }}</b>
        </div>
        <div>
          <small>不重叠到期批次</small>
          <b>{{ result.matured }}</b>
        </div>
        <div>
          <small>可比批次 / 全现金</small>
          <b>{{ result.matched }} / {{ result.cash }}</b>
        </div>
        <div>
          <small>平均单期净回报</small>
          <b>{{ pct(result.mean) }}</b>
        </div>
        <div>
          <small>同投入指数回报</small>
          <b>{{ pct(result.index) }}</b>
        </div>
      </div>
      <div v-if="result.gaps" class="hint caution">
        <TriangleAlert />
        有 {{ result.gaps }} 个不重叠到期批次缺少可靠报价。为免遗漏造成偏差，暂停展示平均表现。
      </div>
      <div class="hint">
        <CircleHelp />
        <span>
          从最早一批起，下一批的开盘日须晚于上一批的到期日。平均值只使用已到期、周期预算大于零的可比批次，含全现金期。未进入区间的资金留作现金。基准按实际触发金额和相同日期计算。不会把每天重叠的计划收益相加。
        </span>
      </div>
    </section>
    <section v-if="result.count" class="card editions">
      <header class="card-heading wrap">
        <h2>
          首版记录
          <span class="pill">{{ result.currency }}</span>
        </h2>
        <label class="rows">
          <input type="checkbox" v-model="onlyGrid" />
          仅看不重叠批次
        </label>
      </header>
      <article v-for="r in subset" :key="r.id" class="edition">
        <button
          class="summary"
          @click="opened = opened === r.id ? undefined : r.id"
          :aria-expanded="opened === r.id"
        >
          <span>
            <b>{{ r.day }}</b>
            <small>{{ r.independent ? '不重叠' : '日期重叠' }} · {{ names[r.method] }}</small>
          </span>
          <span>
            <small>计划周期</small>
            {{ planDate(r.entry, r.day) }} – {{ planDate(r.expires, r.day) }}
          </span>
          <span>
            <small>拟参与 / 已触发</small>
            {{ r.funded }} / {{ r.triggered }}
          </span>
          <span>
            <small>原始预算</small>
            {{ num(r.budget, 0) }}
          </span>
          <span>
            <small>扣费回报</small>
            {{ pct(r.net) }}
          </span>
          <span>
            <small>{{ result.benchmark }} · 同投入</small>
            {{ pct(r.index) }}
          </span>
          <span class="pill" :class="{ caution: r.missing, positive: r.state === 'complete' }">
            {{ r.label }}
          </span>
          <ChevronDown :class="{ upward: opened === r.id }" />
        </button>
        <section v-if="opened === r.id" class="details">
          <p>
            {{ dt(r.created, true) }}（北京时间）发布 · {{ r.revision }} · 市场{{ r.risk }} · 评分
            {{ num(r.rated, 0) }} 只 · 触发投入 {{ num(r.deployed) }} · 模拟损益 {{ num(r.gain) }}
          </p>
          <p v-if="r.diagnostic.notes.length">{{ r.diagnostic.notes.join('，') }}。</p>
          <div class="table-scroll" v-if="r.items.length">
            <table>
              <thead>
                <tr>
                  <th>股票</th>
                  <th>区间</th>
                  <th>原股数</th>
                  <th>开盘价</th>
                  <th>状态</th>
                  <th>单股净回报</th>
                  <th>失效 / 复核</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="v in r.items" :key="v.symbol">
                  <td>
                    <button
                      class="link"
                      @click="openStock(r.market, v.symbol, undefined, horizon)"
                      :title="'查看当前研究 · ' + v.symbol"
                    >
                      {{ v.name }}
                    </button>
                  </td>
                  <td>{{ price(v.low, r.market) }} – {{ price(v.high, r.market) }}</td>
                  <td>{{ num(v.shares, 0) }}</td>
                  <td>{{ price(v.review.opening, r.market) }}</td>
                  <td>
                    <span class="why">{{ v.why || v.review.label }}</span>
                  </td>
                  <td>{{ pct(v.review.return) }}</td>
                  <td>
                    {{ planDate(v.review.invalidOn, r.day) }} /
                    {{ planDate(v.review.reviewOn, r.day) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else>当时没有符合筛选条件的计划。</p>
        </section>
      </article>
      <Pager
        v-model:page="page"
        v-model:size="size"
        :count="count"
        :total="onlyGrid ? result.rows.filter((r) => r.independent).length : result.count"
      />
    </section>
    <div v-else class="empty card">
      <History />
      <h3>暂无开盘前的首版记录</h3>
      <p>完成一次全市场更新后，从下一次仍未开盘的计划开始记录。不会倒填过去的信号。</p>
    </div>
    <p class="aside">
      本页使用最近
      {{ result.limit }}
      批记录。当前持有期内的表现为收盘估值，失效与复核只标记时间，未模拟提前成交。点击公司名可以查看最新研究。
    </p>
  </template>
</template>
<style scoped>
p {
  font-size: 13px;
  line-height: 1.75;
  color: var(--sub);
  margin-top: 8px;
}
.facts {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
  margin: 20px 0;
}
.facts b {
  display: block;
  font-size: clamp(17px, 1.6vw, 24px);
  font-weight: 620;
  color: var(--ink);
}
.editions label {
  font-size: 13px;
  color: var(--sub);
  cursor: pointer;
}
.editions input {
  accent-color: var(--brand);
}
.edition {
  border-top: 1px solid var(--line);
}
.summary {
  display: grid;
  width: 100%;
  grid-template-columns: 1.35fr 1.1fr 0.95fr 1fr 0.9fr 1.2fr 1.15fr 20px;
  gap: 14px;
  align-items: center;
  justify-items: start;
  padding: 16px 21px;
  text-align: left;
  font-size: 13px;
}
.summary:hover {
  background: var(--hover);
}
.summary small {
  display: block;
  font-size: 12px;
}
.summary b {
  font-size: 14px;
  color: var(--ink);
}
.summary .pill {
  white-space: normal;
}
.summary .lucide {
  width: 16px;
  color: var(--sub);
}
.upward {
  transform: rotate(180deg);
}
.details {
  background: var(--flat);
  padding: 10px 20px 18px;
  border-top: 1px solid var(--line);
}
.details table {
  margin-top: 15px;
  background: var(--surface);
}
.why {
  display: block;
  max-width: 240px;
  white-space: normal;
}
.aside {
  font-size: 12px;
  margin-top: 0;
}
@media (max-width: 1190px) {
  .facts {
    grid-template-columns: repeat(3, 1fr);
  }
  .summary {
    grid-template-columns: repeat(4, 1fr);
  }
}
@media (max-width: 640px) {
  .facts,
  .summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
