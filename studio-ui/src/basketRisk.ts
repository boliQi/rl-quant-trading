import { missing, type SessionData } from './sessionMoves'
import { labels } from './format'

export const names = {
  equal: '平均分配',
  downside: '按下行风险',
  volatility: '按全部波动',
  manual: '自己分配',
}
export type Mode = keyof typeof names
type Preset = Exclude<Mode, 'manual'>
export interface Basket {
  pairs: number
  declines: number[]
  volatility?: number[]
  downside?: number[]
  reason?: 'coverage' | 'declines' | 'flat'
  methods: Record<Preset, number[]>
  criteria: { length: number; minimum: number; negative: number; floor: number; limit: number }
}
const sum = (v: number[]) => v.reduce((acc, x) => acc + x, 0)
const abs = Math.abs
function row(d: SessionData, i: number) {
  const daily = d.items.map((item) => item.values[i])
  const moves = daily.map((r) => (r.reason ? null : r.total))
  const why = daily
    .map((r, k) => (r.reason ? d.items[k].symbol + ' ' + missing[r.reason] : ''))
    .filter(Boolean)
  return { day: d.days[i + 1], base: d.days[i], moves, why: why.join('、') }
}
type DateRow = ReturnType<typeof row>
export function common(d: SessionData) {
  const v = d.basket
  if (d.items.length !== 5 || !v || new Set(d.items.map((x) => x.symbol)).size !== 5) return null
  const rows = d.days.slice(1).map((_, i) => row(d, i))
  const observations = rows.filter((z) => !z.why)
  const declines = d.items.map((_, i) => observations.filter((z) => z.moves[i]! < 0).length)
  const vector = (x?: number[]) =>
    Array.isArray(x) && x.length === 5 && x.every((n) => Number.isFinite(n) && n >= 0)
  if (v.pairs !== observations.length || !vector(v.declines) || declines.some((n, i) => n !== v.declines[i]))
    return null
  if (
    !v.criteria ||
    v.criteria.length !== 126 ||
    v.criteria.minimum !== 105 ||
    v.criteria.negative !== 20 ||
    v.criteria.floor !== 0.1 ||
    v.criteria.limit !== 0.3
  )
    return null
  const covered = rows.length === 126 && v.pairs >= 105
  if (covered && (!vector(v.volatility) || !vector(v.downside))) return null
  const degenerate = covered && [...v.volatility!, ...v.downside!].some((x) => x <= 1e-12)
  let reason: Basket['reason']
  if (!covered) reason = 'coverage'
  else if (Math.min(...declines) < 20) reason = 'declines'
  else if (degenerate) reason = 'flat'
  if (reason !== v.reason) return null
  for (const k of ['equal', 'volatility', 'downside'] as const) {
    const w = v.methods?.[k]
    if (!vector(w) || abs(sum(w) - 1) > 1e-9 || w.some((x) => x < 0.1 - 1e-10 || x > 0.3 + 1e-10)) return null
    if ((k === 'equal' || reason) && w.some((x) => abs(x - 0.2) > 1e-10)) return null
  }
  return { rows, stats: v, covered }
}
export function custom(parts: (number | string)[]) {
  if (
    parts.length !== 5 ||
    parts.some((x) => typeof x !== 'number' || !Number.isFinite(x) || x < 0 || x > 100)
  )
    return null
  const values = parts as number[]
  const n = sum(values)
  return n >= 0.01 ? values.map((x) => x / n) : null
}
function daily(z: DateRow, w: number[]) {
  const valid = !z.why
  const parts = z.moves.map((x, i) => (valid ? x! * w[i] : null))
  return {
    ...z,
    parts,
    equal: valid ? sum(z.moves as number[]) / 5 : null,
    value: valid ? sum(parts as number[]) : null,
  }
}
export type SampleDay = ReturnType<typeof daily>
function metrics(rows: SampleDay[], key: 'value' | 'equal') {
  const xs = rows.map((z) => z[key]!).sort((a, b) => a - b)
  const n = xs.length
  const worstCount = Math.ceil(n * 0.05)
  const avg = sum(xs) / n
  return {
    count: n,
    worstCount,
    worst: xs[0],
    tail: sum(xs.slice(0, worstCount)) / worstCount,
    volatility: Math.sqrt(sum(xs.map((x) => (x - avg) ** 2)) / (n - 1)),
    downside: Math.sqrt(sum(xs.map((x) => Math.min(0, x) ** 2)) / n),
    negative: xs.filter((x) => x < 0).length,
  }
}
export function testMix(rows: DateRow[], w: number[]) {
  const history = rows.map((z) => daily(z, w))
  const valid = history.filter((z) => z.value !== null)
  if (rows.length !== 126 || valid.length < 105) return { history, stats: null }
  const sorted = [...valid].sort((a, b) => a.value! - b.value!)
  const mine = metrics(valid, 'value')
  const equal = metrics(valid, 'equal')
  const worst = sorted.slice(0, mine.worstCount)
  const stress = w.map((_, i) => sum(worst.map((z) => z.parts[i]!)) / mine.worstCount)
  return { history, stats: { mine, equal, worst, stress } }
}
export function exportMix(d: SessionData, w: number[], mode: Mode, rows: SampleDay[]) {
  const codes = d.items.map((item) => item.symbol)
  return {
    columns: [
      '市场',
      '行情日',
      '行情版本',
      '试算方式',
      '前一交易日',
      '交易日',
      '缺口',
      '等分涨跌',
      '试算涨跌',
      ...codes.map((x) => x + ' 比例'),
      ...codes.map((x) => x + ' 涨跌'),
      ...codes.map((x) => x + ' 贡献'),
    ],
    rows: rows.map((z) => [
      labels[d.market],
      d.asOf,
      d.id,
      names[mode],
      z.base,
      z.day,
      z.why,
      z.equal,
      z.value,
      ...w,
      ...z.moves,
      ...z.parts,
    ]),
  }
}
