<script setup lang="ts">
import { computed, ref } from 'vue'
import { Scale, ChevronDown } from '@lucide/vue'
import { num, pct } from '../format'
import { titles, type Validation } from '../rateValidation'

const props = defineProps<{ report: Validation; h: number; lag: number; title: string; indicator: string }>()
const offsetMode = ref(false)
const years = computed(() => props.report.years.slice().reverse())
const newest = computed(() => years.value[0])
const pool = computed(() => (offsetMode.value ? props.report.phases : props.report.years))
const primary = computed(() => props.report.scores.find((v) => v.name === 'plus'))
const delayed = computed(() => props.report.scores.find((v) => v.name === 'delayed'))
const prior = computed(() => props.report.scores.find((v) => v.name === 'prior'))
const count = (v: number) => num(v, 0)
const sign = (v: number) => (v > 0 ? 'better' : v < 0 ? 'worse' : '')
const change = (v: number) => num(v, 6, true)
const effect = (v: number) => (v > 0 ? '误差降低' : v < 0 ? '误差增加' : '误差不变')
const maximum = computed(() =>
  Math.max(1e-9, ...pool.value.flatMap((z) => [Math.abs(z.plus), Math.abs(z.delayed)])),
)
const bars = (n: number) => ({
  width: (Math.abs(n) / maximum.value) * 49.5 + '%',
  [n >= 0 ? 'left' : 'right']: '50%',
})
const wins = (key: 'plus' | 'delayed') => pool.value.filter((y) => y[key] > 0).length
const description = computed(() => {
  const a = primary.value,
    b = delayed.value,
    c = prior.value
  if (!a || !b || !c) return ''
  if (props.report.phases.length < props.h) return '部分起点的检验窗口不足，暂不判断稳定性。'
  if (a.change === 0 && b.change === 0) return '两种资料延迟下的误差均与价格模型相同。'
  if (a.change <= 0 && b.change <= 0) return '两种资料延迟下，加入指标均未降低价格模型的误差。'
  if (a.change <= 0 || b.change <= 0) return '改变资料延迟后，误差改善没有保持。'
  return Math.max(a.brier, b.brier) < c.brier
    ? '两种资料延迟下，误差都低于价格模型和历史上涨频率。'
    : '两种资料延迟下，误差都低于价格模型，仍需对照历史上涨频率。'
})
</script>

