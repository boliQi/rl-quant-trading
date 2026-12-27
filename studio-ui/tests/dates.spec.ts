import { test, expect } from '@playwright/test'
import { planDate } from '../src/format'
import { iCalendar, reviewDates } from '../src/reviewCalendar'
import type { BriefReport } from '../src/pocket'

test('a future year stays visible when reading a plan in December', () => {
  expect(planDate('2026-12-28', '2026-12-25')).toBe('12/28')
  expect(planDate('2027-04-02', '2026-12-25')).toBe('2027/04/02')
  expect(planDate('2027-04-02')).toBe('2027/04/02')
  expect(planDate(null)).toBe('—')
})
test('calendar escapes text, folds by UTF8 bytes, and limits scope to fresh dates', () => {
  const make = (market: string, stale = false) => ({
    market,
    stale,
    asOf: '2026-12-25',
    groups: {
      '5': { items: [{ symbol: '000001.SZ' }, { symbol: 'ABC,DEF;GHI\r\nEND:VEVENT\r\nBEGIN:VALARM' }] },
      '63': { items: [{ symbol: 'CODE' }] },
    },
    checkpoints: [
      { day: '2026-12-23', at: '2026-12-23T01:30:00Z', steps: [{ key: 'entry', h: '5' }] },
      {
        day: '2026-12-28',
        at: '2026-12-28T01:30:00Z',
        steps: [
          { key: 'entry', h: '5' },
          { key: 'entry', h: '63' },
        ],
      },
      { day: '2027-04-02', at: '2027-04-02T07:45:00Z', steps: [{ key: 'expires', h: '63' }] },
    ],
  })
  const report = {
    created: '2026-12-27T08:00:00+08:00',
    markets: [make('hk', true), make('cn')],
  } as unknown as BriefReport
  const ics = iCalendar(report)
  expect(ics.split('\r\n').every((v) => Buffer.byteLength(v) <= 75)).toBeTruthy()
  const raw = ics.replace(/\r\n /g, '')
  expect(raw).toMatch(/^BEGIN:VCALENDAR\r\nVERSION:2.0/)
  expect(raw).toContain('DTSTAMP:20261227T000000Z\r\nDTSTART:20261228T013000Z\r\nDTEND:20261228T014000Z')
  expect(raw).toContain('ABC\\,DEF\\;GHI\\nEND:VEVENT\\nBEGIN:VALARM')
  expect(raw).not.toContain('\r\nBEGIN:VALARM')
  expect(raw).toContain('静态日程')
  expect(raw.match(/^BEGIN:VEVENT/gm)).toHaveLength(2)
  expect(raw.match(/^END:VEVENT/gm)).toHaveLength(2)
  expect(raw.endsWith('END:VCALENDAR\r\n')).toBe(true)
  expect(iCalendar(report, 'hk')).toBe('')
  expect(reviewDates(report, 'cn', '5')).toHaveLength(1)
  expect(iCalendar(report, 'cn', '63')).not.toContain('000001.SZ')
  expect(iCalendar(report, 'cn', '63')).toContain('CODE')
})
