<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ArrowRight,
  Check,
  CircleHelp,
  Coins,
  Layers,
  Palette,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
} from '@lucide/vue'
import { home, change, go, dark, greenUp } from '../state'
import { markets, labels, currencies, num } from '../format'
import type { Market, Prefs } from '../types'
const prefs = ref<Prefs>(structuredClone(home.value!.prefs))
const picked = ref(''),
  busy = ref(false)
const sectors = computed(() =>
  [...new Set(markets.flatMap((m) => home.value!.markets[m].sectors || []))].sort(),
)
const changed = computed(() => JSON.stringify(home.value?.prefs) !== JSON.stringify(prefs.value))
const example = ref<Market>('cn')
const budget = computed(() => prefs.value.budget[example.value] || 0)
function add() {
  if (picked.value && !prefs.value.skipSectors.includes(picked.value))
    prefs.value.skipSectors.push(picked.value)
  picked.value = ''
}
function reset() {
  prefs.value = {
    budget: { cn: 100000, hk: 100000, us: 20000 },
    shortPct: 35,
    maxPct: 15,
    riskPct: 0.5,
    sectorPct: 20,
    riskCapPct: 2,
    skipSectors: [],
  }
}
async function submit() {
  busy.value = true
  if (await change('settings', prefs.value, '预算已保存，首页计划已重算'))
    prefs.value = structuredClone(home.value!.prefs)
  busy.value = false
}
</script>
<template>
  <div class="settings-grid">
    <form class="stack" @submit.prevent="submit">
      <section class="card card-pad">
        <div class="between">
          <h2 class="title-icon">
            <Coins />
            模拟预算
          </h2>
          <span class="pill positive">仅保存在本机</span>
        </div>
        <p>
          按各市场的交易币种独立设置。示例预算可设为 0。若已登记仓位，预算包含其市值，余额按下方比例分配。
        </p>
        <div class="budgets">
          <label v-for="m in markets" :key="m">
            {{ labels[m] }}
            <span>{{ currencies[m] }}</span>
            <input
              type="number"
              min="0"
              max="100000000"
              required
              step="1"
              :aria-label="labels[m] + '模拟预算'"
              v-model.number="prefs.budget[m]"
              @focus="example = m"
            />
          </label>
        </div>
        <div class="split-box">
          <div class="between">
            <b>短期 {{ prefs.shortPct }}%</b>
            <b>长期 {{ 100 - prefs.shortPct }}%</b>
          </div>
          <input
            type="range"
            step="1"
            min="0"
            max="100"
            aria-label="短期资金占比"
            v-model.number="prefs.shortPct"
            :style="{ '--pct': prefs.shortPct + '%' }"
          />
          <small>两个周期共用本市场预算。未使用的额度保留为现金。</small>
        </div>
      </section>
      <section class="card card-pad">
        <h2 class="title-icon">
          <SlidersHorizontal />
          仓位约束
        </h2>
        <div class="limits">
          <label>
            单只股票占比上限 (%)
            <input type="number" v-model.number="prefs.maxPct" min="1" max="25" step=".1" required />
            <small>占该市场总预算的 1% 至 25%</small>
          </label>
          <label>
            单笔基础风险额度 (%)
            <input type="number" v-model.number="prefs.riskPct" min=".1" max="2" step=".05" required />
            <small>按观察上沿至失效线估算，0.1% 至 2%</small>
          </label>
          <label>
            行业合计占比上限 (%)
            <input type="number" v-model.number="prefs.sectorPct" min="1" max="50" step=".1" required />
            <small>本市场两个周期合计，1% 至 50%</small>
          </label>
          <label>
            组合风险额度 (%)
            <input type="number" v-model.number="prefs.riskCapPct" min=".1" max="10" step=".05" required />
            <small>已有风险预留与两组计划的估算损失合计，0.1% 至 10%</small>
          </label>
        </div>
        <div class="hint">
          <CircleHelp />
          <span>
            同一市场先分配长期，再分配短期。单股、行业、组合风险和周期预算都要满足，股数按交易单位向下取整。跳空和无法成交可能造成更高损失。“三地计划”中登记的仓位会先占用市值和风险额度。仅保存的计划独立复盘。
          </span>
        </div>
      </section>
      <section class="card card-pad">
        <h2 class="title-icon">
          <Layers />
          排除行业
        </h2>
        <p>同名行业会从三地首页计划中一并排除，仍然可以在筛选页查到。</p>
        <div class="rows">
          <select class="grow" v-model="picked" aria-label="选择排除行业">
            <option value="">选择行业</option>
            <option v-for="s in sectors" :key="s" :disabled="prefs.skipSectors.includes(s)">{{ s }}</option>
          </select>
          <button type="button" class="btn" @click="add" :disabled="!picked">添加排除</button>
        </div>
        <div v-if="prefs.skipSectors.length" class="rows wrap chips">
          <button
            v-for="s in prefs.skipSectors"
            type="button"
            class="pill"
            :key="s"
            @click="prefs.skipSectors = prefs.skipSectors.filter((x) => x !== s)"
          >
            {{ s }} ×
          </button>
        </div>
      </section>
      <div class="settings-actions between">
        <button class="btn" type="button" @click="reset">
          <RotateCcw />
          恢复示例参数
        </button>
        <button class="btn primary" :disabled="busy || !changed">
          <Check />
          保存预算与约束
        </button>
      </div>
    </form>
    <div class="stack">
      <section class="card card-pad">
        <h2 class="title-icon">
          <Palette />
          显示偏好
        </h2>
        <div class="row-label">界面主题</div>
        <div class="segment">
          <button :class="{ on: !dark }" @click="dark = false">浅色</button>
          <button :class="{ on: dark }" @click="dark = true">深色</button>
        </div>
        <div class="row-label">涨跌颜色</div>
        <div class="segment">
          <button :class="{ on: !greenUp }" @click="greenUp = false">红涨绿跌</button>
          <button :class="{ on: greenUp }" @click="greenUp = true">绿涨红跌</button>
        </div>
        <p>显示偏好立即生效。</p>
      </section>
      <section class="card card-pad example">
        <div class="between">
          <h3>当前测算</h3>
          <select v-model="example" aria-label="测算市场">
            <option v-for="m in markets" :key="m" :value="m">{{ labels[m] }}</option>
          </select>
        </div>
        <strong>
          {{ num(budget, 0) }}
          <small>{{ currencies[example] }}</small>
        </strong>
        <div class="between">
          <span>短期可用</span>
          <b>{{ num((budget * prefs.shortPct) / 100) }}</b>
        </div>
        <div class="between">
          <span>长期可用</span>
          <b>{{ num((budget * (100 - prefs.shortPct)) / 100) }}</b>
        </div>
        <div class="between">
          <span>单只上限</span>
          <b>{{ num((budget * prefs.maxPct) / 100) }}</b>
        </div>
        <div class="between">
          <span>单笔基础风险额度</span>
          <b>{{ num((budget * prefs.riskPct) / 100) }}</b>
        </div>
        <div class="between">
          <span>行业金额上限</span>
          <b>{{ num((budget * prefs.sectorPct) / 100) }}</b>
        </div>
        <div class="between">
          <span>合计风险额度</span>
          <b>{{ num((budget * prefs.riskCapPct) / 100) }}</b>
        </div>
        <div class="hint" v-if="changed">参数尚未保存</div>
        <button class="link" v-else @click="go('home', example)">
          查看{{ labels[example] }}计划
          <ArrowRight />
        </button>
      </section>
      <section class="card card-pad">
        <h3 class="title-icon">
          <ShieldCheck />
          本机数据与隐私
        </h3>
        <p>
          本机服务只监听回环地址。联网更新时向公开来源查询行情、公司代码和名称。预算、笔记及复盘记录保留在本机数据库。软件没有下单功能。
        </p>
        <p>修改预算不会改写已保存的计划。</p>
      </section>
    </div>
  </div>
