# 智眸·工笔 — 多项目权限增量设计

| 文档信息 | 内容 |
|---------|------|
| 文档版本 | v1.0 |
| 编制人 | 高见远（架构师） |
| 编制日期 | 2026 |
| 文档状态 | 初稿（增量设计） |
| 依赖基线 | `docs/ARCHITECTURE.md` v2.0 + 现有代码 |
| 变更类型 | **增量**：User 单项目 → 多项目归属 |

> **需求来源**：用户提出"有的人需要多个项目的权限"。当前系统 User 通过单一 `project_id` 外键绑定到一个项目；admin 全局可见。升级后，非 admin 用户可以同时拥有多个项目的访问权限，可在 TopBar 下拉切换，数据按项目隔离。

---

## Part A: 增量设计

### 1. 实现方案

#### 1.1 核心挑战与对策

| 挑战 | 对策 |
|------|------|
| **单值→多值关系** | 新增 `user_project_links` 多对多关联表（user_id + project_id），替代 User.project_id 作为权限判定数据源 |
| **存量数据迁移** | 启动时幂等脚本：读取 `user.project_id` → `INSERT INTO user_project_links`；迁移后保留原列只读，未来版本清理 |
| **权限函数重写** | `effective_project_id()`：非 admin 从 user.project_links 取授权列表，匹配请求或 fallback 首个；`assert_project_access()`：检查资源 project_id ∈ 授权列表 |
| **API 兼容** | `PATCH /users/{id}` 新增 `project_ids: List[str]` 参数，同时保留 `project_id`（解析后同步写入 links 表）；`GET /users` 返回 `project_ids` 字段 |
| **前端多选 UI** | MUI `Autocomplete` 多选（Chip 展示），替换 UserManagePage 中单值 `Select`；项目选项由 `projectsApi.list(undefined, true)` 提供 |
| **项目列表过滤** | `GET /projects` 非 admin：从 `WHERE project_id = ?`（单值）改为 `WHERE id IN (SELECT project_id FROM user_project_links WHERE user_id = ?)`（多值），返回所有授权项目 |

#### 1.2 架构模式（不变）

- 前后端分离：FastAPI + React
- ORM：SQLAlchemy 2.0 async
- RBAC：admin 全局旁路，非 admin 走多项目授权列表
- 数据库：开发环境 SQLite（create_all + 幂等 ALTER），生产 PostgreSQL（Alembic）

---

### 2. 数据模型设计

#### 2.1 新增表：`user_project_links`

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `user_id` | UUID | PK, FK → users.id ON DELETE CASCADE | 用户标识 |
| `project_id` | UUID | PK, FK → projects.id ON DELETE CASCADE | 项目标识 |
| `created_at` | DateTime | NOT NULL, DEFAULT now | 分配时间 |

- **联合主键** `(user_id, project_id)`：防止重复分配
- **双向外键 CASCADE**：删除用户或项目时自动清理关联记录
- **无 is_active 等业务字段**：链接存在即授权；若用户被禁用，由 User.is_active 统一控制

#### 2.2 User 模型变更

```python
# 现有字段：保留（向后兼容，标记 deprecated）
project_id = Column(...)  # deprecated：仅用于存量迁移，新逻辑不再读写

# 新增关系
project_links = relationship("UserProjectLink", back_populates="user",
                              cascade="all, delete-orphan")
```

#### 2.3 Project 模型变更

```python
# 新增关系（替代原有 members，通过 project_id 的反向关系保留兼容）
member_links = relationship("UserProjectLink", back_populates="project",
                             cascade="all, delete-orphan")

# 保留原有 members（指向 User.project_id，deprecated）
```

#### 2.4 关系图（Mermaid 类图 — 增量部分）

```mermaid
classDiagram
    class User {
        +UUID id
        +string username
        +string password_hash
        +string full_name
        +UserRole role
        +bool is_active
        +UUID project_id «deprecated»
    }

    class UserProjectLink {
        +UUID user_id «PK,FK»
        +UUID project_id «PK,FK»
        +datetime created_at
    }

    class Project {
        +UUID id
        +string name
        +string code
        +ProjectStatus status
        +bool is_active
    }

    User "1" --> "*" UserProjectLink : has
    Project "1" --> "*" UserProjectLink : has
    UserProjectLink ..> User : user_id→id
    UserProjectLink ..> Project : project_id→id
```

