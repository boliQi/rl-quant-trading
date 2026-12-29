<script setup lang="ts">
import { computed, ref, shallowRef, useId, watch, nextTick } from 'vue'
import { ChevronRight, Grid2X2, X } from '@lucide/vue'
import { num, shortDate } from '../format'
import type { Association, Close, Pair } from '../trends'
import type { Plan } from '../types'
import PriceLine from './PriceLine.vue'

const props = defineProps<{ items: Plan[]; strips: Record<string, Close[]>; association: Association }>()
const title = useId()
const dialog = ref<HTMLDialogElement>()
const opened = ref(false)
const focus = shallowRef<Pair>()
const span = ref(60)
const names = computed(() => new Map(props.items.map((p) => [p.symbol, p.name])))
const rows = computed(() => props.association.pairs)
const highest = computed(() => rows.value.filter((p) => p.rho != null).sort((a, b) => b.rho! - a.rho!)[0])
const related = computed(() => rows.value.filter((p) => p.high).length)
const unknown = computed(() => rows.value.filter((p) => p.rho == null).length)
const chosen = computed(() => focus.value || highest.value || rows.value[0])
const pairs = computed(() =>
  Object.fromEntries(
    rows.value.flatMap((p) => [
      [p.a + '|' + p.b, p],
      [p.b + '|' + p.a, p],
    ]),
  ),
)
function pair(a: string, b: string): Pair | undefined {
  return pairs.value[a + '|' + b]
}
function label(k: string) {
  return names.value.get(k) || k
}
const chart = computed(() => {
  const { a, b } = chosen.value
  const first = props.strips[a] || [],
    second = props.strips[b] || []
  const map = new Map(second)
  const points = first.filter((x) => map.has(x[0])).slice(-span.value - 1)
  return { first: points, second: points.map(([d]) => [d, map.get(d)!] as Close) }
})
const key = computed(() => chosen.value?.a + '|' + chosen.value?.b)
watch(
  () => props.association,
  () => {
    dialog.value?.close()
    focus.value = undefined
  },
)
async function show() {
  focus.value = undefined
  span.value = 60
  opened.value = true
  await nextTick()
  dialog.value?.showModal()
}
function cell(p: Pair) {
  return p.rho == null ? '—' : num(p.rho, 2)
}
function explain(p: Pair) {
  return (
    label(p.a) +
    ' 与 ' +
    label(p.b) +
    '，' +
    (p.rho == null ? '相关性未知' : '相关系数 ' + num(p.rho, 4)) +
    '，共同样本 ' +
    p.days +
    ' 日'
  )
}
</script>
<template>
  <button
    class="link pair-trigger"
    @click="show"
    aria-haspopup="dialog"
    v-if="chosen"
    :title="related ? '有 ' + related + ' 对历史涨跌高度相关' : '查看名单中任意两只股票的历史涨跌相关性'"
  >
    <i v-if="related" aria-hidden="true"></i>
    候选联动
    <ChevronRight />
  </button>
  <Teleport to="body">
    <dialog
      class="pair-dialog"
      ref="dialog"
      :aria-labelledby="title"
      v-if="opened && chosen"
      @close="opened = false"
      @click.self="dialog?.close()"
    >
      <div class="pair-sheet">
        <header class="between">
          <div>
            <h2 :id="title" class="title-icon">
              <Grid2X2 />
              候选联动
            </h2>
            <p>{{ items[0].asOf }} · {{ items[0].horizon }} 日计划 · 含零股观察</p>
          </div>
          <button class="close-button" aria-label="关闭候选联动" @click="dialog?.close()"><X /></button>
        </header>
        <div class="reading">
          <strong v-if="rows.length > unknown" :class="{ warning: related }">
            {{ related }} / {{ rows.length - unknown }} 对高度相关
          </strong>
          <strong v-else>联动暂无法判断</strong>
          <span v-if="highest">
            最高为 {{ label(highest.a) }} 与 {{ label(highest.b) }}，相关系数 {{ num(highest.rho, 3) }}。
          </span>
          <span v-if="unknown">有 {{ unknown }} 对数据不足。</span>
          数值越接近 1，过去每日涨跌越同步。点选方格对比两只股票。
        </div>
        <div class="pair-main">
          <section class="heat">
            <h3>
              日收益相关系数
              <small>近 {{ association.sessions }} 个交易日</small>
            </h3>
            <table aria-label="候选股相关系数">
              <thead>
                <tr>
                  <th scope="col">候选股票</th>
                  <th v-for="(item, i) in items" :key="item.symbol" :title="item.name" scope="col">
                    {{ i + 1 }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, i) in items" :key="item.symbol">
                  <th scope="row">
                    <span :title="item.name">
                      <b>{{ i + 1 }}</b>
                      {{ item.name }}
                    </span>
                    <small>{{ item.symbol }}</small>
                  </th>
                  <td v-for="(other, j) in items" :key="other.symbol">
                    <span v-if="i === j" aria-hidden="true">·</span>
                    <template v-else>
                      <button
                        v-for="p in [pair(item.symbol, other.symbol)].filter((x): x is Pair => !!x)"
                        :key="p.a + '|' + p.b"
                        :title="explain(p)"
                        :aria-label="explain(p)"
                        :aria-pressed="p.a === chosen.a && p.b === chosen.b"
                        :tabindex="i > j ? 0 : -1"
                        :class="{ high: p.high, negative: p.rho != null && p.rho < 0, unseen: p.rho == null }"
                        :style="{ '--tint': 6 + Math.abs(p.rho || 0) * 31 + '%' }"
                        @click="focus = p"
                      >
                        {{ cell(p) }}
                      </button>
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
            <div class="key">
              <span>负相关</span>
              <i></i>
              <span>正相关</span>
              <b>≥ {{ num(association.threshold, 2) }} 高相关</b>
            </div>
          </section>
          <section class="overlay-price">
            <header class="between wrap">
              <h3>共同收盘日涨跌</h3>
              <div class="tabs" role="group" aria-label="联动图范围">
                <button
                  v-for="n in [20, 60, 120]"
                  :key="n"
                  :class="{ on: span === n }"
                  :aria-pressed="span === n"
                  @click="span = n"
                >
                  {{ n }}日
                </button>
              </div>
            </header>
            <div class="match" aria-live="polite">
              <strong>{{ label(chosen.a) }} · {{ label(chosen.b) }}</strong>
              <small>
                {{ chosen.days }} 对日收益 ·
                {{ chosen.rho == null ? '数据不足' : '相关系数 ' + num(chosen.rho, 3) }}
              </small>
            </div>
            <template v-if="chart.first.length > 1">
              <PriceLine
                :key="key"
                :primary-name="chosen.a"
                :index-name="chosen.b"
                :m="items[0].market"
                :days="span"
                :values="chart.first"
                :benchmark="chart.second"
              />
              <p>
                图中按 {{ chart.first.length }} 个共同收盘日对齐，基准日为
                {{ shortDate(chart.first[0][0]) }}。切换图表范围不改变表中相关性的计算周期。
              </p>
            </template>
            <p v-else>这两只候选的共同收盘价不足，暂时无法画图。</p>
          </section>
        </div>
        <p class="fine">
          每对候选独立计算。仅统计双方在连续两个交易日都有复权收盘价的日期，少于
          {{ association.minimum }}
          对日收益或收益无变化时显示「—」。这里只衡量过去的联动，不代表之后的表现，也不按个人持仓或模拟股数加权。
        </p>
      </div>
    </dialog>
  </Teleport>
