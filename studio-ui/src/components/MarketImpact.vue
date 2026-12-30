<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ArrowDownToLine, ChevronDown, ChevronUp, Info, List } from '@lucide/vue'
import { axis, colors, themeChart } from '../charts'
import { csv } from '../data'
import { num, pct, shortDate, tone as changeColor, labels } from '../format'
import type { SessionData } from '../sessionMoves'
import { attribution, exportImpact, windows, type Window } from '../marketImpact'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{ data: SessionData }>()
const symbol = defineModel<string>('symbol', { required: true })
const n = defineModel<Window>('days', { required: true })
const plot = ref<HTMLElement>(),
  choices = ref<HTMLElement>()
function scrollOnSmall(target?: HTMLElement) {
  if (!target || !window.matchMedia('(max-width: 910px)').matches) return
  target.scrollIntoView({ block: 'start' })
}
async function choose(value: string) {
  symbol.value = value
  await nextTick()
  scrollOnSmall(plot.value)
}
function back() {
  choices.value?.querySelector<HTMLButtonElement>('button[aria-pressed=true]')?.focus({ preventScroll: true })
  scrollOnSmall(choices.value)
}
const rows = computed(() => props.data.items.map((item) => attribution(props.data, item, n.value)))
const chosen = computed(() => rows.value.find((x) => x.item.symbol === symbol.value) || rows.value[0])
const metric = (x?: number | null) => (x == null ? '—' : num(100 * x, 2, true))
const volume = (x?: number) => (x == null ? '—' : pct(x, 2, false, false))
const tone = (x?: number | null) => changeColor(x != null && Math.abs(x) >= 0.00005 ? x : 0)
const showPct = (x: number) => pct(x, 2)
const options = computed(() => {
  const v = chosen.value
  const theme = themeChart(),
    palette = colors()
  const lines = [
    ['stock', '个股', palette.brand],
    ['estimate', '按大盘估计', palette.blue],
    ['market', props.data.index.name, palette.index],
  ] as const
  return {
    ...theme,
    tooltip: { ...theme.tooltip, valueFormatter: (v: unknown) => (typeof v === 'number' ? showPct(v) : '—') },
    grid: { left: 8, right: 15, top: 14, bottom: 8, outerBoundsMode: 'same' },
    xAxis: {
      ...axis(),
      type: 'category',
      boundaryGap: false,
      data: v.days,
      splitLine: { show: false },
      axisLabel: { ...axis().axisLabel, formatter: (label: string) => shortDate(label), showMaxLabel: true },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { ...axis().axisLabel, formatter: (value: number) => pct(value, 1, false, false) },
    },
    series: lines.map(([key, name, color]) => ({
      type: 'line',
      name,
      data: [0, ...v.history.map((z) => z.total?.[key] ?? null)],
      connectNulls: false,
      showSymbol: !v.full || n.value === 5,
      symbol: 'circle',
      symbolSize: 4,
      lineStyle: {
        color,
        width: key === 'stock' ? 2.4 : key === 'estimate' ? 2 : 1.3,
        type: key === 'market' ? 'dashed' : 'solid',
      },
      itemStyle: { color },
      smooth: false,
    })),
  }
})
function download() {
  const table = exportImpact(props.data, rows.value, n.value)
  csv(
    ['大盘影响', labels[props.data.market], props.data.asOf, n.value + '日'].join('-'),
    table.columns,
    table.rows,
  )
}
</script>
<template>
  <div class="impact">
    <div class="between options">
      <div role="group" aria-label="大盘影响区间" class="ranges">
        <button v-for="k in windows" :key="k" @click="n = k" :aria-pressed="n === k">{{ k }} 日</button>
      </div>
      <button class="btn" @click="download">
        <ArrowDownToLine />
        导出对照
      </button>
    </div>
    <div class="split" :class="{ single: rows.length === 1 }">
      <div class="box choices" ref="choices" v-if="rows.length > 1">
        <div class="heading between">
          <h3>候选股对照</h3>
          <small>近 {{ n }} 个交易日</small>
        </div>
        <div class="choices-grid columns">
          <span>股票</span>
          <span>区间涨跌</span>
          <span>大盘估计</span>
          <span>相差</span>
        </div>
        <button
          class="choices-grid choice"
          v-for="row in rows"
          :key="row.item.symbol"
          @click="choose(row.item.symbol)"
          :aria-pressed="chosen.item.symbol === row.item.symbol"
        >
          <span>
            <b class="ellipsis" :title="row.item.name">{{ row.item.name }}</b>
            <small>
              {{ row.item.symbol }}
              <em v-if="!row.full">· {{ row.matched }}/{{ n }}</em>
            </small>
          </span>
          <b :class="tone(row.total?.stock)">{{ pct(row.total?.stock) }}</b>
          <b :class="tone(row.total?.estimate)">{{ pct(row.total?.estimate) }}</b>
          <b :class="tone(row.total?.gap)">{{ metric(row.total?.gap) }}</b>
        </button>
        <p>
          相差用未舍入数值计算，按百分点显示。点选股票查看轨迹。仅统计两边都有数据的日期，不足九成时留空。
        </p>
      </div>
      <div class="box plot" ref="plot">
        <div class="heading between">
          <h3 class="ellipsis" :title="chosen.item.name">
            {{ chosen.item.name }}
            <small>{{ chosen.item.symbol }}</small>
          </h3>
          <span>{{ chosen.days[0] }} 至 {{ data.asOf }}</span>
          <button v-if="rows.length > 1" class="back" @click="back">
            <ChevronUp />
            返回候选
          </button>
        </div>
        <div class="sums">
          <div>
            个股涨跌
            <strong :class="tone(chosen.total?.stock)">{{ pct(chosen.total?.stock) }}</strong>
          </div>
          <div>
            按大盘估计
            <strong :class="tone(chosen.total?.estimate)">{{ pct(chosen.total?.estimate) }}</strong>
          </div>
          <div>
            相差 · 百分点
            <strong :class="tone(chosen.total?.gap)">{{ metric(chosen.total?.gap) }}</strong>
          </div>
        </div>
        <template v-if="chosen.total">
          <ul class="legend">
            <li :style="{ '--mark': colors().brand }">个股</li>
            <li :style="{ '--mark': colors().blue }">按大盘估计</li>
            <li :style="{ '--mark': colors().index }">
              {{ data.index.name }} {{ pct(chosen.total.market) }}
            </li>
          </ul>
          <ChartFrame
            class="chart"
            :options="options"
            :label="chosen.item.name + ' 与大盘估计累计涨跌对比'"
          />
        </template>
        <div class="empty" role="status" v-else>
          <Info />
          {{ chosen.reason }}
        </div>
        <p class="note" :class="{ warn: !chosen.full }">
          {{ chosen.matched }} / {{ n }} 日可比
          <span v-if="!chosen.full">，仅累计共同有效日，缺值日期一并跳过</span>
          。
          <template v-if="chosen.total && chosen.fit">
            近 126 日里，大盘可解释个股日涨跌方差的
            <b>{{ volume(chosen.fit.explained) }}</b>
            。相差还包含行业等因素，不能当作未来收益。
          </template>
        </p>
      </div>
    </div>
    <div class="estimates">
      <div>
        <span>大盘敏感度 β</span>
        <b>{{ num(chosen.fit?.beta, 2) }}</b>
        <small>近 126 日中可比 {{ chosen.pairs ?? '—' }} 日</small>
      </div>
      <div>
        <span>拟合优度 R²</span>
        <b>{{ volume(chosen.fit?.explained) }}</b>
        <small>大盘解释的波动比例</small>
      </div>
      <div>
        <span>个股日波动</span>
        <b>{{ volume(chosen.fit?.stockVol) }}</b>
        <small>共同日期的日标准差</small>
      </div>
      <div>
        <span>扣除大盘后</span>
        <b>{{ volume(chosen.fit?.residualVol) }}</b>
        <small>仍含行业和个股影响</small>
      </div>
    </div>
    <details class="daily">
      <summary>
        <List />
        逐日对照 · {{ chosen.item.symbol }} · {{ chosen.history.length }} 日
        <ChevronDown />
      </summary>
      <p>按收盘日倒序。累计相差以百分点表示，跳过个股或指数缺值的日期。导出对照可查看全部候选和前值日期。</p>
      <div
        class="table"
        tabindex="0"
        :key="chosen.item.symbol + n"
        role="region"
        aria-label="按日核对个股和指数"
      >
        <table>
          <thead>
            <tr>
              <th scope="col">收盘日</th>
              <th scope="col">个股当日</th>
              <th scope="col">指数当日</th>
              <th scope="col">累计相差</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in [...chosen.history].reverse()" :key="x.day">
              <th scope="row">{{ x.day }}</th>
              <td :class="tone(x.equity)">{{ pct(x.equity) }}</td>
              <td :class="tone(x.index)">{{ pct(x.index) }}</td>
              <td v-if="x.equity === null || x.index === null" class="issue">{{ x.warning }}</td>
              <td v-else :class="tone(x.total?.gap)">{{ metric(x.total?.gap) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
    <details>
      <summary>
        <Info />
        怎么看大盘影响
        <ChevronDown />
      </summary>
      <p>
        取 {{ data.index.name }} 的价格指数和个股复权收盘价。在最近 126
        个交易日中，只用前后两日都有有效行情的配对，至少 105 对。两边每日对数涨跌的回归斜率是 β。β 为 1
        表示过去个股平均随大盘同幅变化，负值表示方向相反。
      </p>
      <p>
        大盘估计等于指数累计对数涨跌乘 β 后取指数再减 1。把个股实际涨跌减去大盘估计得到百分点差。比如个股涨
        3%，估计涨 2%，相差 1 个百分点。R² 越高，过去个股涨跌中与指数共同变化的比例越大。
      </p>
      <p>
        每个区间都使用截至
        {{ data.asOf }}
        估计的同一斜率，图中较早日期也用了之后的信息。这里没有模拟买卖、费用或未来收益。不同股票的有效日期可能不同，个股和基准同日缺失时会在逐日对照中分别记录原因。
      </p>
    </details>
  </div>
</template>
<style scoped src="./market-impact.css"></style>
