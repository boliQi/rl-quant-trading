import type { Horizon, Market, Stock } from './types'

type Position = number | null
export type Pair = [Position, Position, Position, Position]
type Ranks = Record<string, Pair>
export type Snapshot = { id: number; market: Market; asOf: string; items: Stock[] }
export type RankChangeReport = {
  day: string
  days: string[]
  created: string
  distance: number
  oldVersion: boolean
  before: number
  after: number
  shared: number
  relisted: string[]
  method: string | null
  composite: Ranks
  price: Ranks | null
}
export type RankChanges = {
  id: number
  market: Market
  h: number
  asOf: string
  report: RankChangeReport | null
  reason?: 'first' | 'partial'
}
export type RankSource = 'composite' | 'price'
export const views = {
  all: '全部',
  newTop: '新进',
  lostTop: '跌出',
  remain: '留在前列',
  up: '排名上升',
  down: '排名下降',
  fresh: '仅本期有分',
  absent: '仅前期有分',
  unmatched: '代码待核',
  plans: '计划候选',
} as const
export type ShiftView = keyof typeof views
export type ShiftSort = 'before' | 'after' | 'move' | 'score' | 'change' | 'rank'
export interface ShiftItem {
  stock: Stock
  before: Position
  after: Position
  priorRank: Position
  rank: Position
  move: Position
  flag: 'newTop' | 'lostTop' | 'remain' | 'fresh' | 'absent' | 'unmatched' | 'other'
  score: Position
  change: Position
  plan: boolean
}
const positive = (n: unknown): n is number => Number.isSafeInteger(n) && Number(n) > 0
function consistent(r: RankChangeReport, ranks: Ranks) {
  const codes = Object.keys(ranks)
  const changed = new Set(r.relisted)
  if (codes.length !== r.before + r.after - r.shared - changed.size || changed.size !== r.relisted.length)
    return false
  const sizes = [r.before, r.after, r.shared, r.shared]
  if (sizes.some((n) => n > codes.length)) return false
  const seen = sizes.map((n) => new Uint8Array(n + 1))
  for (const sym of codes) {
    const row = ranks[sym]
    if (!sym || !Array.isArray(row) || row.length !== 4) return false
    const [a, b, x, y] = row
    if ((a === null && b === null) || (x === null) !== (y === null)) return false
    if (
      changed.has(sym) ? a === null || b === null || x !== null : (a !== null && b !== null) !== (x !== null)
    )
      return false
    for (let i = 0; i < 4; i++) {
      const v = row[i]
      if (v === null) continue
      if (!positive(v) || v > sizes[i] || seen[i][v]) return false
      seen[i][v] = 1
    }
  }
  if (!seen.every((row) => row.indexOf(0, 1) === -1)) return false
  // Full ranks and common ranks must describe the same ordering on both sides.
  for (const side of [0, 1]) {
    const places = new Uint32Array(r.shared + 1)
    for (const tuple of Object.values(ranks)) {
      const common = tuple[side + 2]
      if (common !== null) places[common] = tuple[side]!
    }
    for (let i = 1; i < places.length; i++) if (places[i] <= places[i - 1]) return false
  }
  return true
}

