import { computed, shallowRef, watch, type ComputedRef } from 'vue'
import { api } from './api'
import { horizon, market, version } from './state'
import type { Basket } from './types'
import {
  boardEdition,
  counts,
  editions,
  evidenceLabel,
  openingPrice,
  outcomes,
  sources,
  type Review,
  type OpeningResponse,
} from './opening'

export function useBoardOpening(basket: ComputedRef<Basket>, expired: ComputedRef<boolean>) {
  const saved = shallowRef<OpeningResponse | null>()
  const day = computed(() => basket.value?.items[0]?.asOf)
  let read: AbortController | undefined
  // Read local evidence only. Network quotes always require an explicit action.
  watch(
    [market, horizon, version, expired, day],
    async (_, __, onCleanup) => {
      saved.value = undefined
      if (!expired.value || !version.value || !day.value) return
      const req = new AbortController()
      read = req
      onCleanup(() => req.abort())
      try {
        const data = await api.opening(market.value, horizon.value, version.value, '', false, req.signal)
        if (!req.signal.aborted) saved.value = data.id === version.value ? data : null
      } catch {
        if (!req.signal.aborted) saved.value = null
      }
    },
    { immediate: true },
  )
  function reviewed(data: Review) {
    if (!expired.value || data.id !== version.value || data.day !== day.value) return
    read?.abort()
    saved.value = data
  }
  const board = computed(() => {
    if (!expired.value) return
    const data = saved.value
    if (!data || !('lists' in data) || data.id !== version.value || data.day !== day.value) return
    const edition = boardEdition(data, basket.value.items)
    if (!edition) return
    const rows = data.lists[edition]!.items
    const totals = counts(rows)
    const cells = rows.map((p) => {
      const note = evidenceLabel(p, data.source)
      const warning = [
        'conflict',
        'adjusted',
        'blocked',
        'bad',
        'inactive',
        'absent',
        'range',
        'repeated',
      ].includes(p.result)
      const label = outcomes[p.result]
      const value = p.open == null ? '' : openingPrice(p.open, market.value)
      const role = p.funded ? '原模拟' : '仅观察'
      const tip = [editions[edition], role, label, value, note || (value ? sources[data.source] : '')]
        .filter(Boolean)
        .join(' · ')
      return { warning, tip, label, value, role }
    })
    const conflict = rows.filter((p) => p.result === 'conflict').length
    const paired = rows.filter(
      (p) => p.open != null && p.evidence?.quote != null && p.evidence?.daily != null,
    ).length
    const status = conflict
      ? '报价冲突 ' + conflict + ' 只'
      : paired
        ? '两处相符 ' + paired + ' 只'
        : totals.known
          ? '已核价 ' + totals.known + '/' + rows.length
          : '待核开盘价'
    const role = totals.funded ? '原模拟 ' + totals.funded + ' 只' : '全部仅观察'
    const message = editions[edition] + ' · ' + role + ' · ' + status
    const within = totals.funded ? totals.eligible : rows.filter((p) => p.result === 'inside').length
    const unknown = totals.funded ? totals.unknown : rows.length - totals.known
    const summary =
      (totals.funded ? '原模拟' : '观察项') +
      '区间内 ' +
      within +
      ' 只' +
      (unknown ? '，待核 ' + unknown + ' 只' : '')
    return { edition, cells, message, summary, known: totals.known }
  })
  const notice = computed(() => {
    if (board.value) return board.value.message
    const data = saved.value
    if (data === null) return '暂时无法读取留档，可打开核对重试'
    if (!data) return '正在查阅盘前留档'
    if (!('lists' in data) || data.day !== day.value) return '本期无盘前留档，仅显示当前筛选结果'
    return '当前筛选与盘前留档不一致，请以核对页为准'
  })
  return { board, notice, reviewed }
}
