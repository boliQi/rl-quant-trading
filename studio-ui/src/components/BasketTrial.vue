<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowDownToLine, Info, RotateCcw, TriangleAlert, CircleHelp } from '@lucide/vue'
import { csv } from '../data'
import { labels, pct, tone } from '../format'
import type { SessionData } from '../sessionMoves'
import { custom, common, exportMix, names, testMix, type Mode } from '../basketRisk'
const props = defineProps<{ data: SessionData }>()
const mode = ref<Mode>('equal')
const modes = Object.keys(names) as Mode[]
const parts = ref<(number | string)[]>([20, 20, 20, 20, 20])
const sample = computed(() => common(props.data))
const weights = computed(() =>
  mode.value === 'manual' ? custom(parts.value) : sample.value?.stats.methods[mode.value],
)
const trial = computed(() =>
  sample.value && weights.value ? testMix(sample.value.rows, weights.value) : null,
)
const stats = computed(() => trial.value?.stats)
const warning = computed(() => {
  const v = sample.value?.stats
  if (!v) return '五股日线和比例未对齐，请更新软件并重新打开。'
  if (v.reason === 'coverage') return '近 126 个交易日需要至少 105 个共同日。只显示缺口，不估算风险。'
  if (v.reason === 'declines') return '至少一只股票的下跌日少于 20 日，暂不提供按波动分配。'
  if (v.reason === 'flat') return '至少一只股票的波动值接近零，暂不提供按波动分配。'
  return ''
})
const dates = computed(() => stats.value?.worst || [])
const focus = ref('')
const selected = computed(() => dates.value.find((z) => z.day === focus.value) ?? dates.value[0])
const peak = computed(() =>
  Math.max(0.00001, ...dates.value.map((z) => Math.max(Math.abs(z.value!), Math.abs(z.equal!)))),
)
const largest = computed(() => {
  const s = stats.value
  if (!s) return null
  const low = Math.min(...s.stress)
  if (low >= -0.00005) return null
  const i = s.stress.indexOf(low)
  return { code: props.data.items[i].name || props.data.items[i].symbol, value: low }
})
const amount = (v?: number | null) => pct(v, 2, false, false)
function points(x: number) {
  if (Math.abs(x) < 0.00005) return '0.00'
  return (x > 0 ? '+' : '−') + (Math.abs(x) * 100).toFixed(2)
}
function reset() {
  parts.value = props.data.items.map(() => 20)
  focus.value = ''
}
function change(k: Mode) {
  mode.value = k
  focus.value = ''
}
function download() {
  if (!weights.value || !trial.value) return
  const table = exportMix(props.data, weights.value, mode.value, trial.value.history)
  csv(
    ['五股试算', labels[props.data.market], props.data.asOf, names[mode.value]].join('-'),
    table.columns,
    table.rows,
  )
}
</script>
<template>
  <section class="basket" aria-label="五股试算">
    <div class="bar between">
      <div class="choices" role="group" aria-label="试算分配方式">
        <button
          v-for="k in modes"
          :key="k"
          :aria-pressed="mode === k"
          :disabled="!sample?.covered || (!!sample.stats.reason && k !== 'manual' && k !== 'equal')"
          @click="change(k)"
        >
          {{ names[k] }}
        </button>
      </div>
      <button class="btn" @click="download" :disabled="!trial">
        <ArrowDownToLine />
        导出{{ sample?.covered ? '试算' : '缺口' }}
      </button>
    </div>
    <div class="context">
      <Info />
      <span>
        固定这五只候选，按不同份额回看历史。试算不改计划和模拟额度。{{ sample?.stats.pairs ?? '—' }}
        / 126 个共同日。
      </span>
    </div>
    <p v-if="warning" class="notice">
      <TriangleAlert />
      {{ warning }}
    </p>
    <template v-if="sample">
      <div class="cards" v-if="stats" aria-live="polite">
        <div>
          <small>最差 {{ stats.mine.worstCount }} 日平均涨跌</small>
          <b :class="tone(stats.mine.tail)">{{ pct(stats.mine.tail) }}</b>
          <span>等分 {{ pct(stats.equal.tail) }}</span>
        </div>
        <div>
          <small>最差单日</small>
          <b :class="tone(stats.mine.worst)">{{ pct(stats.mine.worst) }}</b>
          <span>等分 {{ pct(stats.equal.worst) }}</span>
        </div>
        <div>
          <small>下行偏差</small>
          <b>{{ amount(stats.mine.downside) }}</b>
          <span>等分 {{ amount(stats.equal.downside) }}</span>
        </div>
        <div>
          <small>下跌日数</small>
          <b>
            {{ stats.mine.negative }}
            <em>/ {{ stats.mine.count }} 日</em>
          </b>
          <span>等分 {{ stats.equal.negative }} 日</span>
        </div>
      </div>
      <div class="comparison" :class="{ single: !stats }">
        <article>
          <div class="heading between">
            <h3>五股内部比例</h3>
            <button v-if="mode === 'manual'" class="link" @click="reset">
              <RotateCcw />
              重置
            </button>
            <span v-else>{{ mode === 'equal' ? '每只 20%' : '每只 10% 至 30%' }}</span>
          </div>
          <div class="manual" v-if="mode === 'manual'">填入各股票的份数，系统按总份数换算百分比。</div>
          <div class="entry labels" :class="{ edit: mode === 'manual' }">
            <span>候选</span>
            <span v-if="mode === 'manual'">份数</span>
            <span>占比</span>
            <span class="dev">下行偏差</span>
            <span>日均贡献</span>
          </div>
          <div
            class="entry"
            v-for="(stock, i) in data.items"
            :key="stock.symbol"
            :class="{ edit: mode === 'manual' }"
          >
            <div :title="stock.name + ' · ' + stock.symbol">
              <b class="ellipsis">{{ stock.name }}</b>
              <small class="ellipsis">{{ stock.symbol }}</small>
            </div>
            <input
              v-if="mode === 'manual'"
              v-model.number="parts[i]"
              type="number"
              min="0"
              max="100"
              step="any"
              inputmode="decimal"
              :aria-label="stock.symbol + ' 份数'"
              @input="focus = ''"
            />
            <div class="share">
              <b>{{ amount(weights?.[i]) }}</b>
              <div class="track"><i :style="{ width: (weights?.[i] || 0) * 100 + '%' }"></i></div>
            </div>
            <span class="dev">{{ amount(sample.stats.downside?.[i]) }}</span>
            <b v-if="stats" :class="tone(stats.stress[i])">{{ points(stats.stress[i]) }}</b>
            <span v-else>—</span>
          </div>
          <p v-if="!weights" role="alert" class="notice">
            每只填 0 至 100 份，合计至少 0.01 份。允许个别为零。
          </p>
          <p v-else-if="stats" class="explain">
            最差 {{ stats.mine.worstCount }} 日均值，单位为百分点。
            <template v-if="largest">
              拖累最大的是
              <strong>{{ largest.code }}</strong>
              ，日均 {{ points(largest.value) }}。
            </template>
          </p>
        </article>
        <article v-if="stats && selected">
          <div class="heading between">
            <h3>最差的 5% 交易日</h3>
            <span>选日期看同日对照</span>
          </div>
          <div class="strip labels">
            <span>日期</span>
            <span>试算涨跌</span>
            <span>当天等分</span>
          </div>
          <button
            v-for="z in dates"
            :key="z.day"
            class="strip"
            :aria-pressed="selected.day === z.day"
            @click="focus = z.day"
          >
            <span>{{ z.day }}</span>
            <div class="stress">
              <i :style="{ width: (Math.abs(z.value!) / peak) * 100 + '%' }" :class="tone(z.value)"></i>
              <b :class="tone(z.value)">{{ pct(z.value) }}</b>
            </div>
            <span :class="tone(z.equal)">{{ pct(z.equal) }}</span>
          </button>
          <div class="context details">
            <span>{{ selected.day }} 贡献（百分点）</span>
            <div class="chips">
              <span v-for="(x, i) in selected.parts" :key="i">
                {{ data.items[i].symbol }}
                <b :class="tone(x)">{{ points(x!) }}</b>
              </span>
            </div>
          </div>
        </article>
      </div>
      <details v-if="sample.rows.some((r) => r.why)" class="gaps">
        <summary>查看缺口 · {{ sample.rows.length - sample.stats.pairs }} 个交易日</summary>
        <p v-for="r in sample.rows.filter((r) => r.why)" :key="r.day">{{ r.day }}　{{ r.why }}</p>
      </details>
      <details class="about">
        <summary>
          <CircleHelp />
          如何理解这个试算
        </summary>
        <p>
          只用五只股票都能核对的相邻交易日，取复权收盘涨跌，按份额加权。每天重新使用相同的比例，不计费用、整手、现金及买卖限制。缺任一只时整日跳过，自定义为零份也不改变比较日期。
        </p>
        <p>
          下行偏差把上涨记作零，按所有共同日计算涨跌平方均值的平方根。全波动使用日涨跌样本标准差。两种自动分配按相应风险值的倒数分配，单只限制在
          10% 至 30%。
        </p>
        <p>
          最差日期取共同日数的 5%
          向上取整。顶部两组分别取各自最差的日子。下方按试算最差日逐日核对，同日等分可能更好或更差。正的贡献表示缓解当日下跌。自己分配的份额仅在当前试算中使用。
        </p>
        <p>
          今天的候选和比例使用了区间内资料，属于事后诊断。观察名额可能没有模拟额度。这里不能用于推断未来收益或可成交数量。
        </p>
      </details>
    </template>
  </section>
</template>
<style scoped src="./basket-risk.css"></style>
