<script setup lang="ts">
import { computed, ref } from 'vue'
import { CalendarRange, CircleHelp } from '@lucide/vue'
import { names, num, pct } from '../format'
import type { Study, Method } from '../types'

const props = defineProps<{ study: Study }>()
const band = ref<'open' | 'range'>('open')
const segment = ref<'validationTiming' | 'timing'>('timing')
const periods = computed(() => props.study[segment.value])
const rows = computed(() => {
  const keys: Method[] = ['rule', 'momentum', 'rolling', 'blend']
  return keys
    .filter((key) => periods.value?.[key])
    .map((key) => ({
      id: key,
      ...periods.value![key]![band.value],
    }))
})
const sample = computed(() => rows.value.find((row) => row.id === props.study.selected) ?? rows.value[0])
const span = computed(() =>
  sample.value?.minPeriods === sample.value?.maxPeriods
    ? String(sample.value?.minPeriods)
    : sample.value?.minPeriods + '–' + sample.value?.maxPeriods,
)
</script>
<template>
  <section class="card offset-panel">
    <header class="card-heading wrap">
      <h2>
        <CalendarRange />
        起始日敏感性
      </h2>
      <div class="rows wrap">
        <div class="segment compact">
          <button :class="{ on: segment === 'validationTiming' }" @click="segment = 'validationTiming'">
            2024 选型段
          </button>
          <button :class="{ on: segment === 'timing' }" @click="segment = 'timing'">2025 起检验段</button>
        </div>
        <div class="segment compact">
          <button :class="{ on: band === 'open' }" @click="band = 'open'">次日开盘</button>
          <button :class="{ on: band === 'range' }" @click="band = 'range'">仅区间内</button>
        </div>
      </div>
    </header>
    <template v-if="sample">
      <div class="intro">
        <b>{{ sample.count }} 组起始日</b>
        · 每组
        {{ span }} 期。将首个信号日依次平移，每组内部持有期不重叠。不同组共用大量行情，不能当作独立样本。
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>排序方法</th>
              <th>累计中位数</th>
              <th>第 10 到 90 百分位</th>
              <th>基准中位数</th>
              <th>成交比例</th>
              <th>加压中位数</th>
              <th>加压盈利组</th>
              <th>加压胜基准组</th>
              <th title="额外成本后，每组单期平均超额收益的第 25 百分位">保守超额 / 期</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id" :class="{ chosen: study.selected === row.id }">
              <td>
                {{ names[row.id] }}
                <small v-if="study.selected === row.id" class="pill positive">采用</small>
              </td>
              <td>{{ pct(row.median) }}</td>
              <td>{{ pct(row.lo, 1) }} 至 {{ pct(row.hi, 1) }}</td>
              <td>{{ pct(row.medianIndex) }}</td>
              <td>{{ pct(row.fill, 1, false, false) }}</td>
              <td>{{ pct(row.medianStressed) }}</td>
              <td>
                <span :class="{ warn: row.positiveStressed <= 0.5 }">
                  {{ num(row.positiveStressed * row.count, 0) }} / {{ row.count }}
                </span>
              </td>
              <td>{{ num(row.stressedBeating * row.count, 0) }} / {{ row.count }}</td>
              <td>{{ pct(row.lowerQuartile, 3) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="card-foot">
        <CircleHelp />
        <span>
          <template v-if="band === 'range'">
            额外按前收盘和波动率筛选次日开盘价，未触发的名额留现金，基准按同等比例参与。确认开盘价后未必能以该价成交。
          </template>
          <template v-else>
            加压情景每期额外收取 {{ study.stressBps }} bp。保守超额取各组单期平均加压超额收益的第 25 百分位。
          </template>
          {{
            segment === 'validationTiming' && band === 'open'
              ? '只在本段按保守超额选型，平手比较中位数。'
              : '此处仅作复核，不根据表现改换方法。'
          }}
        </span>
      </div>
    </template>
    <div v-else class="empty">这一时段没有足够的可用历史。</div>
  </section>
</template>
<style scoped>
.intro {
  font-size: 13px;
  line-height: 1.7;
  color: var(--sub);
  padding: 0 22px 15px;
}
.intro b {
  color: var(--text);
  font-weight: 600;
}
.chosen td {
  font-weight: 570;
  color: var(--brand);
  background: var(--brand-faint);
}
.chosen .pill {
  margin-left: 5px;
}
</style>