#### 2.5 枚举与约束

- 无新增枚举
- admin 用户**不入** `user_project_links` 表（admin 通过 `UserRole.admin` 全局旁路，不需要项目授权记录）
- admin 用户可以被分配项目链接（为未来角色降级预留），但不影响权限判定逻辑

---

### 3. 权限函数改造

#### 3.1 `effective_project_id()` — 多项目版

```python
async def effective_project_id(
    user: User,
    requested: Optional[str],
    db: AsyncSession,
) -> Optional[str]:
    """计算实际生效的 project_id。

    - admin：使用前端传入的 requested（可为 None = 全部项目）
    - 非 admin：
        1. 从 user_project_links 加载授权项目 ID 列表
        2. 若无授权项目：返回 None（调用方自行处理）
        3. 若 requested 在授权列表内：返回 requested
        4. 否则：返回第一个授权项目 ID
    """
    if user.role == UserRole.admin:
        return requested

    # 加载授权项目列表（缓存到 user 对象上，避免重复查询）
    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        return None
    if requested and requested in authorized:
        return requested
    return authorized[0]
```

#### 3.2 `assert_project_access()` — 多项目版

```python
async def assert_project_access(
    user: User,
    resource_project_id: Optional[str],
    db: AsyncSession,
) -> None:
    """校验当前用户是否可访问某资源。

    - admin：放行。
    - 非 admin 且资源无归属：拒绝。
    - 非 admin 且无任何授权项目：拒绝（提示联系管理员）。
    - 非 admin 且资源归属不在授权列表内：拒绝。
    """
    if user.role == UserRole.admin:
        return
    if resource_project_id is None:
        raise ForbiddenException("无权限访问该资源")
    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        raise ForbiddenException("用户未分配任何项目，请联系管理员")
    if str(resource_project_id) not in authorized:
        raise ForbiddenException("无权限访问非归属项目的数据")
```

#### 3.3 辅助函数：`_get_authorized_project_ids()`

```python
async def _get_authorized_project_ids(user: User, db: AsyncSession) -> List[str]:
    """获取用户授权的项目 ID 列表（带内存缓存，同一请求周期内复用）。"""
    # 利用 SQLAlchemy relationship 或显式查询
    # 缓存到 request.state 或 user 对象的瞬态属性
    if hasattr(user, '_cached_project_ids'):
        return user._cached_project_ids

    from app.models.user_project_link import UserProjectLink
    result = await db.execute(
        select(UserProjectLink.project_id)
        .where(UserProjectLink.user_id == user.id)
    )
    ids = [str(row[0]) for row in result.all()]
    user._cached_project_ids = ids
    return ids
```

> **关键变化**：`effective_project_id` 和 `assert_project_access` 从 **同步函数** 变为 **async 函数**，因为需要查数据库加载授权列表。所有调用方需加 `await`。这是一次 breaking change，影响范围可控——仅 `api/projects.py`、各 service 中调用处。

#### 3.4 权限函数签名变迁对照

| 函数 | 旧签名 | 新签名 | 调用方改动 |
|------|--------|--------|-----------|
| `effective_project_id` | `(user, requested) -> Optional[str]` | `async (user, requested, db) -> Optional[str]` | 调用处加 `await` + 传 `db` |
| `assert_project_access` | `(user, resource_project_id) -> None` | `async (user, resource_project_id, db) -> None` | 调用处加 `await` + 传 `db` |

---

### 4. API 改动清单

#### 4.1 `GET /projects` — 返回所有授权项目

**改动文件**：`backend/app/services/project_service.py` 的 `list_projects()`

