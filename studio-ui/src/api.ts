import type {
  AnalystReview,
  Activity,
  Bar,
  Detail,
  Financials,
  Intraday,
  SessionCount,
  Home,
  Job,
  InventoryReport,
  LibraryAction,
  Market,
  Mode,
  News,
  Saved,
  Status,
  Stock,
  Upcoming,
  Study,
  Horizon,
  Forward,
} from './types'
import type { LongReport } from './long'
import type { IndexData } from './indices'
import type { BriefReport, DeliveryState, DeliveryInfo } from './pocket'

let token = ''
let handshake: Promise<string> | undefined
async function init() {
  if (!handshake) {
    handshake = request<{ token: string }>('session')
      .then((r) => (token = r.token))
      .finally(() => (handshake = undefined))
  }
  return handshake
}
async function request<T>(route: string, body?: object, signal?: AbortSignal, retry = true): Promise<T> {
  if (body && !token) await init()
  const headers: Record<string, string> = { 'X-Zhiheng': '1' }
  if (body) Object.assign(headers, { 'Content-Type': 'application/json', 'X-Session': token })
  let result: Response
  try {
    result = await fetch('/api/' + route, {
      headers,
      method: body ? 'POST' : 'GET',
      body: body ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new Error('未能连接本机研究服务，请重新启动知衡投研')
  }
  if (result.status === 403 && body && retry) {
    token = ''
    return request<T>(route, body, signal, false)
  }
  const value = await result.json().catch(() => null)
  if (!result.ok || !value) throw new Error(value?.error || '读取失败，请稍后重试')
  return value as T
}
export const api = {
  reportShelf: (signal: AbortSignal) =>
    request<import('./reportShelf').Shelf>('report_shelf', undefined, signal),
  localReport: (id: string, operation: import('./reportShelf').Operation) =>
    request<import('./reportShelf').ReportResult>('local_report', { id, operation }),
  opening: (
    m: Market,
    h: Horizon,
    version: number,
    day: string,
    live: boolean | 'verify',
    signal: AbortSignal,
  ) => {
    const params = new URLSearchParams({ m, h, version: String(version), day })
    return request<import('./opening').OpeningResponse>(
      live === 'verify' ? 'opening_verify' : live ? 'opening_quote' : 'opening_review?' + params,
      live ? { market: m, h: Number(h), version, day } : undefined,
      signal,
    )
  },
  filingStudy: (m: Market, signal: AbortSignal) =>
    request<import('./filingStudy').FilingStudyResponse>('filing_study?m=' + m, undefined, signal),
  filingPath: (m: Market, symbol: string, number: string, signal: AbortSignal) =>
    request<import('./noticePath').NoticePath>(
      'filing_path?' + new URLSearchParams({ m, symbol, number }),
      undefined,
      signal,
    ),
  filingHistory: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./types').FilingHistory>(
      'filing_history?' + new URLSearchParams(query),
      undefined,
      signal,
    ),
  disclosures: (m: Market, day: string, symbol: string, signal: AbortSignal) =>
    request<import('./disclosures').ReportBook>(
      'disclosures?m=' + m + '&day=' + encodeURIComponent(day) + '&symbol=' + encodeURIComponent(symbol),
      undefined,
      signal,
    ),
  activity: (m: Market, day: string, symbol: string, signal: AbortSignal, archived = true) =>
    request<Activity>(
      'activity?' + new URLSearchParams({ m, day, symbol, archive: archived ? '1' : '0' }),
      undefined,
      signal,
    ),
  rotation: (m: Market, span: number, signal: AbortSignal) =>
    request<{ id: number; data: import('./rotation').ReturnMatrix | null }>(
      'rotation?m=' + m + '&span=' + span,
      undefined,
      signal,
    ),
  calendar: (m: Market, signal: AbortSignal) =>
    request<{ id: number; items: Upcoming[] }>('calendar?m=' + m, undefined, signal),
  pressure: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./pressure').Pressure>('pressure?' + new URLSearchParams(query), undefined, signal),
  pocket: () => request<DeliveryInfo>('pocket'),
  openPocket: (host: string) =>
    request<DeliveryState & { url: string; report: BriefReport }>('pocket_open', { host }),
  pocketStatus: () => request<DeliveryState>('pocket_status'),
  closePocket: () => request<DeliveryState>('pocket_close', {}),
  intraday: (market: Market, symbol: string, days: SessionCount, version: number, signal: AbortSignal) =>
    request<Intraday>('intraday', { market, symbol, days, version }, signal),
  indices: (m: Market, signal?: AbortSignal) => request<IndexData>('indices?m=' + m, undefined, signal),
  indexChart: (m: Market, s: string, signal?: AbortSignal) =>
    request<IndexData>('indices?m=' + m + '&symbol=' + encodeURIComponent(s), undefined, signal),
  issuers: (signal: AbortSignal) => request<import('./issuers').Directory>('issuers', undefined, signal),
  rates: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./rates').Study>('rate_study?' + new URLSearchParams(query), undefined, signal),
  issuer: (m: Market, symbol: string, signal: AbortSignal) =>
    request<import('./issuers').Timeline>('issuer?' + new URLSearchParams({ m, symbol }), undefined, signal),
  jointStudy: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./joint').JointReport | null }>('joint?m=' + m, undefined, signal),
  longStudy: (m: Market, signal?: AbortSignal) =>
    request<{ report: LongReport | null }>('long_study?m=' + m, undefined, signal),
  samples: (
    m: Market,
    h: Horizon,
    method: string,
    created: string,
    start: string,
    end: string,
    signal: AbortSignal,
  ) =>
    request<import('./long').PairedSamples>(
      'samples?' + new URLSearchParams({ m, h, method, created, start, end }),
      undefined,
      signal,
    ),
  period: (m: Market, path: string, created: string, start: string, end: string, signal: AbortSignal) =>
    request<import('./long').PeriodStats>(
      'period?' + new URLSearchParams({ m, path, created, start, end }),
      undefined,
      signal,
    ),
  review: (
    market: Market,
    symbol: string,
    h: number,
    version: number,
    signal: AbortSignal,
    action?: 'start' | 'cancel',
  ) =>
    action
      ? request<AnalystReview>('review', { market, symbol, h, version, action }, signal)
      : request<AnalystReview>(
          'review?m=' + market + '&symbol=' + encodeURIComponent(symbol) + '&h=' + h + '&version=' + version,
          undefined,
          signal,
        ),
  home: () => request<Home>('home'),
  eventStudy: (m: Market, signal?: AbortSignal) =>
    request<{ id: number; report: import('./disclosures').EventStudy | null }>(
      'event_study?m=' + m,
      undefined,
      signal,
    ),
  watchPreview: (codes: string) => request<import('./types').WatchPreview>('watch_preview', { codes }),
  status: () => request<Status>('status'),
  checkOpen: () => request<Job>('check_open', {}),
  search: (q: string, m: Market, signal?: AbortSignal) =>
    request<Stock[]>('search?m=' + m + '&q=' + encodeURIComponent(q), undefined, signal),
  stock: (m: Market, symbol: string, signal?: AbortSignal) =>
    request<Detail>('stock?m=' + m + '&symbol=' + encodeURIComponent(symbol), undefined, signal),
  candidateActivity: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./candidateActivity').FundingTable>(
      'candidate_activity?' + new URLSearchParams(query),
      undefined,
      signal,
    ),
  candidateRisk: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./candidateRisk').Response>(
      'candidate_risk?' + new URLSearchParams(query),
      undefined,
      signal,
    ),
  sessionMoves: (m: Market, symbols: string[], version: number, signal: AbortSignal) =>
    request<import('./sessionMoves').SessionData>(
      'session_moves?' + new URLSearchParams({ m, symbols: symbols.join(','), version: String(version) }),
      undefined,
      signal,
    ),
  previewCloses: (m: Market, symbols: string[], signal: AbortSignal) =>
    request<{
      id: number
      market: Market
      series: Record<string, [string, number][]>
      association?: import('./trends').Association | null
    }>('preview_closes?' + new URLSearchParams({ m, symbols: symbols.join(',') }), undefined, signal),
  dailyAudit: (m: Market, signal: AbortSignal) =>
    request<import('./types').DailyAudit>('daily_audit?m=' + m, undefined, signal),
  financials: (m: Market, symbol: string, signal?: AbortSignal) =>
    request<Financials>('financials?m=' + m + '&symbol=' + encodeURIComponent(symbol), undefined, signal),
  priceArchive: (m: Market, symbol: string, id: number, signal: AbortSignal) =>
    request<import('./priceArchive').PriceArchive>(
      'price_archive?' + new URLSearchParams({ m, symbol, version: String(id) }),
      undefined,
      signal,
    ),
  history: (m: Market, symbol: string, signal?: AbortSignal) =>
    request<{ id: number; chart: Bar[]; source: string }>(
      'history?m=' + m + '&symbol=' + encodeURIComponent(symbol),
      undefined,
      signal,
    ),
  stocks: (m: Market, signal?: AbortSignal) =>
    request<{ id: number; market: Market; asOf: string; items: Stock[] }>('stocks?m=' + m, undefined, signal),
  windows: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./windows').Windows>('windows?' + new URLSearchParams(query), undefined, signal),
  overlay: (m: Market, symbols: string[], signal: AbortSignal) =>
    request<import('./overlay').OverlayReport>(
      'overlay?' + new URLSearchParams({ m, symbols: symbols.join(',') }),
      undefined,
      signal,
    ),
  feed: (m: Market, signal?: AbortSignal) =>
    request<{ id: number; items: News[] }>('feed?m=' + m, undefined, signal),
  studies: (m: Market, signal?: AbortSignal) =>
    request<Record<Horizon, Study>>('study?m=' + m, undefined, signal),
  sorting: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./sorting').Results | null }>('sorting?m=' + m, undefined, signal).then(
      (r) => r.report,
    ),
  rankStability: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./rankStability').RankTrial | null }>(
      'rank_stability?m=' + m,
      undefined,
      signal,
    ).then((v) => v.report),
  sortingReports: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./sorting').FilingResults | null }>(
      'sorting_reports?m=' + m,
      undefined,
      signal,
    ).then((r) => r.report),
  sortingSessions: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./sessionStudy').SessionReport | null }>(
      'sorting_sessions?m=' + m,
      undefined,
      signal,
    ).then((r) => r.report),
  sortingOutcomes: (m: Market, signal?: AbortSignal) =>
    request<{ report: import('./outcomeStudy').OutcomeReport | null }>(
      'sorting_outcomes?m=' + m,
      undefined,
      signal,
    ).then((r) => {
      if (r.report && r.report.market !== m) throw new Error('市场已切换，请重试')
      return r.report
    }),
  rankChanges: (m: Market, h: Horizon, day: string, signal?: AbortSignal) =>
    request<import('./rankChanges').RankChanges>(
      'rank_changes?' + new URLSearchParams({ m, h, day }),
      undefined,
      signal,
    ),
  rankGroups: (m: Market, h: Horizon, day: string, signal?: AbortSignal) =>
    request<{ id: number; report: import('./rankGroups').RankReport | null }>(
      'rank_groups?' + new URLSearchParams({ m, h, day }),
      undefined,
      signal,
    ),
  sortingLog: (m: Market, h: Horizon, day: string, signal?: AbortSignal, stages = false, holding = '') =>
    request<{ report: import('./sorting').Log | null }>(
      'sorting_log?' + new URLSearchParams({ m, h, day, stages: stages ? '1' : '0', holding }),
      undefined,
      signal,
    ).then((r) => r.report),
  journal: () => request<Saved[]>('journal'),
  batchPath: (m: Market, h: Horizon, version: number, day: string, edition: number, signal?: AbortSignal) =>
    request<import('./batchPath').BatchPath>(
      'batch_path?' + new URLSearchParams({ m, h, version: String(version), day, edition: String(edition) }),
      undefined,
      signal,
    ),
  reviewCalendar: (signal?: AbortSignal) =>
    request<import('./reviewDates').ReviewSchedule>('review_calendar', undefined, signal),
  forward: (m: Market, h: Horizon, signal?: AbortSignal) =>
    request<Forward>('forward?m=' + m + '&h=' + h, undefined, signal),
  refresh: (market: Market | 'all', mode: Mode, symbol?: string) =>
    request<Job>('refresh', { market, mode, symbol }),
  inventory: (m: Market, signal: AbortSignal) =>
    request<InventoryReport>('library?m=' + m, undefined, signal),
  replayCatalog: (m: Market, signal: AbortSignal) =>
    request<import('./replay').Catalog>('replay_catalog?m=' + m, undefined, signal),
  replay: (query: Record<string, string>, signal: AbortSignal) =>
    request<import('./replay').Playback>('replay?' + new URLSearchParams(query), undefined, signal),
  maintain: (market: Market, action: LibraryAction, span: number, version: number) =>
    request<Job>('maintain', { market, action, span, version }),
  cancel: () => request<Job>('cancel', {}),
  update: (
    action:
      | 'holding'
      | 'settings'
      | 'watch'
      | 'watch_group'
      | 'save'
      | 'journal'
      | 'opening_updates'
      | 'watch_close'
      | 'filter_preset',
    payload: object,
  ) => request<{ ok: boolean; revision: number }>(action, payload),
}
