import type { Stock, Market } from './types'

export type RankingBasis = 'composite' | 'blend'
export type RankingPick = 'all' | 'both' | 'short' | 'long' | 'plans' | number
export type RankKey = 'short' | 'long' | 'gap' | 'price' | 'change' | 'sum'
export type DualRow = {
  stock: Stock
  short: number
  long: number
  sum: number
  cell: number
  gap: number
  planned: string
}

export const captions = ['前 20%', '20–40%', '40–60%', '60–80%', '后 20%']
export const modes = { composite: '综合排名', blend: '量价融合' }
export const options = {
  all: '全部',
  both: '两期前 20%',
  short: '短期靠前',
  long: '长期靠前',
  plans: '计划候选',
} as const

export function rankGroup(rank: number, n: number) {
  return Math.floor(((rank - 1) * 5) / n)
}
export function rangeLabel(i: number, n: number) {
  const a = 1 + Math.ceil((i * n) / 5),
    b = Math.ceil(((i + 1) * n) / 5)
  return a === b ? '第 ' + a + ' 名' : '第 ' + a + '–' + b + ' 名'
}
export function checkPool(stocks: Stock[], market: Market, asOf: string, rated: number) {
  const ratedRows = stocks.filter((s) => s.short != null || s.long != null || !!s.periodRanks)
  if (
    !Number.isSafeInteger(rated) ||
    rated < 5 ||
    ratedRows.length !== rated ||
    ratedRows.some(
      (s) =>
        s.date !== asOf ||
        s.market !== market ||
        !s.symbol ||
        !Number.isFinite(s.short) ||
        !Number.isFinite(s.long),
    ) ||
    new Set(ratedRows.map((s) => s.symbol)).size !== rated
  )
    return null
  const valid = (j: number) => {
    const seen = new Uint8Array(rated)
    for (const s of ratedRows) {
      const k = s.periodRanks?.[j]
      if (k == null || !Number.isSafeInteger(k) || k < 1 || k > rated || seen[k - 1]) return false
      seen[k - 1] = 1
    }
    return true
  }
  if (!valid(0) || !valid(1)) return null
  return { size: rated, blend: valid(2) && valid(3) }
}

export function arrange(
  stocks: Stock[],
  n: number,
  basis: RankingBasis,
  shorts: Set<string>,
  longs: Set<string>,
) {
  const a = basis === 'composite' ? 0 : 2
  const rows: DualRow[] = []
  const cells = Array(25).fill(0) as number[]
  for (const stock of stocks) {
    const short = stock.periodRanks?.[a],
      long = stock.periodRanks?.[a + 1]
    if (short == null || long == null) continue
    const cell = rankGroup(long, n) * 5 + rankGroup(short, n)
    const s = shorts.has(stock.symbol),
      l = longs.has(stock.symbol)
    cells[cell]++
    rows.push({
      stock,
      short,
      long,
      gap: Math.abs(short - long),
      sum: short + long,
      cell,
      planned: s && l ? '两期' : s ? '5 日' : l ? '63 日' : '',
    })
  }
  return { rows, cells }
}

export function subsetFor(pick: RankingPick, row: DualRow) {
  if (typeof pick === 'number') return row.cell === pick
  if (pick === 'both') return row.cell === 0
  if (pick === 'short') return row.cell % 5 === 0 && row.cell >= 10
  if (pick === 'long') return row.cell >= 2 && row.cell < 5
  if (pick === 'plans') return !!row.planned
  return true
}

export function sortDual(rows: DualRow[], field: RankKey, ascending: boolean) {
  const number = (v: DualRow) => (field === 'price' || field === 'change' ? v.stock[field] : v[field])
  return [...rows].sort((a, b) => {
    const x = number(a),
      y = number(b)
    const diff =
      x == null || y == null ? Number(x == null) - Number(y == null) : (ascending ? 1 : -1) * (x - y)
    return diff || a.sum - b.sum || a.short - b.short || a.stock.symbol.localeCompare(b.stock.symbol)
  })
}
