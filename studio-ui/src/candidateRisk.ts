import { computed, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'
import { api } from './api'
import { csv } from './data'
import { market, version, horizon, active } from './state'
import type { Basket, Market, Num, Plan } from './types'

export type Lens = 'price' | 'risk' | 'activity' | 'evidence'
export const lenses = { price: '行情', risk: '风险', activity: '资金', evidence: '资料' } as const
export type Scope = 1 | 3 | 5
export type Values = [number, number, number]
export type Window = [string, string, string]
interface RiskItem {
  symbol: string
  vol: Num
  percentile: Num
  reason: string
  first: string | null
  planned: number
  series: (Values | null)[]
}
export interface Response {
  id: number
  market: Market
  asOf: string
  h: number
  years: Scope
  benchmark: string
  cost: number
  extra: number
  dates: Window[]
  common: number[]
  rated: number
  medianVol: Num
  items: RiskItem[]
}
type Slice = { date: Window; net: number; index: number; both: boolean }
function median(numbers: number[]) {
  const sorted = numbers.slice().sort((a, b) => a - b)
  return sorted.length
    ? (sorted[Math.floor((sorted.length - 1) / 2)] + sorted[Math.floor(sorted.length / 2)]) / 2
    : null
}
function average(numbers: number[]) {
  return numbers.length ? numbers.reduce((a, b) => a + b, 0) / numbers.length : null
}
export function profile(data: Response, item: RiskItem, paired: boolean, stress: boolean) {
  const common = new Set(data.common)
  const values: Slice[] = []
  item.series.forEach((v, i) => {
    if (v && (!paired || common.has(i))) {
      const net = v[stress ? 1 : 0]
      values.push({ date: data.dates[i], net, index: v[2], both: net > Math.max(0, v[2]) })
    }
  })
  const all = values.map((v) => v.net)
  const wins = all.filter((n) => n > 0)
  const down = all.filter((n) => n <= 0)
  const both = values.filter((v) => v.both).length
  const min = values.reduce<Slice | undefined>((a, r) => (!a || a.net > r.net ? r : a), undefined)
  return {
    ...item,
    values,
    n: values.length,
    total: item.series.filter(Boolean).length,
    median: median(all),
    adverse: min?.net ?? null,
    worst: min?.date,
    positive: wins.length,
    gain: average(wins),
    decline: average(down),
    both,
    rate: values.length ? both / values.length : null,
  }
}
export type RiskRow = ReturnType<typeof profile>
function matched(r: Response, syms: string[]) {
  if (
    !Number.isFinite(r.cost) ||
    !Number.isFinite(r.extra) ||
    r.cost < 0 ||
    r.extra < 0 ||
    r.items.length !== syms.length ||
    !r.items.every(
      (v, i) =>
        v.symbol === syms[i] &&
        v.series.length === r.dates.length &&
        (v.percentile == null || (Number.isFinite(v.percentile) && v.percentile >= 0 && v.percentile <= 1)) &&
        (v.vol == null || (Number.isFinite(v.vol) && v.vol >= 0)) &&
        v.planned >= v.series.filter(Boolean).length,
    )
  )
    return false
  const shared: number[] = []
  for (let i = 0; i < r.dates.length; i++) {
    const [a, b, c] = r.dates[i]
    if (!(a < b && b <= c && c <= r.asOf) || (i && r.dates[i - 1][0] >= a)) return false
    const sample = r.items.map((k) => k.series[i]).filter((v): v is Values => v != null)
    if (
      !sample.length ||
      sample.some(
        (x) => x.length !== 3 || x.some((n) => !Number.isFinite(n)) || x[1] > x[0] || x[2] !== sample[0][2],
      )
    )
      return false
    if (sample.length === r.items.length) shared.push(i)
  }
  return shared.length === r.common.length && shared.every((v, i) => v === r.common[i])
}
export function useCandidateRisk(basket: ComputedRef<Basket>, lens: Ref<Lens>) {
  const years = ref<Scope>(5)
  const paired = ref(true),
    stress = ref(true)
  const response = shallowRef<Response>()
  const attempt = ref(0),
    busy = ref(false),
    error = ref('')
  const cache = new Map<string, Response>()
  const symbols = computed(() => (basket.value?.items || []).map((p) => p.symbol))
  const key = computed(() =>
    lens.value === 'risk'
      ? [market.value, version.value, active.value?.asOf, horizon.value, years.value, ...symbols.value].join(
          '|',
        )
      : '',
  )
  watch(
    [key, attempt],
    async ([id], _, cleanup) => {
      response.value = undefined
      error.value = ''
      busy.value = false
      const m = market.value,
        v = version.value,
        h = horizon.value,
        y = years.value,
        syms = symbols.value,
        day = active.value?.asOf
      if (!id || !v || !syms.length) return
      const saved = cache.get(id)
      if (saved) {
        response.value = saved
        return
      }
      const ctrl = new AbortController()
      cleanup(() => ctrl.abort())
      busy.value = true
      try {
        const r = await api.candidateRisk(
          { m, version: String(v), h, years: String(y), symbols: syms.join(',') },
          ctrl.signal,
        )
        if (ctrl.signal.aborted || id !== key.value) return
        if (
          r.id !== v ||
          r.market !== m ||
          r.h !== Number(h) ||
          r.asOf !== day ||
          r.years !== y ||
          !matched(r, syms)
        )
          throw new Error('名单或行情已变化，请刷新后再试')
        response.value = r
        if (cache.size >= 6) cache.delete(cache.keys().next().value!)
        cache.set(id, r)
      } catch (e) {
        if (!ctrl.signal.aborted) error.value = e instanceof Error ? e.message : '未取得可比区间'
      } finally {
        if (!ctrl.signal.aborted) busy.value = false
      }
    },
    { immediate: true },
  )
  const summaries = computed(() =>
    (response.value?.items || []).map((v) => profile(response.value!, v, paired.value, stress.value)),
  )
  function download(items: Plan[]) {
    const r = response.value
    if (!r || !summaries.value.some((row) => row.n)) return
    const names = Object.fromEntries(items.map((p) => [p.symbol, p.name]))
    const rows = summaries.value.flatMap((q, i) =>
      q.values.map((x) => [
        r.market,
        r.asOf,
        r.h,
        r.years,
        paired.value ? '共同日期' : '各自日期',
        r.cost + (stress.value ? r.extra : 0),
        i + 1,
        q.symbol,
        names[q.symbol],
        q.vol,
        q.percentile,
        q.planned,
        q.total,
        ...x.date,
        x.net,
        r.benchmark,
        x.index,
        x.both ? '是' : '否',
      ]),
    )
    csv(
      '历史区间-' + r.market + '-' + r.asOf + '-' + r.h + '日',
      [
        '市场',
        '行情截止',
        '持有交易日',
        '回看年数',
        '日期范围',
        '往返成本基点',
        '原位次',
        '代码',
        '名称',
        '20日年化波动',
        '同市场波动分位',
        '原区间数',
        '可核对区间数',
        '观察日',
        '开盘日',
        '结束日',
        '净变动',
        '价格指数',
        '指数变动',
        '净赚且跑赢指数',
      ],
      rows,
    )
  }
  return { years, paired, stress, response, busy, error, summaries, download, retry: () => attempt.value++ }
}
