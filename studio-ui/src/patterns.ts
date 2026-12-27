import type { Stock } from './types'

export const screens = [
  {
    group: '均线',
    items: [
      ['maUp', '5 日线上穿 20 日线'],
      ['maDown', '5 日线下穿 20 日线'],
      ['bull', '多头排列'],
      ['bear', '空头排列'],
    ],
  },
  {
    group: '突破',
    items: [
      ['hi20', '20 日新高'],
      ['lo20', '20 日新低'],
      ['hi63', '63 日新高'],
      ['lo63', '63 日新低'],
    ],
  },
  {
    group: '量价',
    items: [
      ['vUp', '放量上涨'],
      ['vDown', '放量下跌'],
      ['vHigh', '放量 ≥ 1.5 倍'],
      ['vLow', '缩量 ≤ 半量'],
    ],
  },
  {
    group: '强弱',
    items: [
      ['rise3', '连涨 ≥ 3 日'],
      ['fall3', '连跌 ≥ 3 日'],
      ['beat5', '5 日跑赢指数'],
      ['beat63', '63 日跑赢指数'],
    ],
  },
] as const

export const labels: Record<string, string> = Object.fromEntries(
  screens.flatMap((g) => g.items.map((pair) => [...pair])),
)
export const describePatterns = (ids: string[] | undefined) => ids?.map((id) => labels[id]).join('、') || ''

export function applyPatterns(rows: Stock[], selected: string[], any: boolean) {
  if (!selected.length) return rows
  return rows.filter((row) => {
    const has = (id: string) => row.patterns?.includes(id)
    return any ? selected.some(has) : selected.every(has)
  })
}
