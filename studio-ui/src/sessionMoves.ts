import type { Market } from './types'

export const legs = ['gap', 'session', 'total'] as const
export type Leg = (typeof legs)[number]
export const segments = { gap: '隔夜', session: '日内', total: '合计', index: '指数' }
export const missing = {
  missing: '日线缺失',
  idle: '成交不足',
  invalid: '价格异常',
  calendar: '日期不符',
  listing: '上市前后',
  conflict: '行情有分歧',
  base: '前收待核',
  pending: '收盘待核',
}
export type Problem = keyof typeof missing
type Changes = Record<Leg, number>
type Good = Changes & { adjusted: boolean; verified: boolean; reason?: never }
type Move = Good | { reason: Problem }
export type Series = { name: string; values: Move[] }
export type Instrument = Series & {
  symbol: string
  source: string | null
  impact?: import('./marketImpact').Fit
}
export type SessionData = {
  id: number
  market: Market
  asOf: string
  days: string[]
  items: Instrument[]
  index: Series
  basket?: import('./basketRisk').Basket | null
}
export type Totals = Changes & { index: number | null }
type Step = {
  day: string
  previous: string
  note: string
  daily: Totals | null
  running: Totals | null
}
export type Profile = {
  item: Instrument
  covered: boolean
  full: boolean
  count: number
  comparable: number
  adjusted: number
  checked: number
  validFirst: string
  validLast: string
  history: Step[]
  accumulated: Totals | null
}
export function validate(data: SessionData, market: Market, version: number, symbols: string[]) {
  const len = data.days.length
  if (
    data.id !== version ||
    data.market !== market ||
    data.days[len - 1] !== data.asOf ||
    data.items.length !== symbols.length ||
    data.items.some((v, i) => v.symbol !== symbols[i]) ||
    len < 2 ||
    len > 127 ||
    data.days.some((d, i) => i && d <= data.days[i - 1]) ||
    [data.index, ...data.items].some(
      (s) =>
        s.values.length !== len - 1 ||
        s.values.some((row) =>
          row.reason
            ? !(row.reason in missing)
            : legs.some((k) => !Number.isFinite(row[k]) || row[k] <= -1) ||
              Math.abs((1 + row.gap) * (1 + row.session) - 1 - row.total) > 1e-7,
        ),
    )
  ) {
    throw new Error('行情版本或日线不一致，请重试或重新打开涨跌拆解')
  }
}
export function profile(data: SessionData, item: Instrument, n: number): Profile {
  const days = data.days.slice(-n - 1)
  const values = item.values.slice(-n)
  const market = data.index.values.slice(-n)
  const result: Step[] = []
  let count = 0,
    matched = 0,
    adjusted = 0,
    checked = 0,
    first = '',
    last = ''
  const cum = { gap: 1, session: 1, total: 1, index: 1 }
  for (const [i, v] of values.entries()) {
    const day = days[i + 1],
      previous = days[i],
      q = market[i]
    if (v.reason) {
      result.push({ day, previous, note: missing[v.reason], daily: null, running: null })
      continue
    }
    count++
    if (v.adjusted) adjusted++
    if (v.verified) checked++
    first ||= day
    last = day
    for (const k of legs) cum[k] *= 1 + v[k]
    if (!q.reason) {
      matched++
      cum.index *= 1 + q.total
    }
    const daily = { gap: v.gap, session: v.session, total: v.total, index: q.reason ? null : q.total }
    const note = [v.adjusted ? '复权变化' : '', v.verified ? '有报价核对' : '', q.reason ? '指数缺价' : '']
      .filter(Boolean)
      .join(' · ')
    result.push({
      day,
      previous,
      note,
      daily,
      running: {
        gap: cum.gap - 1,
        session: cum.session - 1,
        total: cum.total - 1,
        index: matched === count ? cum.index - 1 : null,
      },
    })
  }
  // Avoid comparing a shorter listing with a full interval. Never impute gaps.
  const covered = values.length === n && count >= n * 0.9
  const valid = result.filter((r) => r.running)
  const accumulated = covered ? (valid.at(-1)?.running ?? null) : null
  if (!covered) for (const r of result) r.running = null
  if (matched !== count) for (const r of result) if (r.running) r.running.index = null
  return {
    item,
    covered,
    full: count === n,
    count,
    comparable: matched,
    checked,
    adjusted,
    validFirst: first,
    validLast: last,
    history: result,
    accumulated,
  }
}
