import type { BriefReport, Checkpoint } from './pocket'
import type { Horizon, Market } from './types'

const stage: Record<Checkpoint['steps'][number]['key'], string> = {
  entry: '开盘观察',
  midReview: '过程复核',
  secondReview: '二次复核',
  expires: '到期复盘',
}
const markets: Record<Market, string> = { cn: 'A 股', hk: '港股', us: '美股' }

export function reviewDates(report: BriefReport, market?: Market, horizon?: Horizon) {
  const created = Date.parse(report.created)
  const dates = []
  for (const m of report.markets) {
    if (
      m.stale ||
      (market && market !== m.market) ||
      !Object.hasOwn(markets, m.market) ||
      !/^\d{4}-\d\d-\d\d$/.test(m.asOf)
    )
      continue
    for (const cp of m.checkpoints || []) {
      const at = Date.parse(cp.at)
      if (!(at > created) || !/^\d{4}-\d\d-\d\d$/.test(cp.day)) continue
      const entries = cp.steps.filter(
        (x) =>
          (!horizon || x.h === horizon) &&
          (x.h === '5' || x.h === '63') &&
          Object.hasOwn(stage, x.key) &&
          m.groups[x.h].items.length,
      )
      if (!entries.length) continue
      const short = entries.map((x) => x.h + ' 日').join('、')
      const phase = stage[entries[0].key]
      const title = markets[m.market] + ' · ' + short + ' ' + phase
      const lines = entries.map((x) => {
        const items = m.groups[x.h].items
        const codes = items.map((i) => i.symbol).join('、')
        return x.h + ' 日' + stage[x.key] + ' · ' + codes
      })
      dates.push({
        at,
        day: cp.day,
        market: m.market,
        asOf: m.asOf,
        title,
        lines,
        entry: entries[0].key === 'entry',
      })
    }
  }
  return dates.sort((a, b) => a.at - b.at || a.market.localeCompare(b.market))
}

function escapeText(s: string) {
  return s
    .replace(/\\/g, '\\\\')
    .replace(/[\r\n]+/g, '\\n')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/[,;]/g, (s) => '\\' + s)
}
function fold(line: string) {
  // Content lines in an iCalendar file are measured in UTF-8 octets.
  const encoder = new TextEncoder()
  let count = 0,
    value = ''
  for (const char of line) {
    const n = encoder.encode(char).length
    if (count + n > 75) {
      value += '\r\n '
      count = 1
    }
    value += char
    count += n
  }
  return value
}
const stamp = (n: number) =>
  new Date(n)
    .toISOString()
    .replace(/[-:]/g, '')
    .replace(/\.\d{3}Z$/, 'Z')
export function iCalendar(report: BriefReport, market?: Market, horizon?: Horizon) {
  const dates = reviewDates(report, market, horizon)
  if (!dates.length) return ''
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Zhiheng//Market review//ZH',
    'CALSCALE:GREGORIAN',
  ]
  for (const e of dates) {
    const start = stamp(e.at)
    const action = e.entry
      ? '核对隔夜公告、开盘观察区间和风险提示。'
      : '收盘后 45 分钟。核对价格、风险变化和最新公告。'
    const description = [
      '知衡投研 · ' + e.asOf + ' 收盘简报',
      '市场当地交易日 ' + e.day,
      ...e.lines,
      action,
      '候选含观察项，仅供复核。静态日程不会随临时休市或计划变化更新。',
    ].join('\n')
    lines.push(
      'BEGIN:VEVENT',
      'UID:zhiheng-' + e.market + '-' + e.asOf + '-' + start + '@localhost',
      'DTSTAMP:' + stamp(Date.parse(report.created)),
      'DTSTART:' + start,
      'DTEND:' + stamp(e.at + 10 * 60000),
      'SUMMARY:' + escapeText(e.title),
      'DESCRIPTION:' + escapeText(description),
      'CLASS:PRIVATE',
      'TRANSP:TRANSPARENT',
      'END:VEVENT',
    )
  }
  lines.push('END:VCALENDAR')
  return lines.map(fold).join('\r\n') + '\r\n'
}
export function downloadCalendar(report: BriefReport, market?: Market, horizon?: Horizon) {
  const text = iCalendar(report, market, horizon)
  if (!text) return
  const blob = new Blob([text], { type: 'text/calendar;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download =
    [
      '知衡复核',
      market ? markets[market] : '三地',
      horizon ? horizon + '日' : '双周期',
      stamp(Date.parse(report.created)).slice(0, 8),
    ].join('-') + '.ics'
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
