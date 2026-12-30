export type Market = 'cn' | 'hk' | 'us'
export type Horizon = '5' | '63'
export type Page =
  | 'home'
  | 'terminal'
  | 'book'
  | 'screener'
  | 'watch'
  | 'journal'
  | 'events'
  | 'industry'
  | 'compare'
  | 'validation'
  | 'replay'
  | 'sources'
  | 'settings'
export type Mode =
  'daily' | 'expand' | 'cached' | 'inspect' | 'rebuild' | 'replicate' | 'research' | 'news' | 'scan'
export type Freshness = {
  enabled: boolean
  scope?: 'focus' | 'batch' | 'active' | 'directory'
  markets: Record<
    Market,
    {
      state: 'pending' | 'settling' | 'empty' | 'updated' | 'cancelled' | 'failed' | 'attempted'
      next: string
      cycle: string
      lastSuccess: string | null
      lastAttempt: string | null
      mode: 'research' | 'daily'
    }
  >
}
export type Num = number | null
export type KeyMap<T> = Record<string, T>
export type LibraryStudy = 'study' | 'joint' | 'events' | 'filing_study'
export type LibraryAction =
  | 'notices'
  | 'archive'
  | 'archive_local'
  | 'indices'
  | 'activity'
  | 'rates'
  | 'sorting'
  | 'sorting_reports'
  | 'sorting_sessions'
  | 'sorting_outcomes'
  | 'rank_stability'
  | LibraryStudy
export interface InventoryReport {
  id: number
  market: Market
  asOf: string
  filings: {
    from: string
    to: string
    days: number
    partial: number
    missing: number
    fetched: string
  } | null
  indexed: number
  rates?: { attempt: string; failure: boolean; count?: number; total?: number; fetched?: string } | null
  activity: { count: number; partial: number; through: string | null; from: string | null; breaks: number }
  indices: { count: number; total: number }
  archive: {
    total: number
    current: number
    recorded: number
    recordedBars: number
    bars: number
    through: string | null
    aligned: boolean
    available?: boolean
    provisional?: boolean
  }
  reports: Record<LibraryStudy, { asOf: string | null; created: string | null; stale?: boolean }>
  free: number
}

