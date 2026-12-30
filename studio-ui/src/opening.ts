import type { Market, Plan } from './types'
import { num, price } from './format'

export const entryLabels = {
  direct: '首日开盘',
  window: '开盘在区间内',
  ceiling: '只设上限',
  later: '晚一天开盘',
  confirm: '收盘确认后',
  leader: '只选第 1 名',
  second: '第 6–10 名',
  third: '第 11–15 名',
  fourth: '第 16–20 名',
  shift1: '确认位置后移 1 位',
  shift2: '确认位置后移 2 位',
  shift3: '确认位置后移 3 位',
  shift4: '确认位置后移 4 位',
} as const

export type Arm = keyof typeof entryLabels

export const entryNotes: Record<Exclude<Arm, `shift${number}`>, string> = {
  direct: '固定量价融合前五，首日开盘估算。无法买入的名额留作现金，不补选。',
  window: '只取开盘落入原区间的股票，按同一开盘价估算。这个条件依赖刚看到的价格，实际操作可能赶不上。',
  ceiling: '只要开盘不高于上沿即尝试参与，低于下沿也纳入。未模拟委托排队和部分成交。',
  later: '前五名不变，全部推迟至第二天开盘。到期日不变，实际持有时间少一天。',
  confirm: '首日收盘仍落在原区间才保留名额，第二天按开盘价估算。第二天即使跳空也不重新筛选。',
  leader: '每次只留量价第一名，单只最多占用全部可用资金。用来检查极端集中风险。',
  second: '只选第 6 至 10 名，按五个等额名额估算，不参考后续名次。',
  third: '只选第 11 至 15 名，其他交易条件与前五相同。',
  fourth: '只选第 16 至 20 名，其他交易条件与前五相同。',
}
export type TestArm = keyof typeof entryNotes

export interface EntryMetric {
  regular: number
  stress: number
  hard: number
  worst: number
  count: number
  offered: number
  fill: number | null
  locked: number
  edge: number
  better: number
  beats: number
}

export interface EntryStudy {
  annualized: boolean
  start: string
  end: string
  hold: number
  n: number
  cycles: number
  arms: Record<Arm, EntryMetric>
  confirmation: number
  confirmWins: number
  matched: number
  matchedWins: number
  ordered: number
}

export const outcomes = {
  waiting: '等待开盘',
  unread: '待查开盘价',
  absent: '缺当日报价',
  inactive: '无有效成交',
  bad: '报价异常',
  range: '开盘越界',
  repeated: '同价待核',
  adjusted: '口径待核',
  conflict: '报价冲突',
  inside: '区间内',
  above: '高于上沿',
  below: '低于下沿',
  blocked: '可能受限',
}

export interface OpeningRow {
  symbol: string
  name: string
  price: number
  funded: boolean
  low: number
  high: number
  result: keyof typeof outcomes
  exDate?: { observed: string; source: string; estimated: boolean }
  open: number | null
  inside: boolean | null
  gap: number | null
  evidence?: {
    quote: number | null
    daily: number | null
    quoteIssue: keyof typeof outcomes | null
    dailyIssue: keyof typeof outcomes | null
    sameOpenDates?: string[]
  }
}

export const editions = { first: '发布首版', latest: '盘前更新版' }
export type EditionKey = keyof typeof editions
export const sources = {
  daily: '本机日线',
  quote: '腾讯行情快照',
  checked: '腾讯快照与 Yahoo 日线',
  pending: '尚未开盘',
  none: '待核对',
}

export interface OpeningList {
  method: string
  created: string
  version: number
  items: OpeningRow[]
}

export interface Review {
  id: number
  dates: string[]
  through: string
  day: string
  entry: string
  opening: string
  expires: string
  source: keyof typeof sources
  readAt: string | null
  retryAt: string | null
  checkFrom?: string | null
  checkedAt?: string | null
  checkAgain?: string | null
  checkStopped?: 'time' | 'provider' | null
  online: boolean
  lists: { first: OpeningList; latest?: OpeningList }
}
export type OpeningResponse = Review | { id: number; dates: [] }

export function openingPrice(x: number | null, market: Market) {
  return market === 'us' && x != null && Math.abs(x * 100 - Math.round(x * 100)) > 1e-6
    ? num(x, 4)
    : price(x, market)
}