</template>
<style scoped>
.pair-trigger {
  white-space: nowrap;
}
.pair-trigger i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--gold);
}
.pair-dialog {
  border: 1px solid var(--edge);
  padding: 0;
  color: var(--text);
  background: var(--surface);
  width: min(990px, 96vw);
  max-width: 96vw;
  max-height: 93dvh;
  border-radius: 17px;
  box-shadow: 0 25px 85px #0622353b;
  overscroll-behavior: contain;
  margin: auto;
}
.pair-dialog::backdrop {
  background: #071c31a1;
  backdrop-filter: blur(2px);
}
.pair-sheet {
  padding: 22px 26px;
  font-size: 13px;
}
.pair-sheet > header {
  position: sticky;
  top: 0;
  z-index: 3;
  background: var(--surface);
  padding-block: 8px;
  margin-top: -8px;
}
.close-button {
  display: grid;
  place-items: center;
  border-radius: 50%;
  width: 34px;
  height: 34px;
  color: var(--sub);
  background: var(--flat);
  flex-shrink: 0;
}
.close-button:hover {
  background: var(--hover);
}
.close-button svg {
  width: 18px;
}
.pair-sheet p,
.pair-sheet small {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.7;
}
.pair-sheet p {
  margin: 4px 0 0;
}
.reading {
  background: var(--flat);
  padding: 11px 14px;
  border-radius: 8px;
  color: var(--sub);
  margin: 17px 0 20px;
  line-height: 1.7;
}
.reading strong {
  color: var(--brand);
  margin-right: 8px;
}
.reading .warning {
  color: var(--gold);
}
.pair-main {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr);
  gap: 26px;
}
.pair-main h3 {
  font-size: 14px;
  font-weight: 630;
  margin: 0;
  line-height: 32px;
}
.pair-main h3 small {
  font-weight: 400;
  padding-left: 8px;
}
.pair-main section {
  min-width: 0;
}
.heat table {
  margin-top: 9px;
  width: 100%;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 3px;
}
.heat td,
.heat th {
  text-align: center;
  padding: 0;
  color: var(--sub);
  border: 0;
  overflow: hidden;
}
.heat th {
  font-size: 12px;
  font-weight: 500;
  background: none;
  text-align: center;
}
.heat td span {
  font-size: 19px;
  color: var(--muted);
}
.heat th:first-child {
  width: 32%;
  text-align: left;
}
.heat th b {
  margin-right: 6px;
  color: var(--muted);
  font-weight: 500;
}
.heat th span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text);
}
.heat th small {
  display: block;
  font-size: 11px;
  color: var(--sub);
  padding-left: 14px;
}
.heat td button {
  display: block;
  width: 100%;
  font-size: 13px;
  border-radius: 5px;
  min-height: 43px;
  font-weight: 580;
  --heat: var(--brand);
  background: color-mix(in srgb, var(--heat) var(--tint), var(--flat));
  color: var(--text);
  font-variant-numeric: tabular-nums;
  padding: 0;
  box-sizing: border-box;
}
.heat .negative {
  --heat: var(--blue);
}
.heat .high {
  --heat: var(--gold);
}
.heat .unseen {
  background: var(--flat);
  color: var(--muted);
}
.heat button[aria-pressed='true'],
.heat button:hover,
.heat button:focus-visible {
  box-shadow: inset 0 0 0 2px var(--heat);
}
.key {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sub);
  font-size: 11px;
  margin: 13px 0;
}
.key i {
  flex: 1;
  max-width: 80px;
  height: 7px;
  border-radius: 5px;
  background: linear-gradient(90deg, var(--blue), var(--flat), var(--brand));
}
.key b {
  color: var(--gold);
  font-weight: 570;
  margin-left: auto;
}
.overlay-price {
  display: flex;
  flex-direction: column;
}
.overlay-price .tabs button {
  font-size: 12px;
  padding-inline: 10px;
  min-height: 28px;
}
.match {
  padding: 17px 0 12px;
}
.match strong {
  display: block;
  margin-bottom: 2px;
  overflow-wrap: anywhere;
}
.overlay-price :deep(.mini-chart) {
  min-height: 166px;
}
.overlay-price :deep(.line-area) {
  min-height: 135px;
}
.overlay-price :deep(.legend) {
  gap: 2px 6px;
}
.pair-sheet .fine {
  padding-top: 13px;
  border-top: 1px solid var(--line);
  margin-top: 20px;
}
@media (max-width: 835px) {
  .pair-main {
    grid-template-columns: minmax(0, 1fr);
    gap: 13px;
  }
  .pair-dialog {
    width: min(540px, 96vw);
  }
  .pair-sheet {
    padding: 15px;
  }
  .pair-main h3 {
    font-size: 13px;
  }
  .pair-sheet h2 {
    font-size: 16px;
  }
  .reading {
    font-size: 12px;
    margin: 12px 0;
    padding: 9px;
  }
  .heat td button {
    font-size: clamp(10px, 3vw, 12px);
    min-height: 38px;
  }
  .heat th:first-child {
    width: 30%;
  }
  .heat th small {
    font-size: 10px;
    padding-left: 0;
  }
  .heat th {
    font-size: 11px;
  }
  .heat table {
    border-spacing: 2px;
  }
  .match {
    padding-block: 10px;
  }
  .overlay-price .tabs button {
    font-size: 11px;
    padding-inline: 7px;
  }
}
</style>
