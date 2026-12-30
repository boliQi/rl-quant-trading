import { expect, test, type Page } from '@playwright/test'

const menu = (p: Page) => p.getByRole('combobox', { name: '首页布局' })
const top = (p: Page) => p.locator('.top-grid')
async function visit(page: Page) {
  await page.goto('/')
  await page.locator('.market-card').last().click()
  await expect(top(page).locator('.candidate').first()).toBeVisible()
  await expect(page.locator('.plan-preview .preview-actions')).toBeVisible()
}
test('the overview adapts to notebook height, remembering a deliberate density', async ({ page }) => {
  await visit(page)
  await expect(menu(page)).toHaveValue('auto')
  await page.setViewportSize({ width: 1366, height: 768 })
  const row = page.locator('.plan-board .candidate').first()
  const height = () => row.evaluate((e) => e.getBoundingClientRect().height)
  const shell = page.locator('.shell')
  await expect(shell).toHaveClass(/home-fit/)
  const fitted = await height()
  await menu(page).selectOption('roomy')
  await expect(shell).not.toHaveClass(/home-fit/)
  expect(await height()).toBeGreaterThan(fitted)
  await page.reload()
  await expect(menu(page)).toHaveValue('roomy')
  await expect(shell).not.toHaveClass(/home-fit/)
  await menu(page).selectOption('compact')
  await page.setViewportSize({ width: 1550, height: 980 })
  await expect(shell).toHaveClass(/home-fit/)
  await page.reload()
  await expect(menu(page)).toHaveValue('compact')
  await expect(row).toBeVisible()
  await expect(shell).toHaveClass(/home-fit/)
  await menu(page).selectOption('auto')
  await expect(shell).not.toHaveClass(/home-fit/)
  await page.setViewportSize({ width: 1366, height: 768 })
  await expect(shell).toHaveClass(/home-fit/)
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(menu(page)).toHaveCount(0)
  await expect(shell).not.toHaveClass(/home-fit/)
})
test('board, quote actions and risk notices remain usable at short and narrow sizes', async ({ page }) => {
  await visit(page)
  const selectors = [
    '.app-head',
    '.market-card',
    '.top-grid',
    '.candidate-table .candidate',
    '.plan-board',
    '.board-links',
    '.plan-preview',
    '.preview-actions',
  ].join(',')
  for (const [width, height] of [
    [1366, 768],
    [1280, 720],
    [1536, 864],
    [1200, 720],
    [1100, 768],
    [1024, 768],
    [982, 768],
    [940, 760],
    [901, 740],
    [900, 740],
    [810, 690],
    [390, 844],
    [320, 660],
  ]) {
    await page.setViewportSize({ width, height })
    await expect
      .poll(() =>
        page
          .locator(selectors)
          .evaluateAll((nodes) => Math.max(...nodes.map((el) => el.scrollWidth - el.clientWidth))),
      )
      .toBeLessThan(2)
    if (width >= 901) {
      await expect(menu(page)).toBeVisible()
      if (width >= 1280) {
        for (const el of [
          page.locator('.plan-board .test-note'),
          page.locator('.plan-board .candidate').last(),
          page.locator('.plan-board .board-links'),
          page.locator('.preview-actions'),
        ]) {
          await expect(el).toBeInViewport({ ratio: 0.99 })
        }
      }
    }
    if (width > 980 && height >= 720) {
      await expect(page.locator('.sidebar-bottom .nav-link')).toBeInViewport({ ratio: 0.98 })
    }
  }
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.locator('.board-links .move-trigger').click()
  await expect(page.locator('.move-dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '切换侧栏' }).click()
  await expect(page.locator('.shell')).toHaveClass(/collapsed/)
  await page.locator('.nav-link[title="行情中心"]').first().click()
  await expect(page.locator('.home-density')).toHaveCount(0)
  await expect(page.locator('.shell')).not.toHaveClass(/home-fit/)
})