| 维度 | 旧行为 | 新行为 |
|------|--------|--------|
| admin | 返回所有 is_active=True 项目 | **不变** |
| 非 admin（有单项目） | 返回 `WHERE id = user.project_id` 的单个项目 | 返回 `WHERE id IN (授权列表)` 的**所有**授权项目 |
| 非 admin（无项目） | 返回空列表 | **不变** |

**实现**：将 `viewer.project_id == project.id` 替换为 `Project.id.in_(authorized_ids)`，`authorized_ids` 由新辅助函数获取。

#### 4.2 `PATCH /users/{id}` — 支持多项目分配

**改动文件**：`backend/app/schemas/user.py`、`backend/app/services/user_service.py`

```python
class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    project_id: Optional[str] = None       # deprecated：保留兼容，内部转为 project_ids
    project_ids: Optional[List[str]] = None  # 新增：多项目ID列表
```

**`update_user()` 逻辑**：

```
if data.project_ids is not None:
    1. DELETE FROM user_project_links WHERE user_id = ?
    2. INSERT INTO user_project_links (user_id, project_id) VALUES ...
    3. 同时更新 user.project_id = project_ids[0]（向后兼容，保留最近一个）
elif data.project_id is not None:
    # 兼容旧调用：单值→多值
    DELETE + INSERT project_ids[0]
```

#### 4.3 `GET /users` — 返回 `project_ids`

**改动文件**：`backend/app/services/user_service.py` 的 `_user_to_dict()`

```python
def _user_to_dict(user: User) -> dict:
    return {
        ...
        "project_id": ...,       # 保留（deprecated）
        "project_ids": [...],    # 新增：从 user.project_links 读取
        ...
    }
```

#### 4.4 `POST /users` — 创建时可传 `project_ids`

**改动文件**：`backend/app/schemas/user.py`

```python
class UserCreate(UserBase):
    password: str = ...
    project_id: Optional[str] = None       # deprecated
    project_ids: Optional[List[str]] = None  # 新增
```

`create_user()` 在创建用户后，若 `project_ids` 非空，写入 `user_project_links`。

#### 4.5 其他 API — 调用方适配

所有调用 `effective_project_id()` 和 `assert_project_access()` 的地方需要：
- 加 `await`
- 传 `db` 参数

影响文件清单（通过代码搜索确定）：

| 文件 | 调用函数 | 改动 |
|------|---------|------|
| `api/projects.py` | `assert_project_access(user, project_id)` | → `await assert_project_access(user, project_id, db)` |
| `services/daily_log_service.py` | `effective_project_id(user, requested)` | → `await effective_project_id(user, requested, db)` |
| `services/image_service.py` | 同上 | 同上 |
| `services/dashboard_service.py` | 同上 | 同上 |
| `services/report_service.py` | 同上 | 同上 |
| `services/workpoint_service.py` | 同上 | 同上 |
| `services/recognition_service.py` | 同上 | 同上 |

> 这些调用方适配属于 **机械性改动**（加 await + db），不改变业务逻辑。

---

### 5. 前端改动清单

#### 5.1 类型定义 `types/index.ts`

```typescript
export interface User {
  id: string
  username: string
  full_name: string
  role: UserRole
  is_active: boolean
  project_id?: string | null       // deprecated：保留兼容
  project_ids?: string[]           // 新增：多项目 ID 列表
  created_at: string
  updated_at: string
}
```

#### 5.2 `UserManagePage.tsx` — 单选 Select → 多选 Autocomplete

**改动范围**：项目分配列（表格中第 5 列"归属项目"）

| 维度 | 旧行为 | 新行为 |
|------|--------|--------|
| 控件 | MUI `Select` 单选下拉 | MUI `Autocomplete` + `multiple` + Chip |
| 值 | `project_id: string\|null` | `project_ids: string[]` |
| 保存 | `usersApi.update(id, { project_id })` | `usersApi.update(id, { project_ids })` |
| 展示 | 单个项目名称 | 多个 Chip 标签（项目名 + 编号） |
| 加载中 | `disabled` 属性 | `disabled` 属性 + loading 状态 |