<template>
  <section class="walk" aria-label="宏观指标滚动验证">
    <div class="between wrap">
      <h3 class="title-icon">
        <Scale />
        {{ title }} · {{ h }} 日方向判断
      </h3>
      <small v-if="report.tested" class="dates">
        <span>首次检验 {{ report.first }}</span>
        <span>末次收盘 {{ report.end }}</span>
      </small>
    </div>
    <div v-if="!report.tested" class="hint caution">
      <div>
        <b>暂无满足训练条件的完整检验期</b>
        <p>
          可对齐 {{ count(report.common) }} 个窗口。至少需 {{ report.minYears }} 个历史年份、{{
            count(report.minTrain)
          }}
          个已结束窗口，再用下一年做检验。可换用历史更长的指数或指标。
        </p>
      </div>
    </div>
    <template v-else-if="primary && delayed">
      <div class="walk-top">
        <div>
          <small>共同检验窗口</small>
          <strong>{{ count(report.tested) }}</strong>
          <span>{{ years.length }} 个年份 · 上涨占 {{ pct(report.positive, 1, false, false) }}</span>
        </div>
        <div :class="sign(primary.change)">
          <small>加入指标 · {{ effect(primary.change) }}</small>
          <strong>{{ num(Math.abs(primary.change), 6) }}</strong>
          <span>读数至少延后 {{ lag }} 天</span>
        </div>
        <div :class="sign(delayed.change)">
          <small>延后复核 · {{ effect(delayed.change) }}</small>
          <strong>{{ num(Math.abs(delayed.change), 6) }}</strong>
          <span>读数至少延后 {{ report.delay }} 天</span>
        </div>
        <div>
          <small>误差下降的起点 · {{ lag }} 天</small>
          <strong v-if="report.phases.length">
            {{ report.phases.filter((z) => z.plus > 0).length }} / {{ report.phases.length }}
          </strong>
          <strong v-else>样本不足</strong>
          <span>全部 {{ h }} 个偏移 · 每组至少 {{ report.minPhase }} 窗</span>
        </div>
      </div>
      <p class="interpret">
        <b>{{ indicator }}</b>
        　{{ description }}
        <span>仅供历史核对，不调整计划。</span>
      </p>
      <div class="table-scroll">
        <table aria-label="方向模型误差">
          <thead>
            <tr>
              <th>判断依据</th>
              <th>方向误差 ↓</th>
              <th>相对价格模型的减少量</th>
              <th>方向命中率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in report.scores" :key="r.name">
              <td>
                {{ titles[r.name] }}
                {{
                  r.name === 'plus'
                    ? '· ' + lag + ' 天'
                    : r.name === 'delayed'
                      ? '· ' + report.delay + ' 天'
                      : ''
                }}
              </td>
              <td>{{ num(r.brier, 6) }}</td>
              <td :class="sign(r.change)">{{ r.name === 'price' ? '基准' : change(r.change) }}</td>
              <td>{{ pct(r.accuracy, 2, false, false) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        方向误差采用 Brier
        分数，越小越好。用价格模型的误差减去对照误差，正值表示改善。四组都只用相同日期。误差变化不是收益率。
      </p>
      <div class="between wrap compare-heading">
        <h3>误差变化分布</h3>
        <div class="segment compact" role="group" aria-label="验证拆分方式">
          <button :aria-pressed="!offsetMode" :class="{ on: !offsetMode }" @click="offsetMode = false">
            按年份
          </button>
          <button :aria-pressed="offsetMode" :class="{ on: offsetMode }" @click="offsetMode = true">
            按起点
          </button>
        </div>
      </div>
      <p v-if="pool.length">
        延后 {{ lag }} 天有 {{ wins('plus') }} / {{ pool.length }}
        {{ offsetMode ? '个起点' : '年' }}改善，延后 {{ report.delay }} 天有 {{ wins('delayed') }} /
        {{ pool.length }} {{ offsetMode ? '个起点' : '年' }}改善。条形上排为 {{ lag }} 天，下排为
        {{ report.delay }} 天。
      </p>
      <div v-if="pool.length" class="table-scroll bytime" tabindex="0" aria-label="滚动验证各期结果">
        <table :aria-label="offsetMode ? '按起点的检验结果' : '按年份的检验结果'">
          <thead>
            <tr>
              <th>{{ offsetMode ? '偏移交易日' : '检验年份' }}</th>
              <th v-if="!offsetMode">训练结算至</th>
              <th v-if="!offsetMode">训练窗口</th>
              <th>检验窗口</th>
              <th v-if="!offsetMode">价格误差</th>
              <th>{{ lag }} 天减少量</th>
              <th>{{ report.delay }} 天减少量</th>
              <th class="strip">变差　·　改善</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="entry in offsetMode ? report.phases : years"
              :key="'year' in entry ? entry.year : entry.offset"
            >
              <td>{{ 'year' in entry ? entry.year : entry.offset }}</td>
              <template v-if="'year' in entry">
                <td>{{ entry.through }}</td>
                <td>{{ count(entry.train) }}</td>
              </template>
              <td>{{ count(entry.count) }}</td>
              <td v-if="'year' in entry">{{ num(entry.loss[1], 6) }}</td>
              <td :class="sign(entry.plus)">{{ change(entry.plus) }}</td>
              <td :class="sign(entry.delayed)">{{ change(entry.delayed) }}</td>
              <td class="strip">
                <div aria-hidden="true" class="lanes">
                  <i :class="sign(entry.plus)" :style="bars(entry.plus)" />
                  <i :class="sign(entry.delayed)" :style="bars(entry.delayed)" />
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="worse">所选区间过短，没有达到每组 {{ report.minPhase }} 个窗口的起点。</p>
      <p v-if="!offsetMode && newest">
        年份按对齐日归属，最后一年可能不足一年。{{ newest.year }} 年使用 {{ newest.from }} 起、截至
        {{ newest.through }} 已结算的 {{ count(newest.train) }} 个训练窗口。
      </p>
      <p v-else>
        从首次检验日按指数交易日顺序确定偏移，每 {{ h }} 个交易日取一次。不同起点共享行情，不能视为独立试验。
      </p>
    </template>
    <details>
      <summary>
        样本筛选与检验方法
        <ChevronDown />
      </summary>
      <p>
        分组观察完整窗口 {{ count(report.original) }} 个。再要求价格历史和两种延迟下的读数都完整，余
        {{ count(report.common) }} 个。其中历史训练不足
        {{ count(report.common - report.tested) }} 个，实际检验
        {{ count(report.tested) }} 个。起始年份只限制检验日期，训练可以使用此前已结束的数据。
      </p>
      <p>
        每年初只训练一次，最多回看 {{ report.yearsBack }} 年，至少覆盖 {{ report.minYears }} 个历史年份、{{
          count(report.minTrain)
        }}
        个已经结束的窗口。价格模型用 5、20、63 日对数涨跌、20 日波动和相对
        {{ report.history + 1 }} 次收盘最高点的距离。两个对照分别加入滞后 {{ lag }} 或
        {{ report.delay }} 个自然日的指标分组。
      </p>
      <p>
        历史上涨频率直接取训练期平均。其余模型为带惩罚的线性概率模型，训练期标准化后限定在正负 5
        个标准差，岭惩罚系数为样本数乘 {{ report.penalty }}。用下一次收盘到再过
        {{ h }} 个交易日是否上涨作为结果，上涨取 1，平或跌取 0。估计值限于 0 到 1，超过 0.5 记为判断上涨。
      </p>
      <p>
        所有检验窗口等权，统计估计值与实际结果之差的平方均值。窗口重叠，历史读数可能修订。比较很多指标会产生偶然的好结果，不能按单次排名选策略。
      </p>
    </details>
  </section>
</template>
<style scoped>
.walk,
.walk-top > div {
  min-width: 0;
}
.walk {
  font-size: 13px;
}
.walk .between {
  gap: 10px;
}
.walk-top {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 14px 0;
}
.walk-top > div {
  display: grid;
  align-content: start;
  gap: 7px;
  border: 1px solid var(--line);
  background: var(--flat);
  border-radius: 10px;
  padding: 14px;
}
.walk-top strong {
  color: inherit;
  font-size: 20px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.2px;
}
.walk-top span,
small,
.walk p {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.7;
}
.walk p {
  margin: 8px 0 0;
}
.walk p.interpret {
  color: var(--text);
  margin: 12px 0 8px;
  overflow-wrap: anywhere;
  font-size: 13px;
}
.walk p.interpret span {
  color: var(--sub);
}
.walk .hint {
  margin-top: 12px;
}
.dates {
  display: flex;
  flex-wrap: wrap;
  gap: 0 15px;
}
.dates span {
  white-space: nowrap;
}
.walk .better {
  color: var(--brand);
}
.walk .worse {
  color: var(--gold);
}
.walk td,
.walk th {
  white-space: nowrap;
}
.walk td {
  padding-block: 10px;
}
.walk .strip {
  width: 18%;
  min-width: 128px;
  text-align: center;
}
.lanes {
  height: 17px;
  position: relative;
  width: 100%;
}
.lanes::before {
  content: '';
  position: absolute;
  left: 50%;
  top: -2px;
  bottom: -2px;
  width: 1px;
  background: var(--line);
}
.lanes i {
  display: block;
  position: absolute;
  top: 1px;
  height: 6px;
  border-radius: 2px;
  background: currentColor;
}
.lanes i + i {
  top: 10px;
  opacity: 0.6;
}
.bytime {
  max-height: 336px;
  overflow: auto;
  scrollbar-width: thin;
  margin-top: 10px;
}
.bytime th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--flat);
}
.compare-heading {
  margin-top: 22px;
}
.walk details {
  margin-top: 15px;
  border-block-start: 1px solid var(--line);
  padding-top: 12px;
}
.walk summary {
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  color: var(--brand);
  gap: 6px;
}
.walk summary .lucide {
  width: 14px;
  height: 14px;
}
.walk details[open] .lucide {
  transform: rotate(180deg);
}
@container (max-width:860px) {
  .walk-top {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width:410px) {
  .walk-top {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
  .walk-top > div {
    padding: 9px 11px;
    gap: 4px;
  }
  .walk-top strong {
    font-size: 17px;
  }
}
</style>
