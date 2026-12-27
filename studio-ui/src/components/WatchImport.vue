<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, ClipboardList, FolderPlus, X } from '@lucide/vue'
import { api } from '../api'
import { home, isWatched, load, message, notify } from '../state'
import { labelKey, labels } from '../format'
import type { WatchGroup, WatchStock, WatchPreview } from '../types'

const emit = defineEmits<{ finished: [folder: string] }>()
const groups = computed(() => home.value?.watchGroups || [])
const dialog = ref<HTMLDialogElement>()
const target = ref(''),
  name = ref(''),
  codes = ref(''),
  error = ref('')
const source = ref<'paste' | 'rows' | 'edit'>('paste')
const report = ref<WatchPreview>()
const selected = ref<string[]>([])
const busy = ref(false)
const options = ref<WatchGroup[]>([])
const group = computed(() => options.value.find((x) => x.id === target.value))
const key = (s: WatchStock) => labelKey(s.market, s.symbol)
const chosen = computed(() => report.value?.items.filter((x) => selected.value.includes(key(x))) || [])
const additions = computed(() => chosen.value.filter((x) => !isWatched(x.market, x.symbol)).length)
const all = computed(() => !!report.value?.items.length && chosen.value.length === report.value.items.length)
function checkAll(yes: boolean) {
  selected.value = yes ? report.value?.items.map(key) || [] : []
}
function open(items: WatchStock[] | null = null, folder = '', edit = false) {
  if (busy.value || dialog.value?.open) return
  codes.value = error.value = ''
  source.value = edit ? 'edit' : items ? 'rows' : 'paste'
  report.value = items ? { items, issues: [], duplicates: 0 } : undefined
  options.value = groups.value.map((g) => ({ ...g }))
  target.value = groups.value.some((g) => g.id === folder)
    ? folder
    : items && items.every((s) => isWatched(s.market, s.symbol))
      ? 'new'
      : ''
  name.value = edit ? group.value?.name || '' : ''
  checkAll(true)
  dialog.value?.showModal()
}
defineExpose({ open })
function editCodes() {
  report.value = undefined
  error.value = ''
}
async function preview() {
  busy.value = true
  error.value = ''
  try {
    report.value = await api.watchPreview(codes.value)
    checkAll(true)
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
async function save(op: 'add' | 'rename' | 'remove') {
  if (busy.value) return
  if (op === 'remove' && !confirm('删除分组「' + group.value?.name + '」？股票、笔记及提醒均保留。')) return
  const batch = chosen.value
  const payload = {
    op,
    id: group.value?.id,
    version: group.value?.version,
    name: op === 'rename' || target.value === 'new' ? name.value.trim() : undefined,
    items:
      op === 'add' ? batch.map(({ market, symbol, snapshot }) => ({ market, symbol, snapshot })) : undefined,
  }
  const outcome =
    op === 'remove'
      ? '已删除分组，股票仍在自选中'
      : op === 'rename'
        ? '已更新分组名'
        : '自选已保存 · ' + batch.length + ' 只，新增 ' + additions.value + ' 只'
  busy.value = true
  error.value = ''
  try {
    await api.update('watch_group', payload)
    await load(true)
    dialog.value?.close()
    const id =
      op === 'remove'
        ? ''
        : group.value?.id ||
          groups.value.find((x) => x.name === name.value.normalize('NFKC').trim())?.id ||
          ''
    notify(outcome)
    emit('finished', id)
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="import"
      aria-labelledby="group-title"
      @cancel="busy && $event.preventDefault()"
    >
      <header class="between">
        <h2 id="group-title" class="title-icon">
          <ClipboardList />
          {{ source === 'edit' ? '管理分组' : source === 'rows' ? '加入自选与分组' : '批量添加自选' }}
        </h2>
        <button class="icon sm" aria-label="关闭分组窗口" :disabled="busy" @click="dialog?.close()">
          <X />
        </button>
      </header>
      <section v-if="source === 'edit'">
        <label>
          分组名称
          <input v-model="name" aria-label="分组名称" maxlength="24" :disabled="busy" />
        </label>
        <p>更名会同步到行情列表。删除分组保留所有自选、笔记和提醒。</p>
      </section>
      <section v-else-if="!report">
        <label>
          粘贴股票代码
          <textarea
            v-model="codes"
            rows="5"
            maxlength="5000"
            :disabled="busy"
            aria-label="批量股票代码"
            placeholder="600519.SH  000001.SZ  00700.HK&#10;AAPL  MSFT  BRK.B"
          />
        </label>
        <p>
          可混合输入三地代码，用空格、逗号或换行隔开。A 股可用 6 位数字，港股可用 5 位数字。每次最多 200
          个代码，仅在本机匹配。
        </p>
      </section>
      <section v-else class="checked-list">
        <div class="between">
          <label class="choose">
            <input
              type="checkbox"
              :checked="all"
              :indeterminate="selected.length > 0 && !all"
              aria-label="选择全部匹配结果"
              :disabled="busy"
              @change="checkAll(!all)"
            />
            已选 {{ chosen.length }} / {{ report.items.length }} 只
          </label>
          <small>新增 {{ additions }} · 已自选 {{ chosen.length - additions }}</small>
        </div>
        <div v-if="report.issues.length" class="issues">
          <b>未勾选 {{ report.issues.length }} 项</b>
          <span v-for="(issue, i) in report.issues" :key="i">{{ issue.token }} · {{ issue.reason }}</span>
        </div>
        <p v-if="report.duplicates">合并重复代码 {{ report.duplicates }} 项</p>
        <div v-if="report.items.length" class="check-scroll">
          <label v-for="s in report.items" :key="key(s)" class="item">
            <input
              v-model="selected"
              type="checkbox"
              :value="key(s)"
              :disabled="busy"
              :aria-label="'选择 ' + s.symbol"
            />
            <small>{{ labels[s.market] }}</small>
            <strong>{{ s.symbol }}</strong>
            <span class="ellipsis" :title="s.name">{{ s.name }}</span>
            <Check v-if="isWatched(s.market, s.symbol)" class="brand" aria-label="已在自选中" />
          </label>
        </div>
        <div class="target" v-if="report.items.length">
          <label>
            <span class="rows">
              <FolderPlus />
              目标分组
            </span>
            <select v-model="target" aria-label="目标分组" :disabled="busy">
              <option value="">只加自选</option>
              <option value="new">新建分组</option>
              <option v-for="g in options" :value="g.id" :key="g.id">{{ g.name }}</option>
            </select>
          </label>
          <input
            v-if="target === 'new'"
            v-model="name"
            maxlength="24"
            aria-label="新分组名称"
            placeholder="例如 长期观察"
            :disabled="busy"
          />
        </div>
        <p>仅处理已勾选股票，保留已有分组和笔记。</p>
      </section>
      <div v-if="error" role="alert" class="warn">{{ error }}</div>
      <footer class="rows">
        <button v-if="source === 'edit'" class="btn warn" :disabled="busy" @click="save('remove')">
          删除分组
        </button>
        <button v-if="report && source === 'paste'" class="btn" :disabled="busy" @click="editCodes">
          修改代码
        </button>
        <button class="btn push" :disabled="busy" @click="dialog?.close()">取消</button>
        <button
          v-if="source === 'edit'"
          class="btn primary"
          :disabled="busy || !name.trim()"
          @click="save('rename')"
        >
          保存名称
        </button>
        <button v-else-if="!report" class="btn primary" :disabled="busy || !codes.trim()" @click="preview">
          核对代码
        </button>
        <button
          v-else
          class="btn primary"
          :disabled="busy || !chosen.length || (target === 'new' ? !name.trim() : !target && !additions)"
          @click="save('add')"
        >
          确认加入 {{ chosen.length }} 只
        </button>
      </footer>
    </dialog>
  </Teleport>
</template>
<style scoped>
.import {
  color: var(--ink);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  width: min(542px, calc(100vw - 24px));
  max-width: none;
  max-height: 90dvh;
  margin: auto;
  padding: 0;
  box-shadow: 0 18px 62px #081c3536;
}
.import::backdrop {
  background: rgb(8 23 41/0.45);
}
header,
section,
footer {
  padding: 17px 21px;
}
header {
  border-bottom: 1px solid var(--line);
}
footer {
  border-top: 1px solid var(--line);
  position: sticky;
  bottom: 0;
  background: var(--surface);
  flex-wrap: wrap;
}
h2 {
  font-size: 16px;
}
p,
small {
  color: var(--sub);
  font-size: 12px;
  line-height: 1.7;
}
p {
  margin: 9px 0 0;
}
label {
  display: block;
  font-size: 13px;
  line-height: 1.5;
}
textarea,
input:not([type='checkbox']),
select {
  display: block;
  width: 100%;
  min-width: 0;
  margin-top: 7px;
}
textarea {
  padding: 10px;
  line-height: 1.8;
  resize: vertical;
}
input[type='checkbox'] {
  accent-color: var(--brand);
  cursor: pointer;
}
.check-scroll {
  margin: 12px 0;
  max-height: min(295px, 36dvh);
  overflow-y: auto;
  border: 1px solid var(--line);
  border-radius: 9px;
}
.item {
  display: grid;
  grid-template-columns: 16px 35px minmax(75px, 1fr) minmax(0, 2fr) 18px;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  padding: 9px 12px;
}
.item + .item {
  border-top: 1px solid var(--line);
}
.item:hover {
  background: var(--flat);
}
.item strong {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.item .lucide,
.target .lucide {
  width: 15px;
  height: 15px;
}
.choose {
  display: flex;
  align-items: center;
  gap: 9px;
}
.target {
  display: flex;
  align-items: flex-end;
  gap: 10px;
}
.target label,
.target input {
  flex: 1;
  min-width: 0;
}
.issues {
  background: var(--flat);
  border-radius: 7px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--warn);
  margin: 12px 0;
  padding: 8px 10px;
  max-height: 90px;
  overflow: auto;
  overflow-wrap: anywhere;
}
.issues span {
  display: block;
}
[role='alert'] {
  padding: 0 16px 14px;
  font-size: 13px;
}
@media (max-width: 480px) {
  header,
  section,
  footer {
    padding: 14px;
  }
  .item {
    gap: 4px;
    padding: 9px 6px;
  }
  footer .btn {
    padding: 7px 9px;
    font-size: 12px;
  }
}
</style>