**实现要点**：
- `handleProjectChange` 改为接收 `string[]`（项目 ID 数组）
- 对话框宽度适当加宽（`maxWidth="md"`）以适应多选组件
- 每行 `minWidth: 220` 保持

#### 5.3 `api/users.ts` — API 客户端适配

```typescript
update: (id: string, data: Partial<User> & { project_ids?: string[] }) =>
    client.patch(`/users/${id}`, data) as Promise<{ code: number; data: User }>,
```

实际上当前 `data: Partial<User>` 已可传入 `project_ids`，仅需确认类型推导正确。

#### 5.4 `ProjectContext.tsx` — 几乎无改动

- `projects` 列表已由后端 `/projects` 返回过滤后的结果（多项目版返回全部授权项目）
- `canSwitchProject`：`isAdmin || projects.length >= 1` → 改为 `isAdmin || projects.length > 1`（仅多项目时才可切换，单项目时锁定）
- `noProjectAssigned`：`!isAdmin && projects.length === 0` → 不变

**微调**：

```typescript
const canSwitchProject = isAdmin || projects.length > 1
// 旧：projects.length >= 1 → 单项目时也可"切换"（即锁定），改为 >1 更精确
```

#### 5.5 `TopBar.tsx` — 无改动

- 项目下拉由 `ProjectContext` 提供 `projects` 和 `currentProject`
- 后端 `GET /projects` 已按多项目过滤，前端无需感知

#### 5.6 `store/AuthContext.tsx` — 可能微调

如果 `AuthContext` 中缓存了 `user` 对象（含 `project_id`），需确认 `user.project_id` 仍可用（保留为第一个项目），新增 `user.project_ids` 不影响已有逻辑。

---

### 6. 迁移方案

#### 6.1 SQLite 开发环境

在 `database.py` 的 `_migrate_sqlite_incremental_columns()` 中新增迁移步骤：

```python
# 6. 多项目支持：新增 user_project_links 表 + 存量数据迁移
#    create_all 自动建 user_project_links 表（由 ORM 模型声明）
#    将 user.project_id → user_project_links（幂等：已存在则跳过）
link_rows = conn.execute(
    text("SELECT id, project_id FROM users WHERE project_id IS NOT NULL")
).fetchall()
existing_links = {
    (row[0], row[1])
    for row in conn.execute(
        text("SELECT user_id, project_id FROM user_project_links")
    ).fetchall()
}
for uid, pid in link_rows:
    if (uid, pid) not in existing_links:
        conn.execute(
            text(
                "INSERT INTO user_project_links (user_id, project_id, created_at) "
                "VALUES (:uid, :pid, CURRENT_TIMESTAMP)"
            ),
            {"uid": uid, "pid": pid},
        )
```

**幂等性保证**：
- `create_all` 建 `user_project_links` 表（表已存在则跳过）
- `INSERT` 前查询已有链接，`(user_id, project_id)` 已存在则跳过
- 多次启动重复执行不会产生重复数据或报错

#### 6.2 PostgreSQL 生产环境

通过 Alembic 迁移脚本（新增 `alembic/versions/002_multi_project.py`）：

```python
def upgrade():
    # 1. 建表
    op.create_table(
        'user_project_links',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('project_id', sa.UUID(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('user_id', 'project_id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    )
    # 2. 迁移存量
    op.execute("""
        INSERT INTO user_project_links (user_id, project_id, created_at)
        SELECT id, project_id, NOW()
        FROM users
        WHERE project_id IS NOT NULL
          AND (id, project_id) NOT IN (
              SELECT user_id, project_id FROM user_project_links
          )
    """)

def downgrade():
    op.drop_table('user_project_links')
```

#### 6.3 迁移后 clean-up（P2，非本次范围）

- `User.project_id` 列保留但标记 deprecated
- `User.project` 关系保留只读
- 未来版本可安全删除 `users.project_id` 列及相关索引

---

