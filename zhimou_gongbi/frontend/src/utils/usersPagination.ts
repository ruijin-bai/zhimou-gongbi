import type { PaginatedResponse, User } from '../types'

type FetchPage = (page: number, pageSize: number) => Promise<{ data: PaginatedResponse<User> }>

/** /users 每页上限 100；成员选择必须读取所有页，不能静默截断。 */
export async function loadAllUsers(fetchPage: FetchPage): Promise<User[]> {
  const users: User[] = []
  const seen = new Set<string>()
  let total: number | null = null
  for (let page = 1; ; page += 1) {
    const { data } = await fetchPage(page, 100)
    if (!Array.isArray(data?.items) || !Number.isSafeInteger(data.total) || data.total < 0
      || data.page !== page || data.page_size !== 100 || (total !== null && data.total !== total)) {
      throw new Error('用户列表响应不完整，请重试')
    }
    total = data.total
    for (const user of data.items) {
      if (!user.id || seen.has(user.id)) throw new Error('用户列表响应不完整，请重试')
      seen.add(user.id)
      users.push(user)
    }
    if (users.length > total) throw new Error('用户列表响应不完整，请重试')
    if (users.length === total) return users
    if (data.items.length !== 100) throw new Error('用户列表未加载完整，请重试')
  }
}
