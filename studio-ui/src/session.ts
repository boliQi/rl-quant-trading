import type { Intraday, Num } from './types'

export interface Sample {
  day: string
  time: string
  label: string
  price: Num
  volume: Num
  average: Num
  up: boolean
  divider?: boolean
  caption?: string
}

/** Keep true gaps, reset the sampled price average each session and never fill overnight. */
export function samples(data: Intraday): Sample[] {
  const result: Sample[] = []
  for (const [i, day] of data.days.entries()) {
    let shares = 0,
      turnover = 0,
      previous = data.days[i - 1]?.close || data.base
    if (i)
      result.push({
        label: 'gap' + i,
        day: day.day,
        time: '',
        price: null,
        volume: null,
        average: null,
        up: false,
        divider: true,
      })
    for (const [j, [clock, value, vol]] of day.points.entries()) {
      if (value !== null && vol !== null && vol > 0) {
        shares += vol
        turnover += value * vol
      }
      const timeLabel = day.day.slice(5).replace('-', '/') + ' ' + clock
      const caption =
        data.days.length > 1
          ? j === Math.floor(day.points.length / 2)
            ? day.day.slice(5).replace('-', '/')
            : ''
          : j === 0 ||
              j === day.points.length - 1 ||
              ['10:30', '11:30', '12:30', '13:30', '14:30', '15:30'].includes(clock)
            ? clock
            : ''
      result.push({
        day: day.day,
        time: clock,
        label: timeLabel,
        price: value,
        volume: vol,
        average: value !== null && shares > 0 ? turnover / shares : null,
        up: value !== null && value >= previous,
        caption,
      })
      if (value !== null) previous = value
    }
  }
  return result
}
