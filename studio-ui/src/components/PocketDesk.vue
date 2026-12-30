<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import {
  ArrowLeft,
  CalendarDays,
  FileDown,
  ScanLine,
  LockKeyhole,
  LoaderCircle,
  Smartphone,
  MonitorCheck,
  RefreshCw,
  ShieldCheck,
} from '@lucide/vue'
import qr from 'qrcode-generator'
import { api } from '../api'
import { message } from '../state'
import { type BriefReport, type DeliveryState, timestamp, windows } from '../pocket'
import PhoneBrief from './PhoneBrief.vue'
import BriefPrint from './BriefPrint.vue'
import { reviewDates, downloadCalendar } from '../reviewCalendar'
defineEmits<{ close: [] }>()
const host = ref(''),
  hosts = ref<string[]>([])
const busy = ref(false),
  error = ref(''),
  token = ref('')
const report = shallowRef<BriefReport>()
const schedule = computed(() => (report.value ? reviewDates(report.value) : []))
const transfer = ref<DeliveryState>({ state: 'idle', remaining: 0 })
const live = computed(() => transfer.value.state === 'active')
const count = computed(
  () =>
    report.value?.markets.reduce(
      (a, m) => a + windows.reduce((v, h) => v + m.groups[h].items.length, 0),
      0,
    ) || 0,
)
const countdown = computed(() => {
  const s = transfer.value.remaining
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0')
})
const code = computed(() => {
  if (!token.value || !live.value) return
  const data = qr(0, 'M')
  data.addData(token.value, 'Byte')
  data.make()
  const n = data.getModuleCount(),
    path = []
  for (let y = 0; y < n; y++)
    for (let x = 0; x < n; x++) if (data.isDark(y, x)) path.push('M' + (x + 4) + ' ' + (y + 4) + 'h1v1h-1Z')
  return { path: path.join(''), box: '0 0 ' + (n + 8) + ' ' + (n + 8) }
})
let disposed = false,
  polling = false,
  generation = 0
