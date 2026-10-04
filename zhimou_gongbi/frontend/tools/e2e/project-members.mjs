/** 成员弹窗真实浏览器回归。所有 API 都在浏览器内拦截，仅用合成用户。 */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { chromium } from 'playwright'

// 先在前端目录启动 Vite：npm run dev -- --host 127.0.0.1 --port 4187
const base = process.env.WB_BASE || 'http://127.0.0.1:4187'
const root = process.env.WB_FRONTEND_ROOT || fileURLToPath(new URL('../../', import.meta.url))
const output = path.join(root, '.runtime', 'project-members')
await mkdir(output, { recursive: true })
await writeFile(path.join(output, 'index.html'), '<div id="root"></div><script type="module" src="./harness.tsx"></script>')
await writeFile(path.join(output, 'harness.tsx'), `
import React, { useState } from 'react'
import { createRoot } from 'react-dom/client'
import ProjectMembersDialog from '/src/components/project/ProjectMembersDialog.tsx'
function Harness() {
  const [project, setProject] = useState(null)
  return <><button onClick={() => setProject({id: 'project-A', name: '合成项目A'})}>打开项目A</button>
    <button onClick={() => setProject({id: 'project-B', name: '合成项目B'})}>打开项目B</button>
    <ProjectMembersDialog open={!!project} project={project} onClose={() => setProject(null)} onSaved={() => {}} /></>
}
createRoot(document.getElementById('root')).render(<Harness />)
`)

const users = Array.from({ length: 201 }, (_, i) => ({
  id: `user-${i}`, username: `synthetic-${i}`, full_name: `合成成员${i}`,
  role: 'technician', is_active: true,
  project_ids: i < 101 ? ['project-A', 'other-project'] : i === 200 ? ['other-project'] : [],
}))
users.push({ id: 'admin', username: 'admin', full_name: '合成管理员', role: 'admin', is_active: true })
const requests = []
const patches = []
const errors = []
let failLoad = true
let failPatch = false
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  page.on('pageerror', e => errors.push(e.message))
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    const url = new URL(route.request().url())
    const respond = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (route.request().method() === 'PATCH') {
      if (failPatch) return respond(403, { message: '合成权限拒绝' })
      const body = route.request().postDataJSON()
      const user = users.find(u => u.id === url.pathname.split('/').at(-1))
      assert.ok(user)
      patches.push({ id: user.id, ...body })
      user.project_ids = body.project_ids
      return respond(200, { code: 200, data: user })
    }
    assert.equal(url.pathname, '/api/v1/users')
    const pageNumber = Number(url.searchParams.get('page'))
    const pageSize = Number(url.searchParams.get('page_size'))
    const projectId = url.searchParams.get('project_id')
    requests.push({ page: pageNumber, pageSize, projectId })
    assert.ok(pageSize >= 1 && pageSize <= 100, '用户查询不能超过后端上限')
    if (failLoad) {
      failLoad = false
      return respond(503, { message: '合成加载失败' })
    }
    const rows = projectId ? users.filter(u => u.project_ids?.includes(projectId)) : users
    return respond(200, { code: 200, data: { items: rows.slice((pageNumber - 1) * pageSize, pageNumber * pageSize), total: rows.length, page: pageNumber, page_size: pageSize } })
  })
  await page.goto(`${base}/.runtime/project-members/index.html`)
  await page.getByRole('button', { name: '打开项目A' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('alert').filter({ hasText: '合成加载失败' }).waitFor()
  assert.equal(await dialog.getByText('暂无成员', { exact: true }).count(), 0)
  await dialog.getByRole('button', { name: '重读成员' }).click()
  await dialog.getByText('已分配成员（101）', { exact: true }).waitFor()
  await dialog.getByRole('combobox').click()
  assert.equal(await page.getByRole('option').count(), 100)
  assert.equal(await page.getByRole('option', { name: /合成管理员/ }).count(), 0)
  assert.equal(await page.getByRole('option', { name: /合成成员0（/ }).count(), 0)
  await page.getByRole('option', { name: /合成成员200（/ }).click()
  await dialog.getByRole('button', { name: '加入', exact: true }).click()
  await dialog.getByText('已分配成员（102）', { exact: true }).waitFor()
  const member = dialog.getByRole('listitem').filter({ has: page.getByText('合成成员100', { exact: true }) })
  await member.getByRole('button').click()
  await dialog.getByText('已分配成员（101）', { exact: true }).waitFor()
  assert.deepEqual(patches, [{ id: 'user-200', project_ids: ['other-project', 'project-A'] }, { id: 'user-100', project_ids: ['other-project'] }])
  await page.screenshot({ path: path.join(output, 'members.png') })
  failPatch = true
  await dialog.getByRole('listitem').filter({ has: page.getByText('合成成员0', { exact: true }) }).getByRole('button').click()
  await dialog.getByRole('alert').filter({ hasText: '合成权限拒绝' }).waitFor()
  await dialog.getByText('已分配成员（101）', { exact: true }).waitFor()
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('button', { name: '打开项目B' }).click()
  await page.getByRole('dialog').getByText('暂无成员', { exact: true }).waitFor()
  assert.ok(requests.some(r => r.page === 2 && r.projectId === null))
  assert.ok(requests.some(r => r.page === 3 && r.projectId === null))
  assert.deepEqual(errors, [])
  console.log('PASS: 每页≤100、跨页成员/候选、失败重试、加入/移除保留其他项目、权限失败、切换项目；无未处理错误。API全部为浏览器合成拦截。')
} finally {
  await browser.close()
}
