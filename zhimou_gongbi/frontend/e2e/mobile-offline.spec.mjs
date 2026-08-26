import { test, expect } from '@playwright/test'

const ADMIN = { username: 'admin', password: 'admin123' }
const ONE_PIXEL_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2vHsAAAAASUVORK5CYII=',
  'base64',
)

async function mobileLogin(page) {
  await page.goto('/mobile/')
  await page.getByLabel('账号').fill(ADMIN.username)
  await page.getByLabel('密码').fill(ADMIN.password)
  await page.getByRole('button', { name: '登录并进入采集' }).click()
  await expect(page.getByText('现场采集端').first()).toBeVisible()
  await expect(page.getByLabel('当前项目')).toBeEnabled()
}

function findFirstActiveLeafPath(nodes, path = []) {
  for (const node of nodes) {
    const children = node.children || []
    if (children.length) {
      const found = findFirstActiveLeafPath(children, [...path, node.id])
      if (found) return found
    } else if (node.status === 'active') {
      return [...path, node.id]
    }
  }
  return null
}

async function getSelectableLeafPath(page) {
  const token = await page.evaluate(() => localStorage.getItem('zhimou:mobile:token'))
  const projectId = await page.getByLabel('当前项目').inputValue()
  expect(token).toBeTruthy()
  expect(projectId).toBeTruthy()

  const origin = new URL(page.url()).origin
  const response = await page.request.get(
    `${origin}/api/v1/workpoints/tree?project_id=${encodeURIComponent(projectId)}`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  expect(response.status()).toBe(200)
  const body = await response.json()
  const pickerRoots = (body.data || []).filter((node) => (node.children || []).length > 0)
  const path = findFirstActiveLeafPath(pickerRoots)
  expect(path, 'seed project must contain a picker-visible path to an active leaf').toBeTruthy()
  return path
}

async function selectFirstLeaf(page) {
  const path = await getSelectableLeafPath(page)
  await page.getByRole('button', { name: /选择分部分项/ }).click()
  const dialog = page.getByRole('dialog', { name: '选择分部分项' })
  await expect(dialog).toBeVisible()

  for (let levelIndex = 0; levelIndex < path.length; levelIndex += 1) {
    const nodeId = path[levelIndex]
    const select = dialog.locator('select').nth(levelIndex)
    await expect(select).toBeVisible()
    await expect.poll(
      async () => select.locator(`option[value="${nodeId}"]`).count(),
      { message: `workpoint level ${levelIndex + 1} should contain ${nodeId}` },
    ).toBe(1)
    await select.selectOption(nodeId)
  }

  const confirm = dialog.getByRole('button', { name: '确认选择' })
  await expect(confirm).toBeEnabled()
  await confirm.click()
  await expect(dialog).toBeHidden()
}

async function setGalleryFile(page, filename, submitButtonName) {
  await page.locator('input[type="file"][multiple]').setInputFiles({
    name: filename,
    mimeType: 'image/png',
    buffer: ONE_PIXEL_PNG,
  })
  await expect(page.getByAltText('待上传 1')).toBeVisible()
  await expect(page.getByRole('button', { name: submitButtonName })).toBeEnabled()
}

async function expectQueueStored(page) {
  await expect(page.getByText('待上传', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('1 个文件', { exact: true }).first()).toBeVisible()
}

async function expectQueueSynced(page) {
  await expect(page.getByText('没有待上传的现场数据')).toBeVisible({ timeout: 15_000 })
}

async function countFilenameOnServer(page, filename) {
  const token = await page.evaluate(() => localStorage.getItem('zhimou:mobile:token'))
  const projectId = await page.getByLabel('当前项目').inputValue()
  expect(token).toBeTruthy()
  expect(projectId).toBeTruthy()

  const origin = new URL(page.url()).origin
  const response = await page.request.get(
    `${origin}/api/v1/images?project_id=${encodeURIComponent(projectId)}&page_size=100`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  expect(response.status()).toBe(200)
  const body = await response.json()
  return body.data.items.filter((item) => item.original_filename === filename).length
}

test.describe('Mobile weak-network release gate', () => {
  test('offline capture is stored locally and resumes after reconnect', async ({ page, context }) => {
    await mobileLogin(page)
    await selectFirstLeaf(page)

    await context.setOffline(true)
    await expect(page.getByText('离线', { exact: true })).toBeVisible()

    const filename = `offline-resume-${Date.now()}.png`
    await setGalleryFile(page, filename, '保存到待传队列')
    await page.getByRole('button', { name: '保存到待传队列' }).click()
    await expect(page.getByText('当前离线，影像已保存到本机待传队列')).toBeVisible()
    await expectQueueStored(page)

    await context.setOffline(false)
    await expect(page.getByText('在线', { exact: true })).toBeVisible()
    await expectQueueSynced(page)
    await expect.poll(() => countFilenameOnServer(page, filename), { timeout: 10_000 }).toBe(1)
  })

  test('lost success response retries without creating duplicate image', async ({ page, context }) => {
    await mobileLogin(page)
    await selectFirstLeaf(page)

    const filename = `lost-response-${Date.now()}.png`
    let intercepted = 0
    let upstreamStatus = 0
    await page.route('**/api/v1/images/upload', async (route) => {
      intercepted += 1
      const response = await route.fetch()
      upstreamStatus = response.status()
      await context.setOffline(true)
      await route.abort('failed')
    }, { times: 1 })

    await setGalleryFile(page, filename, '提交到影像库')
    await page.getByRole('button', { name: '提交到影像库' }).click()
    await expect(page.getByText('离线', { exact: true })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('网络中断，影像已转入本机待传队列')).toBeVisible({ timeout: 15_000 })
    await expectQueueStored(page)

    expect(intercepted).toBe(1)
    expect(upstreamStatus).toBe(200)

    await context.setOffline(false)
    await expect(page.getByText('在线', { exact: true })).toBeVisible()
    await expectQueueSynced(page)
    await expect.poll(() => countFilenameOnServer(page, filename), { timeout: 10_000 }).toBe(1)
  })
})