let timer: ReturnType<typeof setInterval>
async function tick() {
  if (busy.value || polling || !live.value) return
  const request = generation
  polling = true
  try {
    const status = await api.pocketStatus()
    if (request !== generation || disposed) return
    transfer.value = status
    error.value = ''
    if (!live.value) token.value = ''
  } catch {
    if (request === generation) error.value = '暂时无法确认领取状态，请保持本机服务开启。'
  } finally {
    polling = false
  }
}
async function action(mode: 'view' | 'send' | 'close') {
  if (busy.value) return
  busy.value = true
  generation++
  error.value = ''
  try {
    if (mode === 'view') {
      const reply = await api.pocket()
      report.value = reply.report
      hosts.value = reply.hosts
      host.value = reply.hosts[0] || ''
      transfer.value = { state: reply.state, remaining: reply.remaining }
    } else if (mode === 'send') {
      const reply = await api.openPocket(host.value)
      if (disposed) {
        await api.closePocket()
        return
      }
      report.value = reply.report
      transfer.value = { state: reply.state, remaining: reply.remaining }
      token.value = reply.url
    } else {
      transfer.value = await api.closePocket()
      token.value = ''
    }
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
function printBrief() {
  window.print()
}
onMounted(() => {
  void action('view')
  timer = setInterval(tick, 1000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  disposed = true
  if (live.value && token.value) void api.closePocket().catch(() => {})
})
</script>
<template>
  <section class="pocket-desk" aria-label="随身简报">
    <div class="desk-actions">
      <button class="link" @click="$emit('close')">
        <ArrowLeft />
        三地计划
      </button>
      <button v-if="!live" class="btn sm" :disabled="busy" @click="action('view')">
        <RefreshCw />
        重新生成
      </button>
      <button class="btn primary" :disabled="busy || !report" @click="printBrief">
        <FileDown />
        保存手机 PDF
      </button>
    </div>
    <div class="desk-main">
      <div class="desktop-copy">
        <section class="intro-card">
          <div class="mini">
            <Smartphone />
            随身简报
          </div>
          <h2>把收盘研究带到手机</h2>
          <p>
            在手机上点「对照」看双周期排名，点公司查看财报日期、公告、新闻、观察价位和风险。领取后可断开电脑，数据更新后需重新领取。
          </p>
          <small v-if="report">
            {{ timestamp(report.created) }} 生成 · {{ report.markets.length }} 个市场 · {{ count }} 张卡片
          </small>
        </section>
        <section class="delivery" aria-label="临时扫码入口">
          <h3>
            <ScanLine />
            局域网扫码
          </h3>
          <template v-if="live">
            <div v-if="code" class="sending">
              <svg role="img" aria-label="一次性领取二维码" :viewBox="code.box" shape-rendering="crispEdges">
                <rect width="100%" height="100%" fill="white" />
                <path :d="code.path" fill="#061822" />
              </svg>
              <div>
                <b>等待领取 · {{ countdown }}</b>
                <p>用 iPhone 相机扫码，在浏览器点「打开简报」。请勿转发二维码。</p>
                <button class="btn sm" @click="action('close')" :disabled="busy">关闭入口</button>
              </div>
            </div>
            <div v-else>
              <p>另一个窗口已生成未领取的简报。可以在原窗口扫码，或关闭后重新生成。</p>
              <button class="btn" :disabled="busy" @click="action('close')">关闭入口</button>
            </div>
          </template>
          <template v-else>
            <p v-if="transfer.state === 'claimed'" class="success" role="status">
              <MonitorCheck />
              已领取，入口已关闭。手机端请勿刷新页面。
            </p>
            <p v-else-if="transfer.state === 'expired'" role="status">二维码已失效，可以重新生成。</p>
            <p>
              手机和电脑需连接同一可信网络。生成后开放 5 分钟，领取一次或离开本页即关闭。使用明文
              HTTP，公共网络请用 PDF。
            </p>
            <div class="controls" v-if="hosts.length">
              <label>
                这台电脑的地址
                <select v-model="host" aria-label="本机局域网地址" :disabled="busy">
                  <option v-for="item in hosts" :key="item" :value="item">{{ item }}</option>
                </select>
              </label>
              <button class="btn primary" :disabled="busy || !host" @click="action('send')">
                <ScanLine />
                生成一次性二维码
              </button>
            </div>
            <p class="muted" v-else-if="!busy">
              未发现可用的私人 IPv4 地址。请连接家庭网络，也可以直接保存 PDF。
            </p>
          </template>
          <p v-if="error" role="alert" class="issue">{{ error }}</p>
          <small v-if="busy" role="status">
            <LoaderCircle class="spin" />
            正在准备简报…
          </small>
          <div class="limit">
            <LockKeyhole />
            仅含公开行情的研究结果。按默认规则计算，不读取个人预算、持仓、自选或笔记，名单可能与资金计划不同。
          </div>
        </section>
        <section class="delivery notes">
          <h3>
            <CalendarDays />
            复核日历
          </h3>
          <template v-if="report && schedule.length">
            <p>
              开盘时观察，收盘后 45
              分钟复核。按本机时区显示，含仅观察的候选代码。静态文件不设闹钟，导入后不会自动更新。
            </p>
            <details class="schedule">
              <summary>查看 {{ schedule.length }} 个时间点</summary>
              <div v-for="e of schedule" :key="e.market + e.at">
                <time>{{ timestamp(new Date(e.at).toISOString()) }}</time>
                <span>{{ e.title }}</span>
              </div>
            </details>
            <button class="btn sm" @click="downloadCalendar(report)">
              <FileDown />
              导出复核日历 .ics
            </button>
          </template>
          <small v-else>没有待复核的日程。仅收录日历已核实、收盘资料有效且生成时还未到点的项目。</small>
        </section>
        <section class="delivery notes">
          <h3>
            <ShieldCheck />
            离线查看
          </h3>
          <p>
            选择「保存手机 PDF」，在打印窗口选另存为 PDF 或 Microsoft Print to PDF。将文件存到 iPhone
            的「文件」App，可离线查看六组摘要。
          </p>
          <small>扫码失败时，请确认选择了 Wi-Fi 对应的本机地址。无需关闭防火墙，也不要开启公网端口。</small>
        </section>
      </div>
      <div class="phone-preview" v-if="report">
        <div>
          <b>手机预览</b>
          <small>可切换市场与周期</small>
        </div>
        <section aria-label="随身简报预览" tabindex="0"><PhoneBrief :report="report" preview /></section>
      </div>
    </div>
    <BriefPrint v-if="report" :report="report" />
  </section>
</template>
<style scoped src="./pocket-desk.css"></style>
