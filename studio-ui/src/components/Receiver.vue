<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import PhoneBrief from './PhoneBrief.vue'
import type { BriefReport } from '../pocket'
const props = defineProps<{ ticket: string }>()
const ready = /^[a-zA-Z0-9_-]{32}$/.test(props.ticket)
const report = shallowRef<BriefReport>()
const loading = ref(false)
const issue = ref('')
async function claim() {
  if (!ready || loading.value || report.value) return
  loading.value = true
  const ac = new AbortController()
  const timeout = setTimeout(() => ac.abort(), 12000)
  try {
    const reply = await fetch('/receive', {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      credentials: 'omit',
      cache: 'no-store',
      redirect: 'error',
      referrerPolicy: 'no-referrer',
      body: props.ticket,
      signal: ac.signal,
    })
    if (!reply.ok) throw Error()
    const data = await reply.json()
    if (!data.markets?.length) throw Error()
    report.value = data
  } catch {
    issue.value = '未能领取。请检查两台设备是否在同一网络，或在电脑端重新生成二维码。'
  } finally {
    clearTimeout(timeout)
    loading.value = false
  }
}
</script>
<template>
  <PhoneBrief v-if="report" :report="report" />
  <section class="receiver" v-else>
    <div>
      <span>
        知衡投研
        <i>/</i>
        ZHIHENG
      </span>
      <h1>领取随身简报</h1>
      <p>收盘行情、三地候选与风险提示，来自这台电脑的同一份研究快照。</p>
      <p v-if="!ready" role="alert">
        缺少有效的领取码，请在电脑上打开「三地计划 → 随身简报」，再用相机扫码。
      </p>
      <p v-if="issue" role="alert">{{ issue }}</p>
      <button v-if="ready" :disabled="loading" @click="claim">
        {{ loading ? '读取中…' : issue ? '重新尝试' : '打开简报 →' }}
      </button>
      <small>仅在可信网络上打开本人电脑生成的二维码。每份简报限领一次，收到后请勿刷新页面。</small>
    </div>
  </section>
</template>
<style>
body:has(#pocket) {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', sans-serif;
  background: #eef2f5;
  -webkit-text-size-adjust: 100%;
}
.receiver {
  min-height: 100vh;
  min-height: 100svh;
  display: grid;
  place-items: center;
  padding: 0 28px;
  background: radial-gradient(ellipse at 90% 0%, #10585b 0%, #102636 65%);
  color: white;
}
.receiver > div {
  max-width: 350px;
}
.receiver span {
  font-weight: 650;
  font-size: 14px;
  color: #83e4ce;
  letter-spacing: 0.12em;
}
.receiver i {
  margin: 0 8px;
  opacity: 0.5;
}
.receiver h1 {
  margin: 21px 0 7px;
  font-size: 30px;
}
.receiver p {
  font-size: 15px;
  line-height: 1.7;
  color: #dfe6eb;
}
.receiver p[role='alert'] {
  color: #ffce90;
}
.receiver button {
  width: 100%;
  margin: 12px 0 18px;
  border: 0;
  border-radius: 12px;
  background: #68e5c8;
  color: #112838;
  padding: 15px;
  font-size: 16px;
  font-weight: 700;
}
.receiver small {
  display: block;
  line-height: 1.7;
  color: #9fb1c1;
  font-size: 12px;
}
@media (prefers-color-scheme: dark) {
  body:has(#pocket) {
    background: #0f1b26;
  }
}
</style>
