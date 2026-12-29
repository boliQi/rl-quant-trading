<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download } from '@lucide/vue'
import { pct, num } from '../format'
import { bound, estimators, type Estimator, type Pool } from '../outcomeStudy'

const props = defineProps<{ pool: Pool; archive: boolean; disabled: boolean }>()
defineEmits<{ download: [] }>()
const estimator = ref<Estimator>('joint')
const model = computed(() => props.pool.estimates[estimator.value])
const share = (x?: number | null) => pct(x, 2, false, false)
const bar = (x: number | null) => (x == null ? '0' : String(x * 100)) + '%'
</script>
<template>
  <section class="card analysis-card calibration">
    <header class="between wrap">
      <div>
        <h3>全池概率校验</h3>
        <p>两种选股方法共用以下预测。按观察日等权，扣费后为正且跑赢价格指数才算达标。</p>
      </div>
      <button class="btn" :disabled="disabled" @click="$emit('download')">
        <Download />
        导出分档
      </button>
    </header>
    <div class="calibration-grid">
      <div>
        <div class="estimators" role="group" aria-label="概率检验模型">
          <button
            v-for="(label, k) in estimators"
            :key="k"
            :aria-pressed="estimator === k"
            @click="estimator = k"
          >
            {{ label }}
          </button>
        </div>
        <dl class="calibration-metrics">
          <div>
            <dt>实际达标</dt>
            <dd>{{ share(pool.rate) }}</dd>
          </div>
          <div>
            <dt>平均预测</dt>
            <dd>{{ share(model.mean) }}</dd>
          </div>
          <div>
            <dt>分档偏差</dt>
            <dd>{{ share(model.error) }}</dd>
          </div>
        </dl>
        <div class="loss-table">
          <div>
            <span>误差越低越好</span>
            <span>均方误差</span>
            <span>对数损失</span>
          </div>
          <div v-for="(label, k) in estimators" :key="k" :class="{ chosen: k === estimator }">
            <span>{{ label }}</span>
            <b>{{ num(pool.estimates[k].brier, 5) }}</b>
            <b>{{ num(pool.estimates[k].logLoss, 5) }}</b>
          </div>
        </div>
        <p v-if="estimator !== 'base'">
          相比训练均值，均方误差改善 {{ num(model.improvement.brier.mean, 5, true) }}，对数损失改善
          {{ num(model.improvement.logLoss.mean, 5, true) }}。 区块重抽 95% 区间分别为
          {{ bound(model.improvement.brier, 1) }} 和
          {{ bound(model.improvement.logLoss, 1) }}。小于零意味着误差增加。
        </p>
        <p v-else>训练均值使用各个训练期已到期的日均达标率，同一个训练期内的股票使用相同的预测值。</p>
      </div>
      <div class="calibration-chart">
        <div class="between wrap">
          <b>预测与实际</b>
          <span class="legend">
            <i></i>
            实际达标
            <i></i>
            预测均值
          </span>
        </div>
        <div class="bucket head">
          <span>预测档</span>
          <span>有效记录</span>
          <span>0 – 100%</span>
          <span>实际</span>
          <span>预测</span>
        </div>
        <div v-for="(row, i) in model.bins" :key="i" class="bucket" :class="{ unseen: !row.n }">
          <span>{{ i * 10 }}–{{ (i + 1) * 10 }}%</span>
          <span>{{ num(row.n, 0) }}</span>
          <div class="rail">
            <i :style="{ width: bar(row.actual) }"></i>
            <b v-if="row.expected != null" :style="{ left: bar(row.expected) }"></b>
          </div>
          <b>{{ pct(row.actual, 1, false, false) }}</b>
          <span>{{ pct(row.expected, 1, false, false) }}</span>
        </div>
      </div>
    </div>
    <p>
      {{
        archive
          ? '历史成分在每年年初用此前三个完整年度内到期的样本训练。'
          : '当前池使用 2022 至 2024 年内到期的样本，2025 年起检验，存在存续偏差。'
      }}
      {{ num(pool.days, 0) }} / {{ num(pool.eligible, 0) }} 个信号日达到九成可核门槛。{{
        num(pool.total, 0)
      }}
      条记录中 {{ num(pool.seen, 0) }} 条有到期结果，若把全部缺失分别视为未达标或达标，按记录计的达标率范围为
      {{ share(pool.bounds[0]) }} 至
      {{ share(pool.bounds[1]) }}。分档偏差按日期等权后各档占比计算，未观测档留空。
    </p>
  </section>