### 7. 时序图（核心流程）

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant FE as 前端
    participant BE as 后端
    participant DB as 数据库

    rect rgb(30, 111, 255, 0.08)
        Note over Admin,DB: 7.1 管理员为用户分配多项目
        Admin->>FE: 在 UserManagePage 多选项目
        FE->>BE: PATCH /users/{id} { project_ids: [A, B, C] }
        BE->>DB: DELETE FROM user_project_links WHERE user_id=?
        BE->>DB: INSERT INTO user_project_links (user_id, project_id) ×3
        BE->>DB: UPDATE users SET project_id=A (兼容)
        BE-->>FE: { user: { project_ids: [A,B,C] } }
    end

    rect rgb(255, 138, 0, 0.08)
        Note over FE,DB: 7.2 非admin用户获取项目列表（多项目）
        FE->>BE: GET /projects (JWT: user=技术员X)
        BE->>DB: SELECT project_id FROM user_project_links WHERE user_id=?
        BE->>DB: SELECT * FROM projects WHERE id IN (A,B,C) AND is_active=true
        BE-->>FE: [Project A, Project B, Project C]
        FE->>FE: TopBar 下拉展示 3 个项目可切换
    end

    rect rgb(30, 111, 255, 0.08)
        Note over FE,DB: 7.3 用户访问数据（权限校验）
        FE->>BE: GET /daily-logs?project_id=B (用户选中项目B)
        BE->>BE: effective_project_id(user, "B") → "B" ✅
        BE->>DB: SELECT * FROM daily_logs WHERE project_id='B'
        BE-->>FE: 项目B的日报列表
    end