export interface Job {
  automatic?: boolean
  barsMinutes?: number | null
  id: number
  running: boolean
  cancelled?: boolean
  progress: number
  stage?: string
  focus?: string
  targets?: string[]
  mode?: Mode | 'library'
  action?: LibraryAction
  archiveUpdate?: { stocks: number; indices: number }
  errors: KeyMap<string>
  market?: Market
  completed?: number
  total?: number
  finished?: string
  done: { market: Market; id: number }[]
}
export interface Status {
  job: Job
  versions: Record<Market, number>
  revision: number
}
export interface Prefs {
  budget: Record<Market, number>
  maxPct: number
  riskPct: number
  shortPct: number
  skipSectors: string[]
  sectorPct: number
  riskCapPct: number
}
export interface Pair {
  a: string
  b: string
  rho: number
}
export interface Position {
  market: Market
  symbol: string
  name: string
  sector: string
  issuer: string
  version: string
  updated: string
  shares: number
  stressPct: number
  basis: Num
  value: Num
  risk: Num
  price: Num
  pnl: Num
  profitRate: Num
  quoteDay: string | null
  listed: boolean
}
export interface Inventory {
  items: Position[]
  missing: number
  value: number
  risk: number
  free: number
  availableRisk: number
  warnings: string[]
  sectorValue: Record<string, number>
}
export interface Portfolio {
  count: number
  watch: number
  budget: number
  cost: number
  cash: Num
  notional: number
  costReserve: number
  loss: number
  cap: number
  sectorCap: number
  sectors: { name: string; weight: number; cost: number }[]
  stats: {
    samples: number
    span: number
    beta: Num
    vol: Num
    worst: Num
    worstDay?: string
    pairs: Pair[]
    maxPair?: Pair | null
  }
}
export interface CandidateResults {
  total: number
  watch: number
  entered: number
  missed: number
  all: Num
  allStressed: Num
  index: Num
  band: Num
  bandStressed: Num
  bandIndex: Num
}
export interface Edition {
  signals: CandidateResults & { missing: number; ready: boolean }
  market: Market
  day: string
  horizon: number
  entry: string
  expires: string
  created: string
  id: number
  revision: string
  method: Method
  diagnostic: Basket['diagnostic']
  budget: number
  risk: string
  rated: number
  state: string
  label: string
  net: Num
  index: Num
  deployed: Num
  gain: Num
  due: boolean
  independent: boolean
  funded: number
  triggered: number
  missed: number
  missing: number
  items: {
    symbol: string
    name: string
    shares: number
    why: string
    low: number
    high: number
    review: Saved['review']
    score: Num
    costBps: number
    observation: Saved['review'] & { inside?: boolean; stressed?: number }
  }[]
}
export interface Forward {
  signals: CandidateResults & {
    matured: number
    comparable: number
    gaps: number
    sampleSize: number
    inRange: number
    stressBps: number
  }
  market: Market
  horizon: number
  currency: string
  benchmark: string
  limit: number
  count: number
  matured: number
  matched: number
  gaps: number
  funded: number
  triggered: number
  missed: number
  cash: number
  mean: Num
  index: Num
  rows: Edition[]
}
export interface Watch {
  groups?: string[]
  market: Market
  symbol: string
  note: string
  updated: string
  created: string
}
export interface WatchGroup {
  id: string
  name: string
  version: string
}
export interface WatchStock {
  market: Market
  symbol: string
  name: string
  snapshot: number
}
export interface WatchPreview {
  items: WatchStock[]
  issues: { token: string; reason: string }[]
  duplicates: number
}
export interface Home {
  freeMiB?: number | null
  watchGroups?: WatchGroup[]
  updates?: Freshness
  markets: Record<Market, MarketData>
  prefs: Prefs
  version: string
  watching: Watch[]
  now: string
  revision: number
}
export interface PlanChange {
  horizon: Horizon
  day: string
  sameDay: boolean
  previousRated?: number | null
  currentRated?: number | null
  budgetChanged: boolean
  modelChanged: boolean
  retained: number
  rows: {
    symbol: string
    name: string
    available: boolean
    kind: 'added' | 'removed' | 'resized' | 'rescored'
    before: Num
    after: Num
    oldScore: Num
    score: Num
    reason: string
  }[]
}
export interface OpeningCheck {
  opening: string
  status: 'unverified' | 'stale' | 'provisional' | 'closed' | 'ready'
  monitored: number
  missing: { symbol: string; name: string; roles: string[]; fallback: boolean; available: boolean }[]
  filings: (News & { roles: string[] })[]
  upcoming: (Upcoming & { roles: string[]; estimated?: boolean })[]
  changes: PlanChange[]
}
export interface ReferenceLead {
  status: 'checked' | 'unchecked' | 'partial'
  count: number
  lead: News | null
  priority: boolean
}
export interface PlanReferences {
  report: Partial<Report>
  financialUrl: string
  recent: boolean
  filing: ReferenceLead
  news: ReferenceLead
}
export interface MarketData {
  sessionsBehind?: number | null
  triggers?: CloseRule[]
  filters?: { name: string; version: string; criteria: FilterCriteria }[]
  references?: Record<string, PlanReferences>
  preopen?: OpeningCheck
  holdings: Inventory
  portfolio: Portfolio
  id: number
  market: Market
  name: string
  currency: string
  timezone: string
  clock: { local: string; state: string; expected: string; next: string; verified: boolean }
  asOf: string
  created: string
  elapsed: number
  mode: Mode
  stale: boolean
  index: IndexData
  breadth: Breadth & { sectors: (Breadth & { name: string })[] }
  coverage: Coverage
  risk: { state: string; factor: number; reasons: string[] }
  constraints: {
    minPrice?: number
    minCap: number
    researchCap?: number
    minTurnover: number
    costBps: number
  }
  weights: Record<Horizon, KeyMap<number>>
  sources: Source[]
  industry?: Record<string, { question: string; keys: string[] }>
  context: { drivers?: Driver[]; macro: Macro[]; policy: News[]; agenda: Upcoming[] }
  watch: Stock[]
  sectors: string[]
  plans: Record<Horizon, Basket>
}
export interface IndexData {
  name: string
  symbol: string
  price: number
  r1: number
  r5: number
  r20: number
  r63: number
  ma20: number
  ma60: number
  trend: string
  series: [string, number][]
}
export interface Breadth {
  count: number
  amount: number
  advance: Num
  median: Num
  up: number
  flat: number
  down: number
}
export type PriceField = 'open' | 'high' | 'low' | 'price' | 'shares'
export interface DailyAudit {
  market: Market
  day: string
  id: number
  count: number
  incremental: number
  matched: number
  changed: number
  incomplete: number
  rated: number
  fields: Record<PriceField, { different: number; missing: number }>
  items: Array<{
    symbol: string
    name: string
    rated: boolean
    field: PriceField
    daily: number | null
    quote: number | null
    delta: number | null
    source: string
  }>
}
export type HistoryGap = 'gapDaily' | 'gapQuote' | 'gapRange' | 'gapRecheck'
export interface Coverage {
  historyGroups?: Record<HistoryGap, number> | null
  dailyReview?: { changed: number; rated: number; incomplete: number }
  newsGroups?: Record<'rated' | 'traded', Record<'clear' | 'empty' | 'partial' | 'unchecked', number>>
  provisional?: boolean
  pendingCloses?: number
  chartCount?: number
  shortSession?: boolean
  chartBars?: number
  chartDepth?: Record<string, number>
  gapCheck?: { source: string; symbols: number; bars: number; through: string } | null
  historyDepth?: Record<string, number>
  missingHistories?: number
  activeNewsChecked?: number
  activeWithNews?: number
  activeNewsIncomplete?: number
  drivers?: number
  extended?: number
  marketNotices?: number
  onHold?: number
  listings: number
  traded: number
  histories: number
  rated: number
  reports: number
  recentReports: number
  disclosureQueries: number
  newsQueries: number
  expandedNews?: number
  ratedNewsChecked?: number
  ratedWithNews?: number
  ratedNewsIncomplete?: number
  newsBatchSize?: number
  newsExtraSize?: number
  withFilings: number
  withNews: number
  wireCompanies?: number
  wireStories?: number
  wireLinks?: number
  news: number
  filings: number
  excluded: KeyMap<number>
  macro: number
  policies: number
  scheduled?: number
  exDates?: number
  unlocks?: number
  target: number
  shortlist: number
  studyReused: boolean
  historySources: KeyMap<number>
  progress: KeyMap<number>
}
export interface Upcoming {
  kind?: string
  sector?: string
  estimated?: boolean
  shares?: number
  fraction?: number
  title: string
  symbol: string
  day: string
  name?: string
  url: string
  source: string
  timezone: string
  observed: string
}
export type ActivityKey =
  | 'balance'
  | 'buy'
  | 'repay'
  | 'net'
  | 'floatRatio'
  | 'loanShares'
  | 'loanValue'
  | 'shortShares'
  | 'shortValue'
  | 'shortVolume'
  | 'reported'
  | 'exempt'
  | 'volumeRatio'
  | 'delta'
  | 'change'