</template>
<style scoped>
.calibration p {
  color: var(--sub);
  line-height: 1.7;
  font-size: 12px;
  margin-top: 8px;
}
.calibration h3 {
  font-size: 16px;
}
.calibration header {
  gap: 8px;
}
.calibration-grid {
  display: grid;
  grid-template-columns: minmax(270px, 0.85fr) minmax(350px, 1.15fr);
  align-items: start;
  gap: 22px;
  padding-block: 16px 4px;
}
.calibration-chart {
  padding: 14px 16px;
  background: var(--flat);
  border-radius: 10px;
  min-width: 0;
  font-size: 13px;
}
.legend {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--sub);
}
.legend i {
  width: 12px;
  height: 6px;
  border-radius: 2px;
  background: var(--accent);
}
.legend i + i {
  height: 14px;
  width: 2px;
  background: var(--text);
  margin-left: 5px;
}
.bucket {
  display: grid;
  grid-template-columns: 66px minmax(64px, 1fr) minmax(60px, 1.6fr) repeat(2, minmax(45px, 0.68fr));
  gap: 6px;
  align-items: center;
  text-align: right;
  min-height: 29px;
  font-size: 12px;
}
.bucket.head {
  color: var(--sub);
  font-size: 11px;
  margin-block: 6px;
}
.bucket.head span:nth-child(3) {
  text-align: center;
}
.bucket span:first-child,
.loss-table span:first-child {
  text-align: left;
}
.bucket.unseen {
  color: var(--muted);
}
.rail {
  height: 7px;
  background: var(--line);
  border-radius: 3px;
  position: relative;
}
.rail i {
  display: block;
  background: var(--accent);
  height: 100%;
  border-radius: 3px;
  opacity: 0.8;
}
.rail b {
  position: absolute;
  top: -3px;
  height: 13px;
  width: 2px;
  background: var(--text);
  transform: translateX(-50%);
}
.estimators {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
  border-bottom: 1px solid var(--line);
}
.estimators button {
  padding: 8px 6px;
  font-size: 12px;
  color: var(--sub);
  border-bottom: 2px solid transparent;
}
.estimators button[aria-pressed='true'] {
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 600;
}
.calibration-metrics {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 5px;
  flex-wrap: wrap;
  margin: 18px 0 12px;
}
dt {
  color: var(--sub);
  font-size: 12px;
}
dd {
  margin: 6px 0;
  font-size: 18px;
  font-weight: 620;
}
.loss-table > div {
  font-size: 12px;
  text-align: right;
  display: grid;
  grid-template-columns: 1.25fr repeat(2, 1fr);
  padding: 9px 10px;
  border-radius: 5px;
}
.loss-table > div:first-child {
  font-size: 11px;
  color: var(--sub);
}
.chosen {
  background: var(--brand-faint);
  color: var(--brand);
}
@container outcomes (max-width:760px) {
  .calibration-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@container outcomes (max-width:460px) {
  .calibration-chart {
    padding: 12px 9px;
  }
  .bucket {
    grid-template-columns: 54px 54px minmax(30px, 1fr) 42px 42px;
    gap: 4px;
    font-size: 10.5px;
  }
  .estimators button {
    font-size: 11.5px;
    padding: 7px 3px;
  }
  dd {
    font-size: 16px;
  }
}
@container outcomes (max-width:340px) {
  .bucket {
    grid-template-columns: 54px minmax(30px, 1fr) 42px 42px;
  }
  .bucket span:nth-child(2) {
    display: none;
  }
}
</style>