```

---

## Part B: 任务分解

### 8. 依赖包列表

**无新增依赖**。本次改动为纯增量，使用的全部是现有技术栈中的库：

- 后端：SQLAlchemy（建表/查询）、Pydantic（schema 校验）、FastAPI（路由参数）
- 前端：MUI `Autocomplete`（已安装 `@mui/material@^5.15.0`）

---

### 9. 任务列表（有序、含依赖）

```json
[
  {
    "id": "T01",
    "name": "数据模型与持久化层改造（ORM 新表 + 幂等迁移 + Schema + 前端类型对齐）",
    "description": "(1) 新增 UserProjectLink ORM 模型（backend/app/models/user_project_link.py），声明 user_project_links 表（联合主键 user_id+project_id，双向外键 CASCADE，created_at）；(2) 修改 User 模型：新增 project_links 关系 + project_id 标记 deprecated；(3) 修改 Project 模型：新增 member_links 关系；(4) 修改 models/__init__.py 导出新模型；(5) database.py：在 _migrate_sqlite_incremental_columns() 中新增幂等迁移步骤——将存量 user.project_id 写入 user_project_links，已存在则跳过；(6) schemas/user.py：UserUpdate 新增 project_ids: Optional[List[str]]，保留 project_id 兼容；UserCreate 同；UserResponse 新增 project_ids；(7) 前端 types/index.ts：User 接口新增 project_ids?: string[]。",
    "dependencies": [],
    "priority": "P0",
    "files": [
      "backend/app/models/user_project_link.py",
      "backend/app/models/__init__.py",
      "backend/app/models/user.py",
      "backend/app/models/project.py",
      "backend/app/database.py",
      "backend/app/schemas/user.py",
      "frontend/src/types/index.ts"
    ]
  },
  {
    "id": "T02",
    "name": "后端权限引擎 + 服务层 + API 路由改造（多项目权限核心）",
    "description": "(1) core/permissions.py：effective_project_id() 和 assert_project_access() 改为 async，新增 _get_authorized_project_ids() 辅助函数，非 admin 从 user_project_links 加载授权列表；(2) services/user_service.py：_user_to_dict() 返回 project_ids（从 user.project_links 读取）；create_user() 支持 project_ids 写入 links 表；update_user() 支持 project_ids 参数（DELETE+INSERT 全量替换）；list_users() 的 project_id 过滤改为 JOIN user_project_links；(3) services/project_service.py：list_projects() 非 admin 路径从 WHERE id = user.project_id 改为 WHERE id IN (授权列表)；(4) api/users.py：无需改签名（project_ids 由 schema 承载），确认响应格式包含 project_ids；(5) api/projects.py：get_project 中 assert_project_access 调用加 await + db；(6) 全局适配：所有调用 effective_project_id / assert_project_access 的 service 文件加 await + db 参数（daily_log_service / image_service / dashboard_service / report_service / workpoint_service / recognition_service）。",
    "dependencies": ["T01"],
    "priority": "P0",
    "files": [
      "backend/app/core/permissions.py",
      "backend/app/services/user_service.py",
      "backend/app/services/project_service.py",
      "backend/app/api/users.py",
      "backend/app/api/projects.py",
      "backend/app/services/daily_log_service.py",
      "backend/app/services/image_service.py",
      "backend/app/services/dashboard_service.py",
      "backend/app/services/report_service.py",
      "backend/app/services/workpoint_service.py",
      "backend/app/services/recognition_service.py"
    ]
  },
  {
    "id": "T03",
    "name": "前端多项目分配 UI 改造（UserManagePage 多选 + API 客户端适配 + ProjectContext 微调）",
    "description": "(1) pages/UserManagePage.tsx：项目分配列从 MUI Select 单选改为 MUI Autocomplete multiple + Chip 多选；handleProjectChange 接收 string[] 而非 string|null；弹出对话框新增 project_ids 字段；(2) api/users.ts：确认 update 方法签名兼容 project_ids 参数（Partial<User> 已覆盖，可加显式类型提示）；(3) store/ProjectContext.tsx：canSwitchProject 逻辑从 projects.length >= 1 改为 projects.length > 1（仅多项目时可切换）；其余逻辑不变（projects 列表已由后端多项目过滤）；(4) store/AuthContext.tsx：如有缓存 user 对象，确认 project_ids 字段不影响已有逻辑；无需实质性改动。",
    "dependencies": ["T01", "T02"],
    "priority": "P0",
    "files": [
      "frontend/src/pages/UserManagePage.tsx",
      "frontend/src/api/users.ts",
      "frontend/src/store/ProjectContext.tsx",
      "frontend/src/store/AuthContext.tsx"
    ]
  }
]
```

#### 任务概览表

| 任务ID | 任务名称 | 文件数 | 依赖 | 优先级 |
|--------|---------|--------|------|--------|
| T01 | 数据模型与持久化层改造 | 7 | — | P0 |
| T02 | 后端权限引擎 + 服务层 + API 路由改造 | 11 | T01 | P0 |
| T03 | 前端多项目分配 UI 改造 | 4 | T01, T02 | P0 |

---

### 10. 共享知识（跨文件约定）

#### 10.1 权限函数调用约定

所有调用 `effective_project_id` 和 `assert_project_access` 的地方，必须按以下模式修改：

```python
# 旧（同步）
pid = effective_project_id(user, requested_pid)
assert_project_access(user, resource_pid)

# 新（异步 + db）
pid = await effective_project_id(user, requested_pid, db)
await assert_project_access(user, resource_pid, db)
```

#### 10.2 user_project_links 读写约定

- **读权限**：统一通过 `_get_authorized_project_ids(user, db)` 获取，不直接查表
- **写权限**：仅 `UserService.update_user()` 有权写入（DELETE + INSERT 全量替换）
- **admin**：不入 links 表，权限判定直接返回 `True`
- **删除用户/项目**：依赖 DB 外键 CASCADE 自动清理 links 记录

#### 10.3 响应格式约定

- `GET /users` 返回的 User 对象中：
  - `project_id`: 保留（首个授权项目 ID 或 null），向后兼容
  - `project_ids`: `string[]`，按 project.created_at 排序
- `PATCH /users/{id}` 接受 `project_ids: ["id1", "id2"]`，空数组 `[]` 表示清空所有授权

#### 10.4 前端 project_ids 处理

- `User.project_ids` 为 `string[]`，默认值 `[]`
- `User.project_id` 保留为 `string | null`，取 `project_ids[0] || null`
- 多选组件值变更时，直接传递完整 `string[]`

#### 10.5 向后兼容期

- `user.project_id` 列：保留 2 个大版本，标记 deprecated，读兼容
- `schemas/user.py` 的 `project_id` 字段：保留但标记 deprecated
- 旧 API 调用只传 `project_id`（不传 `project_ids`）：后端自动转为单元素数组写入 links 表

---

### 11. 任务依赖图

```mermaid
graph LR
    T01["T01: 数据模型与持久化层<br/>ORM新表+迁移+Schema+类型<br/>7文件"]
    T02["T02: 后端权限+服务+API<br/>permissions重写+service适配<br/>11文件"]
    T03["T03: 前端多项目分配UI<br/>UserManagePage多选+Context微调<br/>4文件"]

    T01 --> T02
    T01 --> T03
    T02 --> T03

    style T01 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T02 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T03 fill:#00C853,stroke:#00C853,color:#fff
