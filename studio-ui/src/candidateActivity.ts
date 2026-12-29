import { computed, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'
import { api } from './api'
import type { Lens } from './candidateRisk'
import { csv } from './data'
import { active, horizon, market, message, version } from './state'
import { amount, pct } from './format'
import type { Basket, Market, Num } from './types'

export type FundingRow = [number, number, number?]
export type Funding = {
  symbol: string
  latest: Num
  short: Num
  long: Num
  percentile: Num
  n: number
  series: (FundingRow | null)[]
}
export type FundingTable = {
  id: number
  market: Market
  asOf: string
  h: number
  day: string
  days: string[]
  items: Funding[]
  source: string
  url: string
  fetched: string
  partial: string
  breaks: number
  adjacent: boolean[]
  old: boolean
}

export const basis = {
  cn: {
    title: '融资融券',
    primary: '融资余额',
    secondary: '融资净买入',
    third: '融资买入',
    unit: '元',
    secondUnit: '元',
    heading: ['融资余额', '5 日净买', '20 日净买', '历史分位'],
    periods: [20, 60, 250],
    minimum: 60,
    detail: '近 5、20 个交易日分别累计融资买入减偿还，单位为元。分位按本股融资余额计算。',
  },
  hk: {
    title: '申报淡仓',
    primary: '申报股数',
    secondary: '申报金额',
    third: '',
    unit: '股',
    secondUnit: '港元',
    heading: ['申报股数', '4 周变化', '13 周变化', '历史分位'],
    periods: [4, 13, 52],
    minimum: 13,
    detail:
      '与 4 周、13 周前的申报股数比较。缺报不能推断为零，公司行动也会影响股数。分位按本股申报股数计算。',
  },
  us: {
    title: '场外卖空',
    primary: '卖空占比',
    secondary: '卖空成交',
    third: '场外成交',
    unit: '%',
    secondUnit: '股',
    heading: ['卖空占比', '近 5 日', '此前 20 日', '历史分位'],
    periods: [20, 60, 250],
    minimum: 60,
    detail:
      '用最近 5 日和再往前 20 日各自的卖空量除以同期报告成交量。仅覆盖 FINRA 相关场外成交，不能推算空头持仓。分位按本股单日占比计算。',
  },
} as const

export function fundingValue(m: Market, k: number, x: Num, precision = 1) {
  if (x == null) return '—'
  if (k === 3) return pct(x, 0, false, false)
  if (m === 'us' || (m === 'hk' && k > 0)) return pct(x, precision, true, m === 'hk')
  return (m === 'cn' && k > 0 && x > 0 ? '+' : '') + amount(x, precision).replaceAll(' ', '')
}

export function consistent(data: FundingTable, symbols: string[]) {
  const { items, days, market: m } = data
  const valid = (v: unknown) => typeof v === 'number' && Number.isFinite(v)
  return (
    data.adjacent.length === Math.max(0, days.length - 1) &&
    data.adjacent.every((a) => typeof a === 'boolean') &&
    days.length <= basis[m].periods[2] &&
    (days[0] || '') === data.day &&
    days.every((d, i) => d <= data.asOf && /^\d{4}-\d{2}-\d{2}$/.test(d) && (!i || days[i - 1] > d)) &&
    items.length === symbols.length &&
    items.every(
      (a, i) =>
        a.symbol === symbols[i] &&
        a.series.length === days.length &&
        a.series.every((row) => row === null || (row.length === (m === 'hk' ? 2 : 3) && row.every(valid))) &&
        a.n === a.series.filter(Boolean).length &&
        a.latest === (a.series[0]?.[0] ?? null) &&
        [a.short, a.long, a.percentile].every((x) => x === null || valid(x)) &&
        (a.percentile === null ||
          (a.latest !== null && a.n >= basis[m].minimum && a.percentile >= 0 && a.percentile <= 1)),
    )
  )
}

export function useCandidateActivity(basket: ComputedRef<Basket>, lens: Ref<Lens>) {
  const result = shallowRef<FundingTable>()
  const busy = ref(false),
    error = ref(''),
    attempt = ref(0)
  const cache = new Map<string, FundingTable>()
  const symbols = computed(() => (basket.value?.items || []).map((x) => x.symbol))
  const key = computed(() =>
    lens.value === 'activity'
      ? [market.value, version.value, active.value?.asOf, horizon.value, ...symbols.value].join('|')
      : '',
  )
  watch(
    [key, attempt],
    async ([id], _, cleanup) => {
      result.value = undefined
      error.value = ''
      busy.value = false
      const m = market.value,
        v = version.value,
        h = horizon.value,
        codes = symbols.value,
        asOf = active.value?.asOf
      if (!id || !v || !codes.length) return
      if (cache.has(id)) {
        result.value = cache.get(id)
        return
      }
      const ctrl = new AbortController()
      cleanup(() => ctrl.abort())
      busy.value = true
      try {
        const data = await api.candidateActivity(
          { m, h, version: String(v), symbols: codes.join(',') },
          ctrl.signal,
        )
        if (ctrl.signal.aborted || id !== key.value) return
        if (
          data.id !== v ||
          data.market !== m ||
          data.asOf !== asOf ||
          data.h !== Number(h) ||
          !consistent(data, codes)
        )
          throw new Error('资金资料与当前名单不一致，请重新读取')
        result.value = data
        if (cache.size >= 6) cache.clear()
        cache.set(id, data)
      } catch (e) {
        if (!ctrl.signal.aborted && id === key.value) error.value = message(e)
      } finally {
        if (!ctrl.signal.aborted && id === key.value) busy.value = false
      }
    },
    { immediate: true },
  )
  function download() {
    const r = result.value
    if (!r?.days.length || !consistent(r, symbols.value)) return
    const meta = basis[r.market]
    const unit = r.market === 'cn' ? '元' : '%'
    const rows = r.items.flatMap((q, i) =>
      q.series.map((values, j) => [
        r.market,
        r.asOf,
        r.h,
        i + 1,
        q.symbol,
        basket.value.items[i].name,
        r.days[j],
        values ? '已匹配' : '无记录',
        values?.[0],
        values?.[1],
        ...(meta.third ? [values?.[2]] : []),
        j ? null : q.short,
        j ? null : q.long,
        j ? null : q.percentile,
        q.n,
        r.days.length,
        r.source,
        r.fetched,
        r.url,
      ]),
    )
    csv(
      '候选资金-' + r.market + '-' + r.asOf + '-' + r.h + '日',
      [
        '市场',
        '行情截至',
        '持有交易日',
        '计划位次',
        '代码',
        '名称',
        '统计日',
        '资料',
        meta.primary + '（' + meta.unit + '）',
        meta.secondary + '（' + meta.secondUnit + '）',
        ...(meta.third ? [meta.third + '（' + meta.secondUnit + '）'] : []),
        meta.heading[1] + '（' + unit + '）',
        meta.heading[2] + '（' + unit + '）',
        '本股历史分位（小数）',
        '有记录期数',
        '总期数',
        '来源',
        '本期文件采集时间',
        '本期链接',
      ],
      rows,
    )
  }
  return { result, busy, error, retry: () => attempt.value++, download }
}
