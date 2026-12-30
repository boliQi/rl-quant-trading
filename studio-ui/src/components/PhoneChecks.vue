<script setup lang="ts">
import { computed } from 'vue'
import { type EvidenceCount, type Note, signed, tint } from '../pocket'
import type { Horizon } from '../types'

const props = defineProps<{ item: Note; asOf: string; h: Horizon; rated: number }>()
const financial = computed(() => props.item.financial)
const position = computed(() => props.item.position)
const runs = computed(() => position.value?.trials)
const kinds = ['filing', 'news'] as const
const clocks = {
  published: '标注披露日',
  notice: '另查业绩公告',
  observed: '仅采集日期',
  unknown: '日期待核',
}
function status(item: EvidenceCount) {
  if (item.status === 'partial') return '部分可用'
  if (item.status === 'unchecked') return '未完成检查'
  return item.count ? '已查有匹配' : '已查未匹配'
}
</script>

<template>
  <div class="checks" aria-label="本期研究核对">
    <div class="check-title">
      <h3>资料核对</h3>
      <span>行情日 {{ asOf }}</span>
    </div>
    <div v-if="item.checks" class="sources">
      <div v-for="k in kinds" :key="k">
        <span>{{ k === 'filing' ? '公司公告' : '个股新闻' }}</span>
        <b>{{ item.checks[k].count }} 条</b>
        <small :class="{ caution: item.checks[k].status !== 'checked' }">
          {{ status(item.checks[k]) }}
        </small>
        <strong v-if="item.checks[k].priority" class="caution">先核对风险项</strong>
      </div>
    </div>
    <div class="filing">
      <template v-if="financial">
        <div class="check-title">
          <b>财务资料 · {{ financial.kind || '口径待核' }}</b>
          <span :class="{ caution: !financial.published }">{{ clocks[financial.basis] }}</span>
        </div>
        <div class="facts">
          <span>报告期末</span>
          <b>{{ financial.period }}</b>
          <span v-if="financial.published">标注披露日</span>
          <b v-if="financial.published">{{ financial.published }}</b>
          <template v-if="financial.noticeDay">
            <span>另源公告日</span>
            <a
              v-if="financial.noticeUrl"
              :href="financial.noticeUrl"
              target="_blank"
              rel="noreferrer noopener"
            >
              {{ financial.noticeDay }} ↗
            </a>
            <b v-else>{{ financial.noticeDay }}</b>
          </template>
          <span>本机采集日</span>
          <b>{{ financial.observed || '未记录' }}</b>
        </div>
        <div class="growth">
          <div>
            营收同比
            <b :class="tint(financial.salesYoY)">{{ signed(financial.salesYoY) }}</b>
          </div>
          <div>
            利润同比
            <b :class="tint(financial.profitYoY)">{{ signed(financial.profitYoY) }}</b>
          </div>
        </div>
        <p :class="{ caution: !financial.recent }">
          {{ financial.source }} · 距报告期末 {{ financial.age }} 天。当前评分按
          {{ financial.limit }} 天检查时效，{{ financial.recent ? '在期限内' : '本期未采用' }}。
        </p>
        <p v-if="financial.noticeDay">公告日另取自业绩公告。财务指标可能事后修订，需核对公告原文。</p>
        <p v-else-if="!financial.published">缺少准确披露日期，采集时间无法证明当时已公开。</p>
      </template>
      <p v-else class="caution">本版缺少可核对的财务资料。</p>
    </div>
    <div v-if="position" class="period-ranks">
      <div class="check-title">
        <h3>双周期综合排名</h3>
        <span>同池 {{ rated.toLocaleString() }} 只</span>
      </div>
      <div class="ranks">
        <div v-for="(rank, i) in position.ranks" :key="i" :class="{ current: (h === '5') === (i === 0) }">
          <span>{{ i === 0 ? '短期 5 日' : '中长期 63 日' }}</span>
          <b>第 {{ rank.toLocaleString() }} 名</b>
        </div>
      </div>
      <template v-if="runs">
        <div class="check-title study">
          <b>{{ runs.live ? '综合排名复算' : '融合排名参考' }}</b>
          <span>{{ runs.places.filter((v) => v <= 5).length }} / {{ runs.places.length }} 次进前五</span>
        </div>
        <div class="run-list">
          <div v-for="(rank, i) in runs.places" :key="i" :class="{ front: rank <= 5 }">
            <small>{{ i === 0 ? '原版' : '复算 ' + i }}</small>
            <b>{{ rank.toLocaleString() }}</b>
          </div>
        </div>
        <p v-if="!runs.live">本期评分未用树模型。上方复算只看融合方法在评分池内的名次，不影响当前计划。</p>
        <p v-else>固定行情和其他条件，改变树模型的随机种子。本表记录推荐名次对训练变化的敏感程度。</p>
        <p>数字越小越靠前。复算沿用同一批资料，入围次数不能换算为投资胜率。</p>
      </template>
      <p v-else>本版没有匹配的排名复算。可在电脑的「排名稳定性」中复算后重新领取。</p>
    </div>
    <p v-else>当前无可匹配的双周期排名。</p>
  </div>