```

#### 执行顺序

```
阶段1: T01（数据模型 + 迁移）→ 确保 DB 层 ready
阶段2: T02（后端权限重写）  → 核心逻辑改造 + 全量 adapter 适配
阶段3: T03（前端 UI 适配）  → 依赖 T01 类型 + T02 API
```

> T02 和 T03 **不可并行**：T03 的前端 UI 依赖 T02 的 API 就绪（`PATCH /users` 支持 `project_ids`）。

---

### 12. 待明确事项

| # | 待明确事项 | 当前假设 | 影响范围 |
|---|-----------|---------|---------|
| 1 | `user.project_id` 列何时正式删除？ | 保留 2 个大版本（如 v2.2 后清理），本期不删 | User 模型 |
| 2 | 非 admin 用户在 TopBar 切换项目后，当前页面数据是否需要自动刷新？ | 是。ProjectContext 已有 `projectKey` 自增机制，各页面监听后自动重取数据 | 前端所有页面 |
| 3 | admin 用户是否也需要分配项目（为将来角色降级预留）？ | 本期 admin 不入 `user_project_links`。若未来角色降级再补数据 | 权限逻辑 |
| 4 | 一个用户最多可分配多少个项目？ | 无硬性上限。MUI Autocomplete 多选无数量限制，DB 表无 UNIQUE 之外的限制 | 前端 UI |
| 5 | 创建用户时是否必填 project_ids？ | 否。创建时可空，保存后再由管理员分配 | UserCreate schema |
| 6 | 迁移后是否需要在管理后台显示"迁移成功"提示？ | 否。迁移为启动时静默执行，日志记录即可 | database.py |

---

## 附录：核心决策与风险

### A1. 为什么用独立关联表而非 JSON 数组？

| 方案 | 优点 | 缺点 |
|------|------|------|
| **JSON 数组**（`project_ids JSONB`） | 单表查询，无 JOIN | SQLite 不友好（JSON 函数有限），无法 FK 约束，无法 CASCADE |
| **多对多关联表**（选中方案） | FK 约束保证数据完整性，CASCADE 自动清理，标准 SQL 可移植 | 需 JOIN 查询 |

> 选择关联表是工程上最稳妥的方案，SQLite/PostgreSQL 通用。

### A2. 为什么不直接删 `user.project_id`？

- 现有 10+ 个 service 中有大量 `user.project_id` 引用
- 逐步废弃比一次性删除更安全
- 迁移脚本依赖该列读取存量数据
- P2 版本统一清理

### A3. 核心风险点

| 风险 | 等级 | 缓解措施 |
|------|------|---------|
| `effective_project_id` async 化导致调用链大量改动 | 中 | 已识别全部 7 个调用方，机械性改动（加 await + db），不易出错 |
| 迁移脚本在并发启动时可能重复插入 | 低 | `INSERT ... WHERE NOT EXISTS`（PG）/ 先查后插（SQLite），幂等 |
| 前端 UserManagePage 多选 UI 性能 | 低 | 项目数量通常 ≤ 20，MUI Autocomplete 完全可承载 |
| 存量数据迁移后 user.project_id 与 links 表不一致 | 低 | 迁移为单向（project_id → links），迁移后不再写 project_id |

---

*— 文档结束 —*
