<script setup lang="ts">
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from '@lucide/vue'
import { num } from '../format'
defineProps<{ total: number; count: number }>()
const page = defineModel<number>('page', { required: true })
const size = defineModel<number>('size', { required: true })
</script>
<template>
  <div class="between pager">
    <span>共 {{ num(total, 0) }} 项</span>
    <div class="rows">
      <select v-model.number="size" aria-label="每页条数">
        <option v-for="n in [15, 30, 60, 100]" :key="n" :value="n">{{ n }} 条 / 页</option>
      </select>
      <button class="icon sm edge-button" :disabled="page === 1" @click="page = 1" aria-label="第一页">
        <ChevronsLeft />
      </button>
      <button class="icon sm" :disabled="page === 1" @click="page--" aria-label="上一页">
        <ChevronLeft />
      </button>
      <b>{{ page }} / {{ count }}</b>
      <button class="icon sm" :disabled="page >= count" @click="page++" aria-label="下一页">
        <ChevronRight />
      </button>
      <button
        class="icon sm edge-button"
        :disabled="page >= count"
        @click="page = count"
        aria-label="最后一页"
      >
        <ChevronsRight />
      </button>
    </div>
  </div>
</template>
<style scoped>
.pager {
  padding: 13px 19px;
  border-top: 1px solid var(--edge);
  font-size: 12px;
  color: var(--sub);
}
.pager .rows {
  gap: 4px;
}
.pager b {
  font-weight: 530;
  padding-inline: 7px;
  white-space: nowrap;
}
select {
  font-size: 12px;
  padding: 5px 6px;
  margin-right: 7px;
}
@media (max-width: 530px) {
  .edge-button {
    display: none;
  }
  .pager {
    padding: 10px 12px;
    gap: 6px;
  }
  .pager b {
    padding-inline: 1px;
  }
  .pager .rows {
    gap: 1px;
  }
  select {
    margin: 0;
  }
}
</style>