// Never borrow a more favourable edition for one row. Only map a whole
// published list if the sequence, dates, close and both limits still match.
export function boardEdition(data: Review, items: Plan[]): EditionKey | undefined {
  if (!items.length || data.source === 'pending') return
  const edition: EditionKey = data.lists.latest ? 'latest' : 'first'
  const group = data.lists[edition]
  if (!group || group.items.length !== items.length) return
  if (
    items.every((p, i) => {
      const row = group.items[i]
      return (
        p.asOf === data.day &&
        p.entry === data.entry &&
        p.expires === data.expires &&
        Date.parse(p.opening) === Date.parse(data.opening) &&
        p.symbol === row.symbol &&
        p.price === row.price &&
        p.levels.low === row.low &&
        p.levels.high === row.high
      )
    })
  )
    return edition
}

export function marker(p: OpeningRow) {
  const x = p.open ?? p.price
  const lo = Math.min(p.low, x)
  const hi = Math.max(p.high, x)
  const span = hi - lo
  const pos = (price: number) => (span > 0 ? 7 + 86 * ((price - lo) / span) : 50) + '%'
  return { '--lo': pos(p.low), '--hi': pos(p.high), '--point': pos(x) }
}

export function evidenceLabel(p: OpeningRow, kind: Review['source']) {
  const e = p.evidence
  if (!e) return ''
  if (p.result === 'conflict') return '冲突停判'
  if (p.result === 'adjusted') return '前收待核'
  if (p.result === 'repeated') return '缺快照佐证'
  if (p.result === 'range') return '日线越界'
  if (p.open === null) return '暂不可核'
  if (e.quote != null && e.daily != null) return kind === 'daily' ? '两处相符' : '两源一致'
  return e.quote != null ? '仅快照' : '仅日线'
}

export function priceIssue(p: OpeningRow) {
  const matches = p.evidence?.sameOpenDates ?? []
  const repeated = matches.length ? '日线开盘与同一来源的 ' + matches.join('、') + ' 相同。' : ''
  if (p.result === 'conflict') return repeated + '快照与日线或不同时点读数有分歧，暂停判断开盘区间。'
  if (p.exDate)
    return '开盘日有' + (p.exDate.estimated ? '预估' : '') + '除权除息线索，先核对实施公告及前收口径。'
  if (p.result === 'adjusted') return '需核实信号日收盘价、复权比例和公司行动。仅凭价差无法确定原因。'
  if (p.result === 'repeated') return repeated + '缺少有效快照，暂不判断区间。请补查快照或等待收盘复核。'
  if (p.evidence?.dailyIssue === 'range') {
    return (
      '日线开盘超出当时的最高价或最低价，已排除该日线。' +
      (p.open == null ? '没有可用的快照开盘价。' : '当前仅按快照判断。')
    )
  }
  if (p.result === 'bad') return '开盘或当时报价超出高低价范围，或日线字段无效。'
  if (repeated) return repeated + '本次快照也报出相同价格。历史同价本身不能证明报价过期。'
  return ''
}

export function counts(rows: OpeningRow[]) {
  const priced = rows.filter((r) => r.open != null)
  const funded = rows.filter((r) => r.funded)
  return {
    known: priced.length,
    inside: priced.filter((r) => r.inside).length,
    funded: funded.length,
    eligible: funded.filter((r) => r.result === 'inside').length,
    missed: funded.filter((r) => r.result === 'above' || r.result === 'below').length,
    watch: rows.length - funded.length,
    blocked: funded.filter((r) => r.result === 'blocked').length,
    unknown: funded.filter((r) => r.open == null).length,
  }
}

export function exportRows(data: Review, market: Market, horizon: string) {
  return (['first', 'latest'] as const).flatMap((k) => {
    const list = data.lists[k]
    if (!list) return []
    return list.items.map((p, i) => [
      market,
      horizon,
      data.day,
      data.entry,
      data.expires,
      editions[k],
      list.created,
      list.method,
      i + 1,
      p.symbol,
      p.name,
      p.funded ? '模拟' : '观察',
      p.price,
      p.low,
      p.high,
      p.open,
      p.gap,
      outcomes[p.result],
      sources[data.source],
      data.readAt,
      evidenceLabel(p, data.source),
      p.evidence?.quote,
      p.evidence?.quoteIssue ? outcomes[p.evidence.quoteIssue] : '',
      p.evidence?.daily,
      p.evidence?.dailyIssue ? outcomes[p.evidence.dailyIssue] : '',
      data.checkedAt,
      priceIssue(p),
      p.exDate?.source,
      p.exDate?.observed,
      p.exDate ? (p.exDate.estimated ? '预估' : '日程') : '',
      p.evidence?.sameOpenDates?.join('、') ?? '',
    ])
  })
}
