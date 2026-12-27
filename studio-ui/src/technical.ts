import type { Bar, Num } from './types'

export type Period = '日K' | '周K' | '月K'
export type Overlay = 'MA' | 'BOLL' | '裸K'
export type Study = 'VOL' | 'MACD' | 'KDJ' | 'RSI'
export interface Curve {
  name: string
  points: Num[]
}

// Stock exchange dates are local date strings. UTC is used only for calendar
// arithmetic so Monday boundaries don't shift with the computer's time zone.
function group(day: string, period: Period) {
  if (period === '月K') return day.slice(0, 7)
  const d = new Date(day + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
  return d.toISOString().slice(0, 10)
}

export function aggregate(bars: Bar[], period: Period) {
  if (period === '日K') return bars
  const out: Bar[] = []
  let current = ''
  for (const bar of bars) {
    const stamp = group(bar[0], period)
    if (stamp !== current) {
      out.push([...bar])
      current = stamp
    } else {
      const b = out[out.length - 1]
      b[0] = bar[0]
      b[2] = Math.max(b[2], bar[2])
      b[3] = Math.min(b[3], bar[3])
      b[4] = bar[4]
      b[5] += bar[5]
      b[6] = bar[6]
    }
  }
  return out
}

export function sma(xs: number[], n: number): Num[] {
  let total = 0
  return xs.map((x, i) => {
    total += x - (i >= n ? xs[i - n] : 0)
    return i + 1 < n ? null : total / n
  })
}
function ema(xs: number[], n: number) {
  let last = xs[0]
  return xs.map((x) => (last += ((x - last) * 2) / (n + 1)))
}
function rsi(xs: number[], n: number): Num[] {
  // Wilder average, initially seeded with n complete differences.
  let gains = 0,
    net = 0
  return xs.map((x, i) => {
    if (!i) return null
    const change = x - xs[i - 1]
    const decay = i <= n ? 1 : (n - 1) / n
    gains = gains * decay + Math.max(change, 0)
    net = net * decay + Math.abs(change)
    return i < n ? null : net ? (100 * gains) / net : 50
  })
}
export function overlays(bars: Bar[], kind: Overlay): Curve[] {
  const close = bars.map((b) => b[4])
  if (kind === '裸K') return []
  if (kind === 'MA') return [5, 10, 20, 60].map((n) => ({ name: 'MA' + n, points: sma(close, n) }))
  const mid = sma(close, 20)
  const distance = mid.map((avg, i) =>
    avg == null ? 0 : 2 * Math.sqrt(close.slice(i - 19, i + 1).reduce((v, x) => v + (x - avg) ** 2, 0) / 20),
  )
  return [
    { name: 'MID20', points: mid },
    { name: 'UP', points: mid.map((v, i) => (v == null ? null : v + distance[i])) },
    { name: 'LOW', points: mid.map((v, i) => (v == null ? null : v - distance[i])) },
  ]
}
export function indicator(bars: Bar[], kind: Study): { curves: Curve[]; histogram?: number[] } {
  const close = bars.map((b) => b[4])
  if (kind === 'VOL') {
    const volume = bars.map((b) => b[5])
    return { histogram: volume, curves: [5, 10].map((n) => ({ name: 'MA' + n, points: sma(volume, n) })) }
  }
  if (kind === 'MACD') {
    const slow = ema(close, 26),
      diff = ema(close, 12).map((x, i) => x - slow[i]),
      signal = ema(diff, 9)
    return {
      histogram: diff.map((x, i) => 2 * (x - signal[i])),
      curves: [
        { name: 'DIF', points: diff },
        { name: 'DEA', points: signal },
      ],
    }
  }
  if (kind === 'RSI') return { curves: [6, 12, 24].map((n) => ({ name: 'RSI' + n, points: rsi(close, n) })) }
  let k = 50,
    d = 50
  const curves: Curve[] = ['K', 'D', 'J'].map((name) => ({ name, points: [] }))
  close.forEach((x, i) => {
    if (i < 8) {
      curves.forEach((c) => c.points.push(null))
      return
    }
    const win = bars.slice(i - 8, i + 1)
    const hi = Math.max(...win.map((b) => b[2])),
      lo = Math.min(...win.map((b) => b[3]))
    const rsv = hi === lo ? 50 : (100 * (x - lo)) / (hi - lo)
    k = (2 * k + rsv) / 3
    d = (2 * d + k) / 3
    ;[k, d, 3 * k - 2 * d].forEach((v, j) => curves[j].points.push(v))
  })
  return { curves }
}
