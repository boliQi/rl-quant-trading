import type { Horizon, Market } from './types'
import { labels } from './format'

export const kinds = {
  open: '开盘观察',
  first: '首日收盘核对',
  review: '首次复核',
  second: '二次复核',
  expiry: '到期复盘',
} as const
export const states = {
  scheduled: '未到时间',
  opened: '开盘已过',
  empty: '无候选',
  waiting: '待更新行情',
  provisional: '收盘待定',
  check: '候选待查',
  reference: '指数待查',
  ready: '资料齐备',
} as const

export interface CheckDate {
  kind: keyof typeof kinds
  step: number
  day: string
  at: string
  state: keyof typeof states
  priced: number | null
  matched: number | null
  issues: { symbol: string; reason: string }[]
}

export interface FirstPlan {
  market: Market
  h: Horizon
  edition: number
  day: string
  entry: string
  expires: string
  completed: number
  picks: { symbol: string; name: string; funded: boolean }[]
  events: CheckDate[]
}

export interface ReviewSchedule {
  versions: Record<Market, number>
  skipped: Record<Market, number>
  created: string
  since: string
  nextChange: string
  batches: FirstPlan[]
}

export interface Task {
  key: string
  date: string
  batch: FirstPlan
  check: CheckDate
  funded: number
  needsCheck: boolean
}

export function tasks(data: ReviewSchedule): Task[] {
  const list: Task[] = []
  for (const batch of data.batches) {
    const key = [batch.market, batch.h, batch.day].join('-')
    const funded = batch.picks.filter((v) => v.funded).length
    for (const check of batch.events) {
      // The server always emits at in Beijing time. The exchange's local day can differ.
      list.push({
        key: key + '-' + check.kind,
        date: check.at.slice(0, 10),
        batch,
        check,
        funded,
        needsCheck: ['waiting', 'provisional', 'check', 'reference'].includes(check.state),
      })
    }
  }
  return list.sort(
    (a, b) =>
      a.check.at.localeCompare(b.check.at) ||
      a.batch.day.localeCompare(b.batch.day) ||
      Number(a.batch.h) - Number(b.batch.h),
  )
}

export function nextDate(list: Task[], today: string) {
  return list.find((v) => v.check.state === 'scheduled')?.date || list.at(-1)?.date || today
}

export const weekdays = ['一', '二', '三', '四', '五', '六', '日']
export function dayHeading(key: string) {
  const day = new Date(key + 'T00:00:00Z')
  return day.getUTCMonth() + 1 + ' 月 ' + day.getUTCDate() + ' 日 · 周' + weekdays[(day.getUTCDay() + 6) % 7]
}

export function calendarGrid(month: string) {
  const first = new Date(month + '-01T00:00:00Z')
  const start = (first.getUTCDay() + 6) % 7
  const count = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate()
  return Array.from({ length: Math.ceil((count + start) / 7) * 7 }, (_, i) => {
    const date = i - start + 1
    return date > 0 && date <= count ? month + '-' + String(date).padStart(2, '0') : ''
  })
}

export function checklistRow({ batch: b, check: c, funded }: Task) {
  return [
    c.at.slice(0, 16).replace('T', ' '),
    labels[b.market],
    c.day,
    b.h,
    b.day,
    b.entry,
    b.expires,
    kinds[c.kind],
    c.step,
    states[c.state],
    b.picks.length,
    funded,
    c.priced,
    c.matched,
    b.picks.map((v) => v.name + ' (' + v.symbol + ')').join('、'),
    c.issues.map((v) => v.symbol + ' ' + v.reason).join('、'),
  ]
}
