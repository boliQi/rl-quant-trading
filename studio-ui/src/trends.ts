import { computed, ref, shallowRef, watch, type ComputedRef } from 'vue'
import { api } from './api'
import { active, market, version } from './state'
import type { Basket } from './types'

export type Close = [string, number]
type Strips = Record<string, Close[]>
export type Pair = { a: string; b: string; days: number; rho: number | null; high: boolean }
export type Association = { sessions: number; minimum: number; threshold: number; pairs: Pair[] }
type Preview = { series: Strips; association?: Association | null }

export function usePlanTrends(basket: ComputedRef<Basket>) {
  const strips = shallowRef<Strips>({})
  const association = shallowRef<Association>()
  const pending = ref(false)
  const error = ref(false)
  const attempt = ref(0)
  // Local to this open dashboard. A new snapshot gets a separate cache key.
  const cache = new Map<string, Preview>()
  const key = computed(() =>
    [market.value, version.value, ...(basket.value?.items || []).map((p) => p.symbol)].join('|'),
  )
  watch(
    [key, attempt],
    async ([id], _, onCleanup) => {
      const m = market.value
      const expected = active.value?.id
      const symbols = (basket.value?.items || []).map((p) => p.symbol)
      const saved = cache.get(id)
      pending.value = false
      error.value = false
      strips.value = saved?.series || {}
      association.value = saved?.association ?? undefined
      if (saved || !expected || !symbols.length) return
      pending.value = true
      const ctrl = new AbortController()
      onCleanup(() => ctrl.abort())
      try {
        const r = await api.previewCloses(m, symbols, ctrl.signal)
        if (ctrl.signal.aborted) return
        if (r.id !== expected || r.market !== m) {
          error.value = true
          return
        }
        strips.value = r.series
        association.value = r.association ?? undefined
        if (cache.size >= 6) cache.delete(cache.keys().next().value!)
        cache.set(id, r)
      } catch {
        if (!ctrl.signal.aborted) error.value = true
      } finally {
        if (!ctrl.signal.aborted) pending.value = false
      }
    },
    { immediate: true },
  )
  const recent = computed(() =>
    Object.fromEntries(
      Object.entries(strips.value).map(([s, v]) => {
        const floor = active.value?.index?.series?.at(-21)?.[0]
        const points = v
          .slice(-21)
          .filter(([day]) => !floor || day >= floor)
          .map((x) => x[1])
        const change = points.length > 1 && points[0] > 0 ? points.at(-1)! / points[0] - 1 : null
        return [s, { points, change }]
      }),
    ),
  )
  return { strips, association, recent, pending, error, retry: () => attempt.value++ }
}