export type ActivityRow = {
  symbol: string
  name: string
  sector: string
  day: string
  previous?: string
} & Partial<Record<ActivityKey, Num>>
export interface Activity {
  breaks?: number
  breakAfter?: string[]
  archive?: boolean
  different?: boolean
  id: number
  market: Market
  day: string
  source: string
  url: string
  sheets: { day: string; fetched: string; url: string; venues: string; total: number; complete: boolean }[]
  items: ActivityRow[]
}
export interface News {
  subject?: string
  title: string
  source: string
  url: string
  day: string
  published: string
  observed: string
  kind: 'policy' | 'news' | 'filing' | 'wire'
  precision: string
  symbol: string
  name?: string
  sector?: string
  level: 'info' | 'review' | 'hold'
  category: string
  topics: string[]
}
export interface Source {
  requested?: number
  fresh?: number
  fallback?: number
  failed?: number
  days?: number
  daysExpected?: number
  pagesIncomplete?: number
  name: string
  url: string
  count: number
  fetched?: string
  date?: string
  forward?: boolean
  state: string
  kind: string
}
export interface Indicator {
  key: string
  name: string
  value: number
  day: string
  unit: string
  change: Num
  delta: Num
  source: string
  url: string
  stale: boolean
  observed: string
  published?: string
  period: string
  frequency: '旬' | '月' | '日'
  caption?: string
}
export interface Driver extends Indicator {
  group: string
  history: [string, number][]
}
export interface Macro {
  name: string
  key: string
  history?: [string, number][]
  value: number
  change: Num
  day: string
  unit: string
  stale: boolean
  monthly: boolean
  url: string
  observed: string
  source: string
}
export interface Basket {
  history?: import('./long').MethodCheck
  budget: number
  remaining: number
  loss: number
  items: Plan[]
  diagnostic: { title: string; notes: string[]; scale: number }
}
export interface Sizing {
  limitLabel?: string
  shares: number
  cost: number
  loss: number
  exposure: number
  riskBudget: number
  oneLot: number
  step: number
  reason: string
}
export interface Plan {
  comparison?: import('./sorting').Comparison | null
  baseline?: { method: string; revision: string; period?: string; rated: number }
  industry?: { question: string; items: Indicator[] }
  market: Market
  asOf: string
  name: string
  symbol: string
  issuer: string
  sector: string
  currency: string
  lot: number
  horizon: number
  entry: string
  opening: string
  midReview: string
  secondReview?: string | null
  expires: string
  price: number
  change: Num
  score: number
  rank: number
  parts: KeyMap<number>
  deductions: KeyMap<number>
  levels: {
    low: number
    high: number
    invalid: number
    review: number
    atr: number
    lossPerShare: number
    risk: number
  }
  status: 'observe' | 'paper' | 'conditional'
  style: string
  costBps: number
  blockers: string[]
  reason: string[]
  warnings: string[]
  alert: News | null
  policy: News[]
  condition: string
  exit: string
  events?: Upcoming[]
  scale: number
  sizing: Sizing
  member?: boolean
}
export interface Stock {
  periodRanks?: [number, number] | [number, number, number, number]
  patterns?: string[]
  gap5?: number
  gap20?: number
  gap60?: number
  amplitude?: number
  streak?: number
  volRatio?: number
  historyStart?: number
  historyEnd?: number
  historyDays?: number
  historyFeed?: string
  historyGap?: HistoryGap | null
  amount20?: Num
  r1y?: Num
  r3y?: Num
  r5y?: Num
  dd1y?: Num
  exDate?: { day: string; days: number }
  unlockDate?: { day: string; days: number }
  reportDate?: { day: string; days: number }
  filingTopics?: string[]
  wireCount?: number
  newsCount?: number
  newsChecked?: boolean
  newsIncomplete?: boolean
  latestNews?: string
  lastNotice?: string
  appointment?: string
  daysAhead?: number
  securityType?: string
  extended?: boolean
  market: Market
  symbol: string
  name: string
  sector: string
  group: string
  board: string
  price: Num
  change: Num
  date: string | null
  pe: Num
  amount: Num
  cap: Num
  roe: Num
  profitYoY: Num
  salesYoY: Num
  period?: string
  r5: Num
  r20: Num
  r63: Num
  vol: Num
  dd: Num
  short: Num
  long: Num
  checked: boolean
  alert: string | null
  reason: string
  shortBlock: string
  longBlock: string
  search: string
}
export type FilingMark = Pick<
  FilingHistory['items'][number],
  'displayed' | 'noticeDay' | 'title' | 'url' | 'category'
