import type { Bar, Detail, Market, News } from './types'
import { newsNames, pct, zones } from './format'

export type EventKind = '财报' | '公告' | '资讯'
export interface TapeNote {
  day: string
  clock: string
  title: string
  kind: EventKind
  source: string
  url?: string
  detail?: string
}

const exchangeClock = new Map<Market, Intl.DateTimeFormat>()
export function tapeTime(m: Market, n: Pick<News, 'day' | 'published' | 'precision'>) {
  // Date-only notices give the publisher's date, never midnight in another zone.
  const stamp = new Date(n.published)
  if (
    n.precision === 'date' ||
    !Number.isFinite(stamp.getTime()) ||
    !/(?:Z|[+-]\d\d:\d\d)$/.test(n.published)
  )
    return { day: n.day, clock: '' }
  if (!exchangeClock.has(m))
    exchangeClock.set(
      m,
      new Intl.DateTimeFormat('sv-SE', {
        timeZone: zones[m],
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
      }),
    )
  const fields = Object.fromEntries(
    exchangeClock
      .get(m)!
      .formatToParts(stamp)
      .map((p) => [p.type, p.value]),
  )
  return { day: [fields.year, fields.month, fields.day].join('-'), clock: fields.hour + ':' + fields.minute }
}

export function tapeNotes(
  data: Pick<Detail, 'market' | 'newsArchive' | 'evidence' | 'releases' | 'filingMarks'>,
): TapeNote[] {
  const out: TapeNote[] = []
  const seen = new Set<string>()
  for (const r of data.releases || []) {
    const pieces: string[] = []
    if (r.salesYoY != null) pieces.push('营收同比 ' + pct(r.salesYoY, 2, true))
    if (r.profitYoY != null) pieces.push('利润同比 ' + pct(r.profitYoY, 2, true))
    if (r.effective && r.effective !== r.published) pieces.push('资料可得日 ' + r.effective)
    const label = r.form || (r.quarters === 4 ? '年报' : r.quarters + ' 个季度累计')
    out.push({
      day: r.published,
      clock: '',
      kind: '财报',
      title: r.period + ' · ' + label,
      detail: pieces.join('  /  '),
      source: r.source,
      url: r.url,
    })
    if (r.url) seen.add(r.url)
  }
  for (const item of data.filingMarks || []) {
    if (!item.url || seen.has(item.url)) continue
    seen.add(item.url)
    const day = item.displayed.slice(0, 10)
    out.push({
      ...tapeTime(data.market, { day, published: item.displayed, precision: 'time' }),
      title: item.title,
      source: '东方财富 · 公告索引',
      url: item.url,
      kind: '公告',
      detail: [
        item.category,
        item.noticeDay !== day ? '公告日 ' + item.noticeDay : '',
        '平台展示 ' + item.displayed.slice(0, 16).replace('T', ' ') + ' 北京时间',
      ]
        .filter(Boolean)
        .join(' · '),
    })
  }
  for (const n of [...(data.evidence.items || []), ...(data.newsArchive || [])]) {
    if (n.url && seen.has(n.url)) continue
    if (n.url) seen.add(n.url)
    out.push({
      ...tapeTime(data.market, n),
      title: n.title,
      source: n.source,
      url: n.url,
      kind: n.kind === 'filing' ? '公告' : '资讯',
      detail: n.kind === 'wire' ? newsNames.wire : undefined,
    })
  }
  return out.sort((a, b) => b.day.localeCompare(a.day) || b.clock.localeCompare(a.clock))
}

export interface Bounds {
  from: number
  to: number
  low: number
  high: number
  height: number
  width: number
}
export function xAt(i: number, b: Bounds) {
  return ((i - b.from + 0.5) / (1 + b.to - b.from)) * b.width
}
export function yAt(px: number, b: Bounds) {
  return (1 - (px - b.low) / (b.high - b.low)) * b.height
}
export interface Group {
  x: number
  day: string
  days: string[]
  type: EventKind
  title: string
  count: number
}
export function eventGroups(notes: TapeNote[], byDay: Map<string, number>, b: Bounds) {
  const groups: Group[] = []
  const rank: Record<EventKind, number> = { 财报: 3, 公告: 2, 资讯: 1 }
  for (const note of notes) {
    const i = byDay.get(note.day)
    if (i === undefined || i < b.from || i > b.to) continue
    const x = xAt(i, b)
    const g = groups.at(-1)
    if (!g || g.x - x >= 17) {
      groups.push({ x, day: note.day, days: [note.day], type: note.kind, title: note.title, count: 1 })
      continue
    }
    if (g.days.at(-1) !== note.day) g.days.push(note.day)
    g.count++
    if (rank[note.kind] > rank[g.type]) {
      g.type = note.kind
      g.title = note.title
    }
  }
  return groups
}

export interface Anchor {
  day: string
  // Preserve the point relative to the adjusted close on the selected day.
  ratio: number
}
export interface Sketch {
  start: Anchor
  end?: Anchor
}

export function anchorAt(x: number, y: number, b: Bounds, bars: Bar[]): Anchor | undefined {
  const i = Math.min(b.to, b.from + Math.floor((x / b.width) * (b.to - b.from + 1)))
  const px = b.high - (y / b.height) * (b.high - b.low)
  if (!bars[i] || !(bars[i][4] > 0 && px > 0) || x < 0 || y < 0 || x > b.width || y > b.height) return
  return { day: bars[i][0], ratio: px / bars[i][4] }
}
export function resolvePoint(p: Anchor, b: Bounds, bars: Bar[], byDay: Map<string, number>) {
  const i = byDay.get(p.day)
  if (i === undefined || !bars[i]) return
  const value = p.ratio * bars[i][4]
  return { x: xAt(i, b), y: yAt(value, b), value }
}
export function parseSketches(raw: string | null): Sketch[] {
  const point = (a?: Anchor) =>
    a &&
    typeof a.day === 'string' &&
    /^\d{4}-\d\d-\d\d$/.test(a.day) &&
    Number.isFinite(a.ratio) &&
    a.ratio > 0 &&
    a.ratio < 1000
  try {
    const all = JSON.parse(raw || '[]')
    if (Array.isArray(all))
      return all.filter((r) => r && point(r.start) && (!r.end || point(r.end))).slice(-24)
  } catch {
    /* Invalid local preferences have no effect on price data. */
  }
  return []
}
