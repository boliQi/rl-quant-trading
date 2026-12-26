<script setup lang="ts">
import { computed } from 'vue'
import { CalendarRange, ArrowUpRight } from '@lucide/vue'
import type { Saved } from '../types'
import { num, safeLink, shortDate } from '../format'
const props = defineProps<{ record: Saved }>()
const audit = computed(() => props.record.followUp)
const plan = computed(() => props.record.payload)
const label = (step: number) =>
  step === 1
    ? '首日开盘'
    : step === props.record.horizon
      ? '到期复盘'
      : step === 3
        ? '短期复核'
        : step === 21
          ? '首次月度复核'
          : '第二次月度复核'
</script>

<template>
  <div class="changes">
    <div class="between wrap">
      <h3 class="title-icon">
        <CalendarRange />
        复核日程
      </h3>
      <small>按当地交易日标出进度 · 仅作复核提示</small>
    </div>
    <ol class="review-steps">
      <li v-for="point in audit.steps" :key="point.step" :class="{ elapsed: point.closed }">
        <span>第 {{ point.step }} 日 · {{ label(point.step) }}</span>
        <b>{{ point.day }}</b>
      </li>
    </ol>
    <div v-if="audit.labels.length" class="rows wrap flags">
      <span v-for="x in audit.labels" :key="x" class="pill caution">{{ x }}</span>
    </div>
    <div class="between wrap">
      <h3>最新变化</h3>
      <small v-if="audit.asOf">行情基准日 {{ audit.asOf }} · 可能晚于到期日</small>
    </div>
    <p v-if="audit.unavailable">最新名录缺少该证券，请核对更名、停牌或退市情况。</p>
    <template v-else>
      <div class="follow-grid">
        <div>
          <small>综合分 · 保存时 → 当前</small>
          <b>{{ num(plan.score, 1) }} → {{ num(audit.score, 1) }}</b>
          <small v-if="audit.changedModel">方法已变，不计算分差</small>
          <small v-else-if="audit.change != null">
            分差 {{ num(audit.change, 1, true) }} · 受评分范围影响
          </small>
          <small v-else>{{ audit.reason || '当前未评分' }}</small>
        </div>
        <div>
          <small>最新财报期末</small>
          <b>{{ audit.currentPeriod || '无可用报告' }}</b>
          <small>保存时 {{ plan.baseline?.period || '未记录' }}</small>
        </div>
        <div>
          <small>保存后发布的公告</small>
          <b>{{ audit.notices }} 条</b>
          <small>{{ audit.checked ? '本次已核查公司公告' : '逐股核查未完成' }} · 可能遗漏</small>
        </div>
      </div>
      <a
        v-if="audit.latest"
        class="ref-line"
        :href="safeLink(audit.latest.url)"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span>{{ shortDate(audit.latest.day) }} · {{ audit.latest.source }}</span>
        <b>{{ audit.latest.title }}</b>
        <ArrowUpRight />
      </a>
      <a
        v-for="v in audit.upcoming"
        :key="v.source + v.day + v.title"
        class="ref-line"
        :href="safeLink(v.url)"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span>{{ shortDate(v.day) }} · {{ v.source }}</span>
        <b>{{ v.title }}</b>
        <ArrowUpRight />
      </a>
      <small class="boundary">
        以上为当前研究库中的线索，按发布时间筛选。新资料不会改写原始计划或模拟收益。
      </small>
    </template>
  </div>
</template>

<style scoped>
.changes {
  padding: 17px 19px;
  border-radius: 11px;
  background: var(--flat);
  margin-top: 14px;
}
h3 {
  font-size: 14px;
}
.review-steps {
  padding: 0;
  margin: 14px 0 18px;
  display: flex;
  gap: 5px;
}
.review-steps li {
  flex: 1;
  display: flex;
  flex-direction: column;
  border-top: 3px solid var(--edge);
  padding-top: 9px;
  color: var(--sub);
  font-size: 12px;
}
.review-steps .elapsed {
  border-color: var(--brand);
}
.review-steps b {
  margin-top: 3px;
  color: var(--ink);
  font-size: 14px;
}
.flags {
  gap: 8px;
  margin-bottom: 18px;
}
.follow-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 12px 0;
  gap: 12px;
}
.follow-grid b {
  display: block;
  font-size: 16px;
  margin: 4px 0;
}
.ref-line {
  display: flex;
  align-items: center;
  gap: 9px;
  line-height: 1.7;
  padding: 8px 0;
  border-top: 1px solid var(--edge);
  font-size: 13px;
}
.ref-line span,
.boundary {
  font-size: 12px;
  color: var(--sub);
}
.ref-line svg {
  margin-left: auto;
  width: 14px;
  flex-shrink: 0;
}
.ref-line:hover {
  color: var(--brand);
}
.boundary {
  display: block;
  line-height: 1.8;
}
@media (max-width: 720px) {
  .changes {
    padding: 14px;
  }
  .review-steps {
    display: grid;
    grid-template-columns: 1fr 1fr;
    row-gap: 12px;
  }
  .follow-grid {
    grid-template-columns: 1fr;
  }
  .ref-line {
    align-items: start;
    flex-wrap: wrap;
  }
  .ref-line span {
    width: 100%;
  }
}
</style>
