import { computed, ref, shallowRef, watch } from 'vue'
import { market, message, version } from './state'
import type { Market, Num } from './types'

export function resource<T>(fetch: (market: Market, signal: AbortSignal) => Promise<T>) {
  const value = shallowRef<T>()
  const error = ref(''),
    loading = ref(false),
    attempt = ref(0)
  watch(
    [market, version, attempt],
    async ([m, id], _, onCleanup) => {
      const ac = new AbortController()
      onCleanup(() => ac.abort())
      value.value = undefined
      error.value = ''
      if (!id) return
      loading.value = true
      try {
        const res = await fetch(m, ac.signal)
        if (!ac.signal.aborted) value.value = res
      } catch (e) {
        if (!ac.signal.aborted) error.value = message(e)
      } finally {
        if (!ac.signal.aborted) loading.value = false
      }
    },
    { immediate: true },
  )
  return { value, error, loading, retry: () => attempt.value++ }
}
export function paginate<T>(items: () => T[], perPage = 30) {
  const page = ref(1),
    size = ref(perPage)
  const count = computed(() => Math.max(1, Math.ceil(items().length / size.value)))
  const subset = computed(() => items().slice((page.value - 1) * size.value, page.value * size.value))
  watch([items, size], () => (page.value = 1))
  return { page, size, count, subset }
}
export function sortValue(a: Num | undefined, b: Num | undefined, desc = true) {
  if (a == null || b == null) return Number(a == null) - Number(b == null)
  return (desc ? -1 : 1) * (a - b)
}
export function csv(filename: string, columns: string[], values: (string | number | null | undefined)[][]) {
  function encode(v: unknown) {
    const text = typeof v === 'string' && /^[\s\u0000-\u001F]*[=+@-]/.test(v) ? "'" + v : String(v ?? '')
    return '"' + text.replaceAll('"', '""') + '"'
  }
  const body = [columns, ...values].map((row) => row.map(encode).join(',')).join('\r\n')
  const file = new Blob(['\uFEFF', body], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(file)
  const a = document.createElement('a')
  a.href = url
  a.download = filename + '.csv'
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 4000)
}
