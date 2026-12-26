import { csv } from './data'
import { dt, labels, num, safeLink } from './format'
import type { Home, Indicator, Plan, ReferenceLead } from './types'

export function leadState(record?: ReferenceLead) {
  if (!record || record.status === 'unchecked') return '未完成查询'
  if (record.status === 'partial') return '来源不全或使用旧缓存'
  return record.count ? '已查 · ' + record.count + ' 条' : '已查无匹配'
}

export const readingScopes = {
  all: '全部计划',
  priority: '标题待核',
  gap: '资料缺口',
  appointment: '公司日程',
} as const
export type ReadingScope = keyof typeof readingScopes

export function indicatorText(v: Indicator) {
  return v.name + ' ' + num(v.value, Math.abs(v.value) < 10 ? 3 : 2) + v.unit
}

export function readingEntry(p: Plan, data: Home) {
  const market = data.markets[p.market]
  const refs = market.references?.[p.symbol]
  const report = refs?.report
  const gaps: string[] = []
  if (!refs?.recent || !report?.period) gaps.push('缺少近期财报')
  else {
    if (!report.published && !report.resultsNotice) gaps.push('财报披露日待核')
    if ([report.roe, report.salesYoY, report.profitYoY].some((v) => v == null)) gaps.push('财报指标不全')
  }
  const sources = [
    { key: 'filing', name: '公告', record: refs?.filing },
    { key: 'news', name: '新闻', record: refs?.news },
  ]
  for (const { name, record } of sources) {
    if (record?.status !== 'checked' || !record.lead) gaps.push(name + leadState(record))
  }
  const companies = (p.events || [])
    .filter((v) => v.symbol === p.symbol && v.day > p.asOf && v.day <= p.expires)
    .sort((a, b) => a.day.localeCompare(b.day))
  const policy = p.policy?.[0]
  const driver = p.industry?.items.find((v) => !v.stale)
  return {
    p,
    market,
    refs,
    report,
    sources,
    policy,
    driver,
    companies,
    gaps,
    priority: sources.some((v) => v.record?.priority),
    gap: gaps.length > 0,
    appointment: companies.length > 0,
  }
}
export type ReadingEntry = ReturnType<typeof readingEntry>

export function saveReferences(entries: ReadingEntry[], now: string) {
  // Deliberately exclude share counts, positions, portfolio budgets and private notes.
  csv(
    '知衡候选核查-' + dt(now, true).slice(0, 10),
    [
      '市场',
      '收盘日期',
      '资料快照时间',
      '周期交易日',
      '代码',
      '公司',
      '行业',
      '开盘观察日',
      '到期日',
      '原综合分',
      '观察状态',
      '入选依据',
      '风险提示',
      '标题待核',
      '资料缺口',
      '报告期末',
      '报表口径',
      '指标源披露日',
      '业绩公告日',
      '业绩公告来源',
      '业绩公告标题',
      '业绩公告链接',
      '营收同比%',
      '净利同比%',
      'ROE%',
      '财务来源',
      '行情与财务入口',
      ...['公告', '新闻'].flatMap((name) =>
        ['查询情况', '标题待核', '标题日期', '来源', '标题', '原文链接'].map((key) => name + key),
      ),
      '跟踪期公司日程',
      '首项日程链接',
      '行业核对问题',
      '行业指标',
      '指标期',
      '指标来源',
      '指标链接',
      '政策主题匹配',
      '政策日期',
      '发布机构',
      '政策链接',
    ],
    entries.map(({ p, market, refs, report: r, sources, driver, policy, companies, gaps, priority }) => [
      labels[p.market],
      p.asOf,
      market.created,
      p.horizon,
      p.symbol,
      p.name,
      p.sector,
      p.entry,
      p.expires,
      p.score,
      p.sizing.shares ? '模拟' : '仅观察',
      p.reason.join(' | '),
      [p.sizing.reason, ...p.warnings].filter(Boolean).join(' | '),
      priority ? '是' : '',
      gaps.join(' | '),
      r?.period,
      r?.kind,
      r?.published,
      r?.resultsNotice?.day,
      r?.resultsNotice?.source,
      r?.resultsNotice?.title,
      safeLink(r?.resultsNotice?.url),
      r?.salesYoY,
      r?.profitYoY,
      r?.roe,
      r?.source,
      safeLink(refs?.financialUrl),
      ...sources.flatMap(({ record }) => [
        leadState(record),
        record?.priority ? '是' : '',
        record?.lead?.day,
        record?.lead?.source,
        record?.lead?.title,
        safeLink(record?.lead?.url),
      ]),
      companies.map((v) => v.day + ' ' + v.title + ' · ' + v.source).join(' | '),
      safeLink(companies[0]?.url),
      p.industry?.question,
      driver ? indicatorText(driver) : '',
      driver?.period,
      driver?.source,
      safeLink(driver?.url),
      policy?.title,
      policy?.day,
      policy?.source,
      safeLink(policy?.url),
    ]),
  )
}