</template>
<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.8fr) minmax(290px, 1fr);
  gap: var(--space);
}
p {
  color: var(--sub);
  font-size: 13px;
  margin: 9px 0 3px;
  line-height: 1.8;
}
.budgets,
.limits {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 17px;
  margin: 18px 0;
}
.limits {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
label,
.row-label {
  font-size: 13px;
}
label span {
  font-size: 11px;
  margin-left: 6px;
  color: var(--muted);
}
label input {
  display: block;
  width: 100%;
  margin: 6px 0;
  font-size: 15px;
  font-weight: 550;
}
input[type='range'] {
  appearance: none;
  height: 7px;
  background: linear-gradient(to right, var(--brand) 0 var(--pct), var(--brand-edge) var(--pct) 100%);
  border: 0;
  padding: 0;
  margin: 18px 0 10px;
  accent-color: var(--brand);
  width: 100%;
  cursor: pointer;
}
.split-box {
  background: var(--flat);
  border-radius: 10px;
  padding: 15px;
}
.split-box b {
  font-size: 13px;
}
section p + .rows,
.chips {
  margin-top: 14px;
}
.row-label {
  margin: 17px 0 7px;
}
.segment {
  width: 100%;
}
.segment button {
  flex: 1;
}
.example {
  display: grid;
  gap: 13px;
  font-size: 13px;
}
.example strong {
  font-size: 25px;
}
.example small {
  font-weight: 490;
}
.example select {
  padding: 5px 9px;
}
.example .link {
  justify-self: start;
}
.settings-actions {
  position: sticky;
  bottom: 0;
  padding: 12px;
  border-radius: 11px;
  background: var(--surface);
  box-shadow: var(--shadow);
  border: 1px solid var(--edge);
}
@media (max-width: 860px) {
  .settings-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 600px) {
  .budgets,
  .limits {
    grid-template-columns: 1fr;
    gap: 9px;
  }
  .settings-actions .btn {
    font-size: 12px;
    padding: 7px;
  }
}
</style>
