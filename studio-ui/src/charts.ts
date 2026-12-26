import { dark, greenUp } from './state'
export function colors() {
  const d = dark.value,
    g = greenUp.value
  const red = d ? '#ff777d' : '#d74e53',
    green = d ? '#38c9a0' : '#07856c'
  return {
    up: g ? green : red,
    down: g ? red : green,
    red,
    green,
    brand: d ? '#42d2b3' : '#0a8b7c',
    soft: d ? '#294151' : '#e7edf1',
    sub: d ? '#9bafc0' : '#6f7e8c',
    ink: d ? '#e9f0f6' : '#273a4a',
    surface: d ? '#172c3f' : '#ffffff',
    blue: d ? '#91b6fa' : '#526ec6',
    index: d ? '#b1bed0' : '#899aab',
    gold: d ? '#ecc275' : '#c48828',
    violet: d ? '#bf9ef0' : '#8760c2',
  }
}
export function themeChart() {
  const c = colors()
  return {
    animation: false,
    textStyle: { color: c.sub, fontFamily: 'Inter, Microsoft YaHei UI, sans-serif', fontSize: 11 },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: c.surface,
      borderColor: c.soft,
      padding: 12,
      textStyle: { color: c.ink, fontSize: 12 },
      axisPointer: { type: 'line', lineStyle: { color: c.index, type: 'dashed' } },
    },
  }
}
export const axis = () => ({
  axisLine: { show: false },
  axisTick: { show: false },
  axisLabel: { color: colors().sub, fontSize: 10.5, hideOverlap: true, margin: 10 },
  splitLine: { show: true, lineStyle: { color: colors().soft, type: 'dashed' } },
})
