<script setup lang="ts">
import { Database, RefreshCw, LoaderCircle } from '@lucide/vue'
import { market, refresh, job, active, expandedJob } from '../state'
</script>
<template>
  <section class="card empty empty-market">
    <Database />
    <h2>{{ active.name }}尚未生成研究快照</h2>
    <p>
      首次更新会读取证券名录、收盘数据及财报，先建立一批价格历史，再计算短期和长期候选。后续可以在数据中心扩充研究范围。
    </p>
    <button class="btn primary" v-if="job?.running" @click="expandedJob = true">
      <LoaderCircle class="spin" />
      查看当前进度
    </button>
    <button class="btn primary" v-else @click="refresh(market)">
      <RefreshCw />
      更新{{ active.name }}
    </button>
  </section>
</template>
<style scoped>
.empty-market {
  min-height: 420px;
}
.empty-market > .lucide {
  color: var(--brand);
  width: 40px;
  height: 40px;
}
</style>