export function checkedRanks(data: RankChanges, book: Snapshot, h: Horizon, day: string, rated: number) {
  if (data.id !== book.id || data.market !== book.market || data.asOf !== book.asOf || data.h !== Number(h))
    throw Error('行情有变化，请重新加载排名')
  const r = data.report
  if (!r) {
    if (data.reason !== 'first' && data.reason !== 'partial') throw Error('未能核对排名日期')
    return data
  }
  if (
    !positive(r.distance) ||
    !positive(r.before) ||
    !positive(r.after) ||
    r.after !== rated ||
    !Number.isSafeInteger(r.shared) ||
    r.shared < 0 ||
    r.shared > Math.min(r.before, r.after) ||
    !r.days.length ||
    r.day !== (day || r.days[0]) ||
    !r.days.includes(r.day) ||
    r.days.some((x, i) => {
      if (typeof x !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(x) || x >= (i ? r.days[i - 1] : book.asOf))
        return true
      const d = new Date(x)
      return !Number.isFinite(d.getTime()) || d.toISOString().slice(0, 10) !== x
    }) ||
    !Number.isFinite(Date.parse(r.created)) ||
    !consistent(r, r.composite)
  )
    throw Error('前后两期的评分范围或排名不完整')
  if (r.price) {
    if (!r.method || !consistent(r, r.price)) throw Error('量价排名不完整')
    for (const [sym, pair] of Object.entries(r.composite)) {
      const q = r.price[sym]
      if (!q || q.some((v, i) => (v === null) !== (pair[i] === null))) throw Error('两种口径的可比范围不同')
    }
  }
  const now = new Set<string>()
  for (const s of book.items) {
    const rank = s.periodRanks?.[h === '5' ? 0 : 1]
    if (rank == null) continue
    if (
      s.market !== book.market ||
      s.date !== book.asOf ||
      rank !== r.composite[s.symbol]?.[1] ||
      now.has(s.symbol)
    )
      throw Error('名次与当前行情不一致')
    now.add(s.symbol)
  }
  if (now.size !== r.after) throw Error('尚未取得完整评分名单')
  return data
}

export function movers(
  r: RankChangeReport,
  basis: RankSource,
  threshold: number,
  h: Horizon,
  rows: Stock[],
  plans: Set<string>,
  asOf: string,
) {
  const ranks = r[basis]
  const list: ShiftItem[] = []
  if (!ranks) return list
  const cap = Math.ceil((r.shared * threshold) / 100)
  for (const stock of rows) {
    if (!Object.hasOwn(ranks, stock.symbol)) continue
    const [priorRank, rank, before, after] = ranks[stock.symbol]
    const move = before === null || after === null ? null : before - after
    const flag =
      rank === null
        ? 'absent'
        : priorRank === null
          ? 'fresh'
          : before === null || after === null
            ? 'unmatched'
            : before <= cap
              ? after <= cap
                ? 'remain'
                : 'lostTop'
              : after <= cap
                ? 'newTop'
                : 'other'
    const score = h === '5' ? stock.short : stock.long
    list.push({
      stock,
      before,
      after,
      priorRank,
      rank,
      flag,
      move,
      score: rank === null ? null : score,
      change: stock.date === asOf ? stock.change : null,
      plan: plans.has(stock.symbol),
    })
  }
  return list
}

export function inView(r: ShiftItem, k: ShiftView) {
  switch (k) {
    case 'all':
      return true
    case 'plans':
      return r.plan
    case 'up':
      return r.move !== null && r.move > 0
    case 'down':
      return r.move !== null && r.move < 0
    default:
      return r.flag === k
  }
}
export function arrangeRows(rows: ShiftItem[], key: ShiftSort, descending: boolean) {
  return [...rows].sort((a, b) => {
    const x = a[key],
      y = b[key]
    if ((x === null) !== (y === null)) return x === null ? 1 : -1
    if (x === null && y === null && (key === 'before' || key === 'after')) {
      const full = key === 'before' ? 'priorRank' : 'rank'
      const left = a[full],
        right = b[full]
      if ((left === null) !== (right === null)) return left === null ? 1 : -1
      if (left !== null && right !== null && left !== right) return descending ? right - left : left - right
    }
    if (x !== null && y !== null && x !== y) return descending ? y - x : x - y
    return (
      (a.after ?? Infinity) - (b.after ?? Infinity) ||
      (a.rank ?? Infinity) - (b.rank ?? Infinity) ||
      (a.priorRank ?? Infinity) - (b.priorRank ?? Infinity) ||
      a.stock.symbol.localeCompare(b.stock.symbol)
    )
  })
}