>
export interface FilingHistory {
  market: Market
  archive: null | {
    from: string
    to: string
    days: number
    missing: number
    partial: number
    fetched: string
  }
  sections: string[]
  page: number
  size: number
  total: number
  items: {
    symbol: string
    number: string
    noticeDay: string
    displayed: string
    observed: string
    title: string
    category: string
    issuer: string
    name: string
    subject: string
    level: 'info' | 'review' | 'hold'
    url: string
  }[]
}
export interface Report {
  resultsNotice?: News
  period?: string
  published: string
  observed: string
  kind: string
  ccy: string
  salesYoY: Num
  profitYoY: Num
  roe: Num
  eps: Num
  profit: Num
  sales: Num
  grossMargin: Num
  netMargin: Num
  cashPerShare: Num
  debt: Num
  source: string
}
export type ReportPoint = Partial<Report> & {
  period: string
  kind: string
  periodType?: string
  updated?: string
  effective?: string
  start?: string
}
export interface Financials {
  id: number
  symbol: string
  periods: ReportPoint[]
  excluded: number
  issuerMatched: boolean
  archive?: {
    matched: (ReportPoint & {
      quarters: number
      published: string
      url?: string
      form?: string
      taxonomy?: string
    })[]
    link: string
    info: { source: string; from: string; to: string } | null
    ownership: { period: string; published: string; url: string; side: 'P' | 'S'; shares: number }[]
    ownershipInfo: { source: string; from: string; to: string } | null
  }
}
export type Bar = [string, number, number, number, number, number, Num]
export type SessionCount = 1 | 5
export interface Intraday {
  id: number
  market: Market
  symbol: string
  day: string
  step: number
  zone: string
  source: string
  fetched: string
  base: number
  baseLabel: string
  official: number
  cached: boolean
  complete: boolean
  days: { day: string; close: Num; points: [string, Num, Num][]; samples: number }[]
}
export interface EvidenceCheck {
  topic: string
  refs: string[]
  focus: string
  warnings: string[]
  question: string
  check: string
  observation: string
}
export interface AnalystReview {
  version: number
  running: boolean
  busy: boolean
  ready: boolean
  device: string | null
  model: string
  error: string | null
  case: {
    asOf: string
    metrics: { relative?: number; growthGap?: number; outlier?: boolean }
    h: number
    symbol: string
    market: Market
    name: string
    sector: string
    score: Num
    gate: string
    flags: string[]
    gaps: string[]
    evidence: { id: string; kind: string; source: string; day: string; text: string; url: string }[]
  }
  checks: EvidenceCheck[]
  result:
    | (EvidenceCheck & {
        generated: string
        asOf: string
        model: string
      })
    | null
}
export interface Detail {
  releases?: Array<{
    period: string
    published: string
    effective?: string
    quarters: number
    form?: string
    salesYoY?: Num
    profitYoY?: Num
    source: string
    url?: string
  }>
  related?: Stock[]
  market: Market
  asOf: string
  id: number
  facts: Stock
  row: {
    report: Report
    name: string
    symbol: string
    lot: number
    lotConfirmed: boolean
    english?: string
    company?: {
      fullName?: string
      business?: string
      region?: string
      exchange?: string
      founded?: string
      industry?: string
    }
    listed?: string
    quote: { pb: Num; prev: Num; amount: Num; open: Num; high: Num; low: Num }
  }
  stat: KeyMap<Num> | null
  source?: string
  chart: Bar[]
  inactiveHistory?: boolean
  newsArchive?: News[]
  filingMarks?: FilingMark[]
  history: { source: string; count: number; fetched: string } | null
  plans: Partial<Record<Horizon, Plan>>
  evidence: {
    items?: News[]
    newsChecked?: boolean
    filingsChecked?: boolean
    filingsFallback?: boolean
    newsIncomplete?: boolean
  }
  topics: string[]
  policy: News[]
  agenda?: Upcoming[]
  links: { name: string; url: string }[]
}
export interface FollowUp {
  steps: { day: string; step: number; closed: boolean }[]
  score: Num
  change: Num
  notices: number
  labels: string[]
  unavailable: boolean
  checked?: boolean
  latest?: News
  upcoming: Upcoming[]
  newReport: boolean
  currentPeriod?: string
  changedModel: boolean
  reason?: string
  asOf?: string
  attention: boolean
}
export interface Saved {
  followUp: FollowUp
  id: number
  status: string
  market: Market
  symbol: string
  horizon: number
  created: string
  day: string
  note: string
  payload: Plan
  review: {
    state: string
    label: string
    opening?: number
    last?: string
    return?: number
    index?: Num
    gain?: number
    invalidOn?: string
    reviewOn?: string
    worst?: number
    best?: number
    sessions?: number
  }
}
export interface Metric {
  return: number
  drawdown: number
  mean: number
  win: number
  worst: number
  best: number
  stressed?: number
  beat?: number
  ic?: Num
  missedEntries?: number
  unresolvedExits?: number
  stalePositionDays?: number
  positions?: number
}
export interface Test {
  periods: number
  start: string
  end: string
  index: Metric
  equalUniverse: number
  metrics: KeyMap<Metric>
  curve: { day: string; rule: number; blend?: number; rolling?: number; momentum: number; index: number }[]
  cycles: {
    signal: string
    entry: string
    exit: string
    count: number
    index: number
    rule: number
    blend?: number
    rolling?: number
    momentum: number
  }[]
}
export interface MembershipTrial {
  start: string
  end: string
  periods: number
  universe: number
  minEligible: number
  maxEligible: number
  rule: Metric
  momentum: Metric
  index: Metric
}
export type Method = 'rule' | 'momentum' | 'rolling' | 'blend'
export interface Timing {
  count: number
  minPeriods: number
  maxPeriods: number
  median: number
  lo: number
  hi: number
  medianIndex: number
  medianStressed: number
  positive: number
  positiveStressed: number
  fractionBeating: number
  stressedBeating: number
  lowerQuartile: number
  medianExcess: number
  fill: number
  cash: number
}
export type Trials = Partial<Record<Method, { open: Timing; range: Timing }>>
export interface ArchiveTrial {
  low: number
  high: number
  metrics: Partial<Record<Method, Metric>>
  timing: Trials
}
export interface FinanceTrial {
  source?: string
  n: number
  periods: number
  required: number
  minPeriods: number
  skipped: number
  coverage: number
  includedCoverage?: Num
  start?: string
  end?: string
  base?: Metric
  overlay?: Metric
  index?: Metric
  positive?: number
  difference?: number
  qualityWeight?: number
  growthWeight?: number
  dates: { day: string; coverage: number; included: boolean }[]
}
export interface Monthly {
  from: string
  through: string
  months: number
  created: string
  sessions: number
  gaps: string[]
  coverage: number
  coverageMin: number
  series: number
  unique: number
  fixedAt: string
  targetMin: number
  targetMax: number
  quotedMin: number
  quotedMax: number
  start: string
  end: string
  periods: number
  lagged: ArchiveTrial
  fixed: ArchiveTrial
  index: Metric
  finance?: FinanceTrial
  alternative?: FinanceTrial
}
export interface Study {
  conditional?: {
    count: number
    active: number
    fill: number
    positions: number
    blocked: number
    index: number
    extra: number
    worst: number
    bestSignal: string
    withoutBest: Num
    minimum: number
    interval: { lo: number; hi: number; block: number; draws: number } | null
    table: { add: number; net: number; average: number; positive: number }[]
  }
  monthly?: Monthly
  control?: {
    through: string
    quotedMin: number
    quotedMax: number
    fixed: MembershipTrial
    historical: MembershipTrial
  }
  horizon: number
  selected: Method
  costBps: number
  picks: number
  universe: number
  timing?: Trials
  validationTiming?: Trials
  validationSupported?: boolean
  stressBps?: number
  rollingFit?: {
    ready: boolean
    lastLabel?: string
    matured: number
    halfLife?: number
    lookback?: number
    trainedDays: number
  }
  features: number
  benchmark: string
  validation: Test
  test: Test
  testFit: { backend: string; rows: number; lastLabel?: string; split: string; sessions?: number }
}

