<script setup lang="ts">
import { defineAsyncComponent, nextTick, ref, useId, watch } from 'vue'
import { ChartSpline, ChevronRight, X } from '@lucide/vue'
import type { Horizon, Market } from '../types'
import { labels } from '../format'
import { inspectSorting } from '../state'
const MovePanel = defineAsyncComponent(() => import('./MovePanel.vue'))
const props = defineProps<{
  m: Market
  version: number
  symbols: string[]
  selected: string
  h: Horizon
  asOf: string
  trial?: boolean
}>()
const visible = ref(false)
const dialog = ref<HTMLDialogElement>()
const title = useId()
async function open() {
  visible.value = true
  await nextTick()
  dialog.value?.showModal()
}
function research() {
  dialog.value?.close()
  inspectSorting(props.m, props.h, 'sessions')
}
watch(
  () => [props.m, props.version, props.h, props.symbols.join(',')].join('|'),
  () => dialog.value?.close(),
)
</script>
<template>
  <button
    class="link move-trigger"
    aria-haspopup="dialog"
    :title="
      symbols.length === 5 ? '拆分涨跌、查看大盘影响、试算五股分配' : '拆分隔夜与日内涨跌，查看大盘影响'
    "
    @click="open"
  >
    {{ trial ? '五股试算' : '涨跌拆解' }}
    <ChevronRight />
  </button>
  <Teleport to="body">
    <dialog
      class="move-dialog"
      ref="dialog"
      v-if="visible"
      :aria-labelledby="title"
      @keydown.stop
      @close="visible = false"
      @click.self="dialog?.close()"
    >
      <div class="sheet">
        <header class="between">
          <div>
            <h2 class="title-icon" :id="title">
              <ChartSpline />
              涨跌拆解
            </h2>
            <p>
              {{ labels[m] }} · {{ symbols.length > 1 ? h + ' 日候选' : '个股日线' }} · 截至 {{ asOf }} 收盘
            </p>
          </div>
          <button aria-label="关闭涨跌拆解" class="dismiss" @click="dialog?.close()"><X /></button>
        </header>
        <MovePanel
          :h="h"
          :m="m"
          :version="version"
          :symbols="symbols"
          :selected="selected"
          :as-of="asOf"
          :trial="trial"
          @study="research"
        />
      </div>
    </dialog>
  </Teleport>
</template>
<style scoped>
.move-trigger {
  white-space: nowrap;
}
.move-dialog {
  margin: auto;
  max-width: min(97vw, 1100px);
  width: 1100px;
  max-height: 93dvh;
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--edge);
  color: var(--text);
  background: var(--surface);
  border-radius: 17px;
  box-shadow: var(--float);
  padding: 0;
}
.move-dialog::backdrop {
  background: #071c31a1;
  backdrop-filter: blur(2px);
}
.sheet {
  font-size: 13px;
  padding: 0 25px 18px;
}
header {
  position: sticky;
  top: 0;
  z-index: 4;
  background: var(--surface);
  padding-block: 18px 14px;
  gap: 8px;
}
header p {
  font-size: 12px;
  color: var(--sub);
  margin-top: 3px;
}
.dismiss {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  background: var(--flat);
  border-radius: 50%;
  color: var(--sub);
}
.dismiss:hover {
  background: var(--hover);
}
.dismiss svg {
  width: 18px;
}
@media (max-width: 540px) {
  .sheet {
    padding: 0 13px 16px;
  }
  .move-dialog {
    max-width: 98vw;
    max-height: 95dvh;
    border-radius: 13px;
  }
  header {
    padding-block: 12px 9px;
  }
  header p {
    font-size: 11px;
  }
}
</style>
