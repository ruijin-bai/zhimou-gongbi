import { test, expect } from '@playwright/test'

const ADMIN = { username: 'admin', password: 'admin123' }
const TECHNICIAN = { username: 'technician', password: 'tech123' }

async function login(page, account) {
  await page.goto('/login')
  await page.getByLabel('用户名').fill(account.username)
  await page.getByLabel('密码').fill(account.password)
  await page.getByRole('button', { name: /^登录$/ }).click()
  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(page.getByText('智眸·工笔').first()).toBeVisible()
}

async function logout(page) {
  await page.getByRole('button', { name: '打开用户菜单' }).click()
  await page.getByText('退出登录', { exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
}

async function expectHealthyAppPage(page, path) {
  const pageErrors = []
  const handler = (error) => pageErrors.push(error.message)
  page.on('pageerror', handler)
  await page.goto(path)
  await expect(page.locator('main')).toBeVisible()
  await expect(page.getByText('智眸·工笔').first()).toBeVisible()
  await expect(page.locator('main')).not.toBeEmpty()
  page.off('pageerror', handler)
  expect(pageErrors, `${path} 发生浏览器运行时异常`).toEqual([])
}

test.describe('Release Quality Gate', () => {
  test('admin can login, switch projects, open core pages and logout', async ({ page }) => {
    await login(page, ADMIN)

    const projectSelect = page.getByRole('combobox').first()
    await expect(projectSelect).toBeEnabled()
    await projectSelect.click()
    const options = page.getByRole('option')
    await expect(options.first()).toBeVisible()
    expect(await options.count()).toBeGreaterThan(1)
    await page.keyboard.press('Escape')

    for (const path of ['/images', '/records', '/issues', '/data-assets', '/project-config', '/settings/users']) {
      await expectHealthyAppPage(page, path)
    }

    await logout(page)
  })

  test('technician is project-locked and cannot enter admin user settings', async ({ page }) => {
    await login(page, TECHNICIAN)

    const projectSelect = page.getByRole('combobox').first()
    await expect(projectSelect).toBeDisabled()

    await page.goto('/settings/users')
    await expect(page).toHaveURL(/\/dashboard$/)
    await expect(page.getByText('智眸·工笔').first()).toBeVisible()
  })

  test('invalid password is rejected without leaving login page', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('用户名').fill('admin')
    await page.getByLabel('密码').fill('wrong-password')

    const loginResponse = page.waitForResponse(
      (response) => response.url().includes('/api/v1/auth/login') && response.request().method() === 'POST',
    )
    await page.getByRole('button', { name: /^登录$/ }).click()
    const response = await loginResponse

    expect(response.status()).toBe(401)
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('alert')).toBeVisible()
  })
})