</template>

<style scoped>
.checks {
  margin: 16px 0 14px;
  font-variant-numeric: tabular-nums;
  color: var(--type);
  line-height: 1.55;
}
.check-title,
.facts,
.growth,
.ranks,
.sources,
.run-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: baseline;
  gap: 6px;
}
.check-title {
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 5px;
}
.checks h3,
.checks p {
  margin: 0;
}
.checks h3 {
  font-size: 15px;
}
.check-title span,
.checks p,
.checks small,
.growth,
.ranks span,
.facts {
  color: var(--soft-ink);
  font-size: 12px;
}
.checks p {
  margin-top: 7px;
  line-height: 1.62;
}
.sources,
.growth,
.ranks,
.run-list {
  margin-top: 9px;
  align-items: stretch;
}
.sources > div,
.growth > div,
.ranks > div {
  background: var(--fog);
  border-radius: 8px;
  padding: 9px 10px;
  min-width: 0;
}
.sources span {
  font-size: 13px;
  color: var(--soft-ink);
}
.sources b {
  font-size: 16px;
  margin-left: 5px;
  white-space: nowrap;
}
.sources small,
.sources strong,
.growth b,
.ranks b,
.run-list b {
  display: block;
}
.sources strong {
  font-size: 12px;
}
.checks .caution {
  color: var(--alert);
}
.filing,
.period-ranks {
  margin-top: 13px;
  border-top: 1px solid var(--stroke);
  padding-top: 12px;
  font-size: 13px;
}
.facts {
  margin-top: 8px;
  gap: 4px;
}
.facts b,
.facts a {
  color: var(--type);
  font-size: 13px;
  text-align: right;
  font-weight: 600;
}
.facts a {
  color: var(--main);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.growth b,
.ranks b {
  font-size: 15px;
  color: var(--type);
}
.growth b.hot {
  color: var(--gain);
}
.growth b.cool {
  color: var(--loss);
}
.ranks .current,
.run-list .front {
  background: var(--pale);
}
.ranks .current b,
.run-list .front b {
  color: var(--main);
}
.study {
  margin-top: 13px;
}
.run-list {
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 3px;
}
.run-list > div {
  padding: 7px 1px;
  text-align: center;
  background: var(--fog);
  border-radius: 6px;
}
.run-list small {
  font-size: 11px;
}
.run-list b {
  font-size: 14px;
}
@media (max-width: 365px) {
  .sources > div,
  .growth > div,
  .ranks > div {
    padding: 7px;
  }
  .sources b {
    font-size: 14px;
    margin-left: 3px;
  }
  .run-list b {
    font-size: 13px;
  }
}
</style>
