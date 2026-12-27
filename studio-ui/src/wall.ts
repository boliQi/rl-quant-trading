import type { Bar, IndexData } from './types'
import { sma } from './technical'

export interface WallItem {
  symbol: string
  name: string
  color: string
  bars: Bar[]
}

export function alignCandles(item: WallItem, sessions: IndexData['series']) {
  const history = item.bars
  const lookup = new Map(history.map((bar, i) => [bar[0], i]))
  const closes = history.map((bar) => bar[4])
  const fast = sma(closes, 5),
    slow = sma(closes, 20)
  const start = lookup.get(sessions[0]?.[0])
  const initial = start == null ? null : history[start][4]
  const base = sessions[0]?.[1]
  return sessions.map(([day, index], i) => {
    const idx = lookup.get(day)
    const bar = idx != null ? history[idx] : null
    const prior = idx != null && idx > 0 ? history[idx - 1] : null
    const change =
      bar && prior && i > 0 && prior[0] === sessions[i - 1][0] && prior[4] > 0 ? bar[4] / prior[4] - 1 : null
    const market = base > 0 && index > 0 ? index / base - 1 : null
    const rate = bar && initial && initial > 0 ? bar[4] / initial - 1 : null
    const line = market != null && initial && initial > 0 ? initial * (1 + market) : null
    return {
      day,
      bar,
      change,
      rate,
      market,
      line,
      excess: market != null && rate != null ? rate - market : null,
      ma5: idx != null ? fast[idx] : null,
      ma20: idx != null ? slow[idx] : null,
    }
  })
}

export const plotLeft = 8,
  plotRight = 64
export function slot(x: number, width: number, count: number) {
  const visible = width - plotLeft - plotRight
  if (count <= 0 || visible <= 0 || x < plotLeft || x > width - plotRight) return undefined
  return Math.min(count - 1, Math.floor(((x - plotLeft) / visible) * count))
}
