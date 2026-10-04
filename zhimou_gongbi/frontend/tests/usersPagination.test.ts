import test from 'node:test'
import assert from 'node:assert/strict'
import { loadAllUsers } from '../src/utils/usersPagination.ts'
import type { User } from '../src/types/index.ts'

test('loads users beyond the first 100 without exceeding the API limit', async () => {
  const rows = Array.from({ length: 201 }, (_, i) => ({ id: String(i) }) as User)
  const requests: number[] = []
  const result = await loadAllUsers(async (page, pageSize) => {
    assert.equal(pageSize, 100)
    requests.push(page)
    return { data: { items: rows.slice((page - 1) * pageSize, page * pageSize), total: rows.length, page, page_size: pageSize } }
  })
  assert.deepEqual(requests, [1, 2, 3])
  assert.deepEqual(result, rows)
})

test('empty user lists finish on the first page', async () => {
  let calls = 0
  assert.deepEqual(await loadAllUsers(async (page, page_size) => {
    calls += 1
    return { data: { items: [], total: 0, page, page_size } }
  }), [])
  assert.equal(calls, 1)
})

test('a later page failure rejects the whole load instead of showing partial members', async () => {
  await assert.rejects(loadAllUsers(async (page, page_size) => {
    if (page === 2) throw new Error('第二页不可用')
    return { data: { items: Array.from({ length: 100 }, (_, i) => ({ id: String(i) } as User)), total: 101, page, page_size } }
  }), /第二页不可用/)
})

test('duplicate members and changing totals invalidate the complete read', async () => {
  for (const mode of ['duplicate', 'total']) {
    await assert.rejects(loadAllUsers(async (page, page_size) => ({ data: {
      items: page === 1 ? Array.from({ length: 100 }, (_, i) => ({ id: String(i) } as User)) : [{ id: mode === 'duplicate' ? '0' : '100' } as User],
      total: page === 2 && mode === 'total' ? 102 : 101, page, page_size,
    } })), /响应不完整/)
  }
})

test('invalid page metadata and short partial pages cannot authorize member changes', async () => {
  for (const metadata of [{ page: 2, page_size: 100 }, { page: 1, page_size: 200 }]) {
    await assert.rejects(loadAllUsers(async () => ({ data: { items: [], total: 0, ...metadata } })), /响应不完整/)
  }
  await assert.rejects(loadAllUsers(async (page, page_size) => ({ data: {
    items: [{ id: 'first' } as User], total: 2, page, page_size,
  } })), /未加载完整/)
})

test('an incomplete empty page fails instead of looping or hiding missing users', async () => {
  await assert.rejects(loadAllUsers(async (page, page_size) => ({
    data: { items: [], total: 1, page, page_size },
  })), /未加载完整/)
})
