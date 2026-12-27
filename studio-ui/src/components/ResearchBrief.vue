<script setup lang="ts">
import { computed, ref } from 'vue'
import { ClipboardCopy, Download, FileText, LockKeyhole } from '@lucide/vue'
import { brief, questions, type Question } from '../brief'
import { notify } from '../state'
import type { Detail, MarketData } from '../types'
import LocalReview from './LocalReview.vue'

const props = defineProps<{ detail: Detail; data: MarketData }>()
const mode = ref<Question>('compare'),
  area = ref<HTMLTextAreaElement>()
const tabs: Record<Question, string> = { compare: '双周期核查', finance: '财报与估值', challenge: '反向论证' }
const content = computed(() => brief(props.detail, props.data, mode.value))
async function copy() {
  try {
    await navigator.clipboard.writeText(content.value)
    notify('已复制公开资料和研究问题')
  } catch {
    area.value?.select()
    notify('浏览器未允许写入剪贴板，已选中文本，请按 Ctrl + C', 'error')
  }
}
function download() {
  const url = URL.createObjectURL(new Blob(['\uFEFF', content.value], { type: 'text/plain;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = '知衡研究简报-' + props.detail.facts.symbol + '-' + props.detail.asOf + '.txt'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 3000)
}
</script>
<template>
  <section class="brief">
    <header class="between wrap">
      <h3 class="title-icon">
        <FileText />
        研究简报
      </h3>
      <div class="rows">
        <button class="btn sm" @click="download">
          <Download />
          保存文本
        </button>
        <button class="btn primary sm" @click="copy">
          <ClipboardCopy />
          复制简报
        </button>
      </div>
    </header>
    <LocalReview :detail="detail" />
    <p>下方简报按主题整理行情、报表、产业线索和公告链接，可复制或保存后自行核对。</p>
    <div class="segment compact">
      <button
        v-for="(name, k) in tabs"
        :key="k"
        :aria-pressed="mode === k"
        :class="{ on: mode === k }"
        @click="mode = k"
      >
        {{ name }}
      </button>
    </div>
    <div class="question">{{ questions[mode] }}</div>
    <div class="hint">
      <LockKeyhole />
      <span>
        文本由本机整理，不含持仓、成本、预算、模拟股数、自选和笔记。离线复核仅读取当前股票的公开材料，分享前请先检查内容。
      </span>
    </div>
    <textarea :value="content" :key="mode" readonly spellcheck="false" aria-label="研究简报预览" />
  </section>
</template>
<style scoped>
.brief {
  padding-top: 18px;
}
.brief p,
.question {
  font-size: 13px;
  line-height: 1.75;
  margin: 12px 0;
  color: var(--sub);
}
.question {
  color: var(--text);
}
.brief textarea {
  display: block;
  width: 100%;
  margin-top: 15px;
  padding: 14px;
  min-height: 310px;
  height: 43vh;
  font-size: 13px;
  line-height: 1.8;
  background: var(--flat);
  resize: vertical;
  overflow-wrap: anywhere;
}
</style>