export type RuleField = 'above' | 'below' | 'gain' | 'loss'
export type RuleLevels = Partial<Record<RuleField, number>>
export interface CloseRule {
  market: Market
  symbol: string
  name: string
  version: string
  date: string
  price: Num
  change: Num
  levels: RuleLevels
  matches: RuleField[]
  incomplete: boolean
  available: boolean
  seen: boolean
  stale: boolean
  unread: boolean
}
export type SortField =
  | 'gap5'
  | 'gap20'
  | 'gap60'
  | 'volRatio'
  | 'streak'
  | 'amplitude'
  | 'historyStart'
  | 'historyEnd'
  | 'historyDays'
  | 'amount20'
  | 'r1y'
  | 'r3y'
  | 'r5y'
  | 'dd1y'
  | 'price'
  | 'change'
  | 'amount'
  | 'cap'
  | 'pe'
  | 'roe'
  | 'profitYoY'
  | 'salesYoY'
  | 'short'
  | 'long'
  | 'r5'
  | 'r20'
  | 'r63'
  | 'vol'
  | 'dd'
export interface FilterCriteria {
  sentence: string
  chartRules: string
  anyPattern: boolean
  depth: string
  exclusion: string
  group: string
  industry: string
  matter: string
  query: string
  wireOnly: boolean
  scope: string
  schedule: '' | 'exDate' | 'reportDate' | 'unlockDate'
  upcoming: string
  view: string
  direction: boolean
  sort: SortField
  newsScope: string
  check: boolean
  watched: boolean
  profit: boolean
  clear: boolean
  minScore: number | ''
  minCap: number | ''
  maxPE: number | ''
  maxVol: number | ''
}
