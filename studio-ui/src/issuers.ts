import { computed, ref, shallowRef, watch, type Ref } from 'vue'
import { home, message } from './state'
import { markets } from './format'
import type { Market, News, Upcoming } from './types'

export interface Listing {
  close?: string
  market: Market
  symbol: string
  name: string
  quoteDay: string | null
  secondary: boolean
  created: string
  listed: string
  asOf: string
  coverage: { news: boolean; newsPartial: boolean; filings: boolean; fallback: boolean; indexOnly: boolean }
  skipped?: number
  ambiguous?: boolean
}
export interface Reference {
  market: Market
  symbol: string
  origin: 'archive' | 'snapshot'
  kind: 'filing' | 'news'
  title: string
  day: string
  url: string
  source: string
  published: string | null
  observed: string
  level: News['level']
  subject: string
}
export type Versions = Partial<Record<Market, number>>
export interface Directory {
  versions: Versions
  groups: Listing[][]
}
export interface Timeline {
  versions: Versions
  market: Market
  symbol: string
  members: Listing[]
  asOf: string
  close: string
  today: string
  start: string
  items: Reference[][]
  archive: Partial<Record<Market, { from: string | null; to: string | null; days: number; partial: number }>>
  agenda: (Upcoming & { market: Market })[]
}

export function issuerResource<T extends { versions: Versions }>(
  key: Ref<string>,
  load: (signal: AbortSignal) => Promise<T>,
) {
  const data = shallowRef<T>()
  const issue = ref('')
  const loading = ref(false)
  const attempts = ref(0)
  const version = computed(() =>
    [home.value?.revision, ...markets.map((m) => home.value?.markets[m]?.id ?? '')].join('/'),
  )
  watch(
    [key, version, attempts],
    async (_, __, onCleanup) => {
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const { signal } = controller
      data.value = undefined
      issue.value = ''
      loading.value = true
      try {
        const value = await load(signal)
        if (!signal.aborted) data.value = value
      } catch (e) {
        if (!signal.aborted) issue.value = message(e)
      } finally {
        if (!signal.aborted) loading.value = false
      }
    },
    { immediate: true },
  )
  return { data, issue, loading, retry: () => attempts.value++ }
}

export const marked = (group: Reference[]) => group.some((r) => r.level !== 'info')
export const elsewhere = (group: Reference[], base: Market) => group.every((r) => r.market !== base)
export const later = (group: Reference[], close: string) =>
  group.every((r) => !!r.published && Date.parse(r.published) > Date.parse(close))

export function pickListing(group: Listing[], base: Market) {
  return group.find((x) => x.market === base && !x.secondary) ?? group.find((x) => !x.secondary) ?? group[0]
}
