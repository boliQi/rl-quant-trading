import { missing, type Instrument, type SessionData } from './sessionMoves'

export type Fit = { pairs: number } & (
  | { reason: 'coverage' }
  | { reason: 'flat' }
  | { beta: number; stockVol: number; residualVol: number; explained: number; reason?: never }
)
export const windows = [5, 20, 63, 126] as const
export type Window = (typeof windows)[number]
type Display = { stock: number; market: number; estimate: number; gap: number }
type Pair = {
  day: string
  previous: string
  equity: number | null
  index: number | null
  warning: string
  total: Display | null
}

function checked(data: SessionData, item: Instrument) {
  const fit = item.impact
  if (!fit) return null
  const n = item.values.reduce((count, v, i) => count + Number(!v.reason && !data.index.values[i].reason), 0)
  if (n !== fit.pairs || !Number.isInteger(n) || n < 0 || n > 126) return null
  if (fit.reason === 'coverage') return n < 105 || item.values.length < 126 ? fit : null
  if (n < 105 || item.values.length !== 126) return null
  if (fit.reason === 'flat') return fit
  if (fit.reason !== undefined) return null
  if (
    ![fit.beta, fit.stockVol, fit.residualVol, fit.explained].every(Number.isFinite) ||
    !(fit.stockVol > 0 && fit.residualVol >= 0 && fit.explained >= 0 && fit.explained <= 1) ||
    Math.abs(1 - (fit.residualVol / fit.stockVol) ** 2 - fit.explained) > 1e-7
  )
    return null
  return fit
}
export function attribution(data: SessionData, item: Instrument, n: Window) {
  const fit = checked(data, item)
  const bars = item.values.slice(-n),
    market = data.index.values.slice(-n)
  const days = data.days.slice(-n - 1)
  const matched = bars.reduce((k, x, i) => k + Number(!x.reason && !market[i].reason), 0)
  const reason = !fit
    ? '本期缺少可核对的估计数据'
    : fit.reason === 'flat'
      ? '个股或指数变化太小，无法估计'
      : fit.reason === 'coverage'
        ? '需要 126 个交易日的日历，其中至少 105 日可比'
        : matched * 10 < n * 9 || bars.length !== n
          ? '所选区间内可比交易日不足九成'
          : ''
  const valid = fit && !fit.reason ? fit : null
  let y = 0,
    x = 0,
    last: Display | null = null,
    overflow = false
  const history: Pair[] = bars.map((v, i) => {
    const m = market[i],
      pair = {
        previous: days[i],
        day: days[i + 1],
        equity: v.reason ? null : v.total,
        index: m.reason ? null : m.total,
      }
    if (v.reason || m.reason) {
      const why = [
        v.reason ? '个股' + missing[v.reason] : '',
        m.reason ? '指数' + missing[m.reason] : '',
      ].filter(Boolean)
      return { ...pair, warning: why.join('、'), total: null }
    }
    if (!valid || reason) return { ...pair, total: null, warning: reason }
    x += Math.log1p(m.total)
    y += Math.log1p(v.total)
    const stock = Math.expm1(y),
      marketMove = Math.expm1(x),
      estimate = Math.expm1(valid.beta * x),
      gap = stock - estimate
    if (![stock, marketMove, estimate, gap].every((z) => Number.isFinite(z * 100))) {
      overflow = true
      return { ...pair, total: null, warning: '变动超出计算范围' }
    }
    last = { stock, market: marketMove, estimate, gap }
    return { ...pair, warning: '', total: last }
  })
  if (overflow) for (const row of history) row.total = null
  return {
    item,
    fit: valid,
    days,
    pairs: fit?.pairs,
    history,
    matched,
    full: matched === n,
    reason: overflow ? '变动超出计算范围' : reason,
    total: overflow ? null : (last as Display | null),
  }
}
export type Result = ReturnType<typeof attribution>
export function exportImpact(data: SessionData, items: Result[], n: Window) {
  const columns = [
    '市场',
    '代码',
    '名称',
    '行情版本',
    '截至',
    '基准',
    '个股来源',
    '区间交易日',
    '区间有效日',
    '126日有效日',
    '斜率β',
    '日波动',
    '扣大盘后日波动',
    '拟合优度',
    '前值日期',
    '日期',
    '个股当日',
    '指数当日',
    '可比累计个股',
    '可比累计指数',
    '按大盘估计累计',
    '个股减估计(小数)',
    '说明',
  ]
  return {
    columns,
    rows: items.flatMap((r) =>
      r.history.map((x) => [
        data.market,
        r.item.symbol,
        r.item.name,
        data.id,
        data.asOf,
        data.index.name,
        r.item.source,
        n,
        r.matched,
        r.pairs,
        r.fit?.beta,
        r.fit?.stockVol,
        r.fit?.residualVol,
        r.fit?.explained,
        x.previous,
        x.day,
        x.equity,
        x.index,
        x.total?.stock,
        x.total?.market,
        x.total?.estimate,
        x.total?.gap,
        x.warning,
      ]),
    ),
  }
}
