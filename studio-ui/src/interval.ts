import type { Bar } from './types'
import type { Bounds } from './tape'

export function barAt(x: number, view: Bounds, count: number) {
  const position = Math.floor((x / view.width) * (1 + view.to - view.from))
  return Math.min(count - 1, view.to, Math.max(0, view.from, view.from + position))
}

export function selectDates(bars: Bar[], start: string, end: string) {
  if (!start || !end || end < start) return
  const from = bars.findIndex((bar) => bar[0] >= start)
  if (from === -1 || bars[from][0] > end) return
  const next = bars.findIndex((bar) => bar[0] > end)
  return { from, to: next < 0 ? bars.length - 1 : next - 1 }
}

function change(value: Bar[6], base: Bar[6]) {
  return base != null && value != null && base > 0 && value > 0 ? value / base - 1 : null
}

export function measure(bars: Bar[], from: number, to: number, useFirst = false) {
  if (!bars[from] || !bars[to] || from > to) return
  const first = bars[from],
    last = bars[to]
  const basis = useFirst ? first : bars[from - 1]
  const gain = change(last[4], basis?.[4] ?? null)
  const reference = change(last[6], basis?.[6] ?? null)
  let peak = basis ?? first,
    valley = peak,
    highWater = peak,
    low = first,
    high = first
  let drawdown = 0,
    volume = 0,
    rising = 0,
    falling = 0,
    even = 0
  let best: { at: string; value: number } | undefined, worst: typeof best
  const rows = []
  for (let i = from; i <= to; i++) {
    const bar = bars[i]
    const move = change(bar[4], bars[i - 1]?.[4] ?? null)
    if (move != null) {
      if (move > 0) rising++
      else if (move < 0) falling++
      else even++
      if (!best || move > best.value) best = { at: bar[0], value: move }
      if (!worst || move < worst.value) worst = { at: bar[0], value: move }
    }
    volume += bar[5]
    if (bar[2] > high[2]) high = bar
    if (bar[3] < low[3]) low = bar
    if (bar[4] >= highWater[4]) highWater = bar
    const dip = bar[4] / highWater[4] - 1
    if (dip < drawdown) {
      peak = highWater
      valley = bar
      drawdown = dip
    }
    rows.push({
      bar,
      move,
      dip,
      running: change(bar[4], basis?.[4] ?? null),
      benchmark: change(bar[6], basis?.[6] ?? null),
    })
  }
  const recovery =
    drawdown < 0 ? rows.find(({ bar }) => bar[0] > valley[0] && bar[4] >= peak[4])?.bar[0] : undefined
  return {
    first,
    last,
    basis,
    gain,
    reference,
    relative: gain != null && reference != null ? gain - reference : null,
    amplitude: basis?.[4] > 0 ? (high[2] - low[3]) / basis[4] : null,
    drawdown,
    peak,
    valley,
    recovery,
    low,
    high,
    volume,
    rising,
    falling,
    even,
    best,
    worst,
    rows,
  }
}
