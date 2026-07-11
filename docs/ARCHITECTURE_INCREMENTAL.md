# 增量架构设计：项目管理员 CRUD 与用户-项目归属隔离

| 文档信息 | 内容 |
|---------|------|
| 文档版本 | v1.0（增量 / 仅描述本次变更，复用既有生产级底座） |
| 编制人 | 高见远（架构师） |
| 编制日期 | 2026 |
| 关联文档 | `ARCHITECTURE.md` v2.0（全量）、`PRD_project_management_incremental.md` v1.0 |
| 范围 | 管理员界面化项目增删/停用 + 用户-项目归属绑定 + 后端强制数据隔离 |

> **增量说明**：本文件不重复全量架构，仅描述本次增量在既有 `projects` 实体 + 全链路 `project_id` 之上的**设计变更、接口变更、任务分解**。已确认的决策（主理人齐活林拍板）直接采用，不再回到待确认态。

---

## 一、实现方案 + 框架选型

**沿用既有技术栈，不引入新框架**：FastAPI 0.109 + SQLAlchemy 2.0 async + PostgreSQL 15 + Alembic；前端 React 18 + TS + MUI 5 + Tailwind 3 + React Router 6 + Axios。本次变更不涉及 AI 服务层、文件存储层、报表导出层。

### 1.1 核心技术挑战与对策

| 挑战 | 对策 |
|------|------|
| **数据隔离必须在后端强制**（不依赖前端） | API 层统一注入 `effective_project_id(user, requested)`：admin 用前端传入（可空=全部）；非 admin 强制 `= user.project_id`，忽略前端传入。所有 list/detail 接口与创建类接口均经此函数。 |
| **`/projects` 写接口无角色校验**（约束1缺口） | 写操作（POST/PUT/DELETE）统一加 `require_roles([UserRole.admin])`，非 admin 返回 **403**。 |
| **`User` 无项目字段**（约束2缺口） | `User` 增加单值 `project_id`（UUID，可空，FK→projects，索引）；admin 为 NULL=全局可见。Alembic 迁移加列。 |
| **`delete_project` 直接 `db.delete` 触发级联误删**（约束3缺口） | 改写 `delete_project`：默认先计数 workpoints/images/daily_logs/weekly_reports/monthly_reports，**任一 >0 且 `force≠true` → 抛 409（data 含各表计数）**；仅 `?force=true`（二次确认）才级联物理删除。DB 层 `ON DELETE CASCADE` 已覆盖子表，无需额外代码。 |
| **TopBar 项目切换对技术员未做成员过滤**（约束4缺口） | `GET /projects` 后端按角色过滤（非 admin 仅返回归属项目）；前端下拉内容天然受限，且非 admin **禁用切换**（Select `disabled`）。 |
| **迁移策略**（现有库已有 4 项目 seed） | 采用 **Alembic 修订 `002_project_isolation`** 加两列；改造 `init_db()` 为先执行 `alembic upgrade head`、再以 `create_all` 兜底全新空库。避免 `create_all` 无法给存量表加列的缺陷，满足"不破坏已有 seed 数据"。 |

### 1.2 关键设计决策（已定）

- **Q1 单项目归属**：`User.project_id` 单值 UUID，可空。admin=NULL。
- **Q2 删除策略**：「停用优先 + 硬删前置校验」。
  - **`Project` 状态扩展方案**：经确认现有 `ProjectStatus` = `active/completed/paused`（业务阶段语义）。**本设计选择新增布尔 `is_active`（默认 True），而非扩展枚举加 `archived`**。理由：① 避免 PostgreSQL 枚举 `ALTER TYPE ADD VALUE` 的迁移摩擦；② 语义更清晰——`status` 表达"业务阶段"（在建/完工/暂停），`is_active` 表达"生命周期"（启用/停用），二者可组合（如"已完工且已停用"）。停用=置 `is_active=False`；恢复=置 `True`。
  - 删除：`DELETE /projects/{id}` 默认拦截有下挂数据者（409）；显式 `?force=true` 才级联物理删除。
- **Q3 管理员不绑项目、全局可见**：admin 的 `project_id`=NULL；`GET /projects` 对 admin 返回全部（含 `is_active=False`），对非 admin 仅返回其归属项目。
- **Q4 除 admin 外所有角色按 project_id 过滤**：技术员/项目经理/管理层/资料员一视同仁，后端从 `user.project_id` 强制注入过滤；越权访问非归属 ID 返回 **403**。
- **Q5 seed**：改造 `seed.py`，技术员/工程师默认绑定 `IBETO-2024`，admin 不绑（`project_id=NULL`）。

---

## 二、文件列表及相对路径

> 标注【新增】/【修改】；仅列本次增量涉及文件，未列出的既有文件沿用。

### 后端（Python / FastAPI）

| 文件 | 标记 | 说明 |
|------|------|------|
| `backend/app/models/user.py` | 【修改】 | `User` 增加 `project_id` 列（UUID, FK→projects.id `ondelete=SET NULL`, 可空, 索引）+ `project` 关系 |
| `backend/app/models/project.py` | 【修改】 | `Project` 增加 `is_active` 列（Boolean, 默认 True, 非空）+ `members` 关系（反向指向 User.project_id） |
| `backend/app/schemas/user.py` | 【修改】 | `UserCreate`/`UserUpdate`/`UserResponse` 增加 `project_id: Optional[str]=None`；`UserResponse` 序列化含 `project_id` |
| `backend/app/schemas/project.py` | 【修改】 | `ProjectUpdate`/`ProjectResponse` 增加 `is_active`；`ProjectResponse` 增加 `is_active`、`workpoint_count`（可选，用于列表展示） |
| `backend/app/core/permissions.py` | 【修改】 | 新增 `require_admin`（= `require_roles([UserRole.admin])`）；新增 `effective_project_id(user, requested)` 与 `assert_project_access(user, resource_project_id)` 两个纯函数 helper |
| `backend/app/core/project_filter.py` | 【新增】 | 可选：将 `effective_project_id` / `assert_project_access` 抽到独立模块，避免 permissions.py 膨胀（二选一，推荐放 permissions.py） |
| `backend/app/core/exceptions.py` | 【修改】 | 新增 `ConflictException`（code=409，带 `data` 传各表计数） |
| `backend/app/dependencies.py` | 【修改】 | 可选导出 `require_admin` 便捷依赖（或直接复用 permissions.require_roles） |
| `backend/app/api/projects.py` | 【修改】 | 写接口加 admin 校验；`GET /projects` 按角色过滤 + `include_inactive` 参数；`DELETE` 加 `force` 参数 + 前置校验；`PUT` 支持 `is_active`（停用/恢复） |
| `backend/app/services/project_service.py` | 【修改】 | `list_projects` 支持角色过滤与 `is_active`；`delete_project` 增加 `force` 参数 + `count_descendants` 计数校验；`project_to_dict` 增加 `is_active`；`update_project` 支持 `is_active` |
| `backend/app/api/users.py` | 【修改】 | `GET /users` 增加 `project_id` 过滤参数（admin）；`PATCH /users/{id}` 已可经 schema 设置 `project_id` |
| `backend/app/services/user_service.py` | 【修改】 | `list_users` 支持 `project_id` 过滤；`create_user`/`update_user` 写入 `project_id`；`_user_to_dict` 增加 `project_id` |
| `backend/app/api/workpoints.py` | 【修改】 | `list_workpoints` 注入 `effective_project_id`；`get_parts` 等非 admin 校验 workpoint 归属（403） |
| `backend/app/api/images.py` | 【修改】 | `list_images` 注入 `effective_project_id`；`get_image`/`file`/`thumbnail`/`related-logs` 加 project 归属校验（403）；`upload_images` 非 admin 强制 `project_id=user.project_id` 并校验 workpoint 归属 |
| `backend/app/api/daily_logs.py` | 【修改】 | `list_daily_logs` 注入；`GET /{id}`、绑定接口加 project 校验；`create_*` 非 admin 强制 `project_id` |
| `backend/app/api/reports.py` | 【修改】 | `list_*` 注入；`GET /{id}` 加 project 校验 |
| `backend/app/api/dashboard.py` | 【修改】 | 6 个端点将直接透传的 `project_id` 改为经 `effective_project_id` 注入（service 已支持 project_id 参数，无需改 service） |
| `backend/app/api/recognition.py` | 【修改】 | `get_result`/`recognize` 经 `image.project_id` 校验（非 admin 越权 403） |
| `backend/app/services/recognition_service.py` | 【修改】 | `get_result`/`recognize_*` 校验 image 归属 project |
| `backend/app/database.py` | 【修改】 | `init_db()` 改造：先 `alembic upgrade head`（若存在版本表），否则 `create_all` 兜底 |
| `backend/alembic/versions/002_project_isolation.py` | 【新增】 | 迁移：① `users` 加 `project_id`（UUID, FK→projects.id `ON DELETE SET NULL`, 索引）② `projects` 加 `is_active`（BOOLEAN NOT NULL DEFAULT TRUE） |
| `backend/seed.py` | 【修改】 | 先建 4 项目取 id；技术员/工程师 `project_id=IBETO-2024`；admin `project_id=NULL` |

### 前端（React + TypeScript）

| 文件 | 标记 | 说明 |
|------|------|------|
| `frontend/src/types/index.ts` | 【修改】 | `User` 增加 `project_id?: string \| null`；`Project` 增加 `is_active: boolean` |
| `frontend/src/utils/constants.ts` | 【修改】 | `NAV_ITEMS` 增加「项目管理」项，`roles: ['admin']`，路径 `/settings/projects` |
| `frontend/src/api/projects.ts` | 【修改】 | `list` 增加 `include_inactive` 参数；新增 `deactivate(id)` / `reactivate(id)`（复用 `update` 传 `is_active`） |
| `frontend/src/api/users.ts` | 【修改】 | `list` 增加 `project_id` 查询参数；`update` 支持传 `project_id`（成员绑定） |
| `frontend/src/store/ProjectContext.tsx` | 【修改】 | 初始化时消费后端按角色过滤的 `/projects`；非 admin 仅得归属项目 → 锁定 `currentProject` 且禁用切换；依赖 `useAuth` 取 `role`/`project_id` |
| `frontend/src/store/AuthContext.tsx` | 【修改】 | 确认登录/`me` 返回用户含 `project_id` 并存入上下文（UserResponse 已含，透传即可） |
| `frontend/src/components/layout/TopBar.tsx` | 【修改】 | 非 admin 的 `Select` 置 `disabled`（强制不可切换）；下拉内容已由后端过滤 |
| `frontend/src/components/layout/SideNav.tsx` | 【修改】 | 无需改逻辑，仅靠 `constants.ts` 的 `roles:['admin']` 自动对 admin 显示「项目管理」 |
| `frontend/src/pages/SettingsPage.tsx` | 【修改】 | 用户编辑表单增加「归属项目」下拉（调用 `usersApi.update` 传 `project_id`） |
| `frontend/src/pages/ProjectManagePage.tsx` | 【新增】 | 项目管理页：项目表格（admin）、新建/编辑、删除（处理 409→展示计数+force 二次确认）、停用/恢复、成员按钮 |
| `frontend/src/components/project/ProjectFormDialog.tsx` | 【新增】 | 新建/编辑项目表单弹窗（名称/编号/国家/位置/项目经理/开工日期/状态/描述） |
| `frontend/src/components/project/ProjectMembersDialog.tsx` | 【新增】 | 成员分配弹窗：`GET /users?project_id=X` 取已分配；`PATCH /users/{id}` 设/清 `project_id`（加=绑定，移除=置 NULL 并提示） |
| `frontend/src/App.tsx` | 【修改】 | 注册 `/settings/projects` 路由，`ProtectedRoute` 包裹（admin 守卫由 SideNav 菜单可见性 + 后端 403 双重保证） |

---

## 三、数据结构变更

### 3.1 `User.project_id`

```python
# models/user.py
project_id = Column(
    UUID(as_uuid=True),
    ForeignKey("projects.id", ondelete="SET NULL"),
    nullable=True, index=True,
    comment="归属项目（admin 为 NULL=全局可见）"
)
project = relationship("Project", back_populates="members",
                     foreign_keys=[project_id])
```

- **类型**：`UUID(as_uuid=True)`，可空。
- **约束**：`ForeignKey("projects.id", ondelete="SET NULL")`；加 `index=True`（成员查询 `WHERE project_id=X` 频繁）。
- **关系**：`Project.members = relationship("User", back_populates="project", foreign_keys="User.project_id")`。
- **迁移**：Alembic `002` 加列；非空用户 `project_id` 由 seed 填充，无需回填旧数据（旧 demo 用户在迁移后由 seed 重新绑定；见 §3.4）。
- **不唯一**：一个项目可有多名成员。

### 3.2 `Project` 状态扩展（决策：`is_active` 布尔）

```python
# models/project.py
is_active = Column(Boolean, nullable=False, default=True,
                   comment="是否启用（False=停用，对成员不可见、数据保留）")
members = relationship("User", back_populates="project",
                     foreign_keys="User.project_id")
```

- **保留既有 `status` 枚举**（`active/completed/paused`）不动，仅表达业务阶段。
- **新增 `is_active`** 表达生命周期：停用=`False`，恢复=`True`。
- **可见性规则**：
  - `GET /projects` 对**非 admin**：`WHERE is_active=True AND id=user.project_id`（双重保证仅见归属且启用项目）。
  - 对 **admin**：默认 `WHERE is_active=True`，加 `?include_inactive=true` 可含停用项目（UI 标"已停用"Chip）。
- **迁移**：Alembic `002` 加列 `is_active BOOLEAN NOT NULL DEFAULT TRUE`（存量数据全部默认启用）。

> 若主理人更倾向"扩展枚举加 `archived`"方案，可在 `ProjectStatus` 增加 `archived="archived"` 并改用 `ALTER TYPE ... ADD VALUE`；但本设计**推荐 `is_active` 布尔**，理由见 §1.2。

### 3.3 成员关系查询

- **某项目成员**：`SELECT users WHERE project_id = X`（经 `index` 高效）。
- **用户归属项目**：直接读 `user.project_id`；为 NULL 即"未分配/全局（admin）"。
- **项目成员列表接口**：复用 `GET /users?project_id=X`（admin 专用，已在 `users.py` 加 `project_id` 过滤参数），无需新增成员专属 CRUD。

### 3.4 级联删除范围核对（删除安全）

确认 `models/workpoint.py` 中 `Workpoint.project_id` 为 `ForeignKey("projects.id", ondelete="CASCADE")`。因此 `DELETE projects` 在 DB 层级联路径为：

```
projects
  └─ workpoints (CASCADE)
       ├─ construction_parts (CASCADE)
       ├─ site_images (CASCADE) ── recognition_results (ORM cascade="all, delete-orphan")
       ├─ daily_logs (CASCADE) ── daily_log_images (CASCADE)
  ├─ daily_logs (CASCADE)
  ├─ weekly_reports (CASCADE)
  └─ monthly_reports (CASCADE)
```

`force=true` 时仅执行 `db.delete(project)`，上述级联由数据库保证，**无需额外代码**；本期**不清理 `uploads/` 磁盘物理文件**（留 P2，见待明确事项）。

---

## 四、接口变更清单

统一前缀 `/api/v1`，统一响应 `{code, message, data}`，鉴权见共享知识 §七。

### 4.1 项目接口（`/projects`）

| 路径 | 方法 | 权限 | 行为变更 |
|------|------|------|---------|
| `/projects` | GET | 登录即可 | **角色过滤**：非 admin → `WHERE id=user.project_id AND is_active=True`；admin → 全部（默认 `is_active=True`，`?include_inactive=true` 含停用）。返回列表。 |
| `/projects` | POST | **admin**（`require_admin`）否则 403 | 创建；编号唯一校验不变。非 admin 调 → 403。 |
| `/projects/{id}` | GET | 登录 | admin 可取任意；非 admin 仅可取 `id==user.project_id`，否则 **403**。 |
| `/projects/{id}` | PUT | **admin** 否则 403 | 更新字段；新增支持 `is_active`（停用=`false`/恢复=`true`）。 |
| `/projects/{id}` | DELETE | **admin** 否则 403 | **前置校验**：计数 workpoints/images/daily_logs/weekly/monthly，任一>0 且 `?force≠true` → **409**（data 含各表计数）；`?force=true`（二次确认）→ 级联物理删除。 |

> 「停用/恢复」推荐走 `PUT /projects/{id}` 传 `is_active`，复用既有更新逻辑；前端按钮文案"停用/恢复"。

### 4.2 成员分配入口（推荐方案）

- **首选 UI = 项目→成员弹窗**（`ProjectMembersDialog`，匹配 PRD 4.1 成员按钮），底层经既有用户接口实现，单一数据源为 `User.project_id`：
  - 取成员：`GET /users?project_id=X`（admin）。
  - 加入：技术员从「可添加用户」列表选人 → `PATCH /users/{uid}` 传 `project_id=X`。
  - 移除：将该用户 `PATCH /users/{uid}` 传 `project_id=null`（提示"该用户将看不到任何项目"）。
- 备选/互补：用户编辑表单（SettingsPage）也提供「归属项目」下拉，直接 `PATCH /users/{id}` 设 `project_id`。两者写同一字段，不冲突。

### 4.3 各业务列表接口的 project 过滤注入

| 接口 | 方法/路径 | 注入方式 |
|------|-----------|---------|
| 工点 | `GET /workpoints` | `eff = effective_project_id(user, project_id)` → 传 service；`GET /workpoints/{id}/parts` 校验 workpoint 归属 |
| 影像 | `GET /images` | 注入 `eff`；`GET /images/{id}`、`/file`、`/thumbnail`、`/related-logs` 校验 `image.project_id`；`POST /images/upload` 非 admin 强制 `project_id=user.project_id` 并校验 workpoint 归属 |
| 日报 | `GET /daily-logs` | 注入 `eff`；`GET /daily-logs/{id}`、绑定接口校验 `log.project_id`；`POST` 创建强制 `project_id` |
| 周/月报 | `GET /reports/weekly`、`/monthly` | 注入 `eff`；`GET /reports/.../{id}` 校验 project |
| 看板 | `GET /dashboard/*`（6 端点） | 将直接透传的 `project_id` 改为 `eff = effective_project_id(user, project_id)` 后传 service（service 已支持） |
| 识别 | `GET /recognition/results/{image_id}`、`POST /recognize` | 经 `image.project_id` 校验归属（非 admin 越权 → 403） |
| 用户 | `GET /users` | 新增 `project_id` 过滤参数（admin 查某项目成员） |

**创建类统一规则**：非 admin 创建 workpoint/image/daily_log 时，后端强制 `project_id = user.project_id`，忽略前端传入；admin 从所选 workpoint/上下文推导。

---

## 五、程序调用流程（时序图）

### 5.1 管理员创建项目

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant FE as 前端(ProjectManagePage)
    participant API as /projects (POST)
    participant Perm as require_admin
    participant Svc as ProjectService
    participant DB as PostgreSQL
    Admin->>FE: 填写表单（名称/编号/国家/位置/经理/开工日期/状态）
    FE->>API: POST /projects (Bearer JWT)
    API->>Perm: 校验角色=admin
    alt 非 admin
        Perm-->>FE: 403 无权限
    else admin
        Perm->>Svc: create_project(data)
        Svc->>DB: INSERT projects
        DB-->>Svc: 新项目行
        Svc-->>API: Project dict
        API-->>FE: 200 {data: project}
        FE->>FE: 刷新列表 + 成功提示
    end
```

### 5.2 管理员删除（有下挂拦截）

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant FE as 前端(ProjectManagePage)
    participant API as /projects/{id} (DELETE)
    participant Perm as require_admin
    participant Svc as ProjectService
    participant DB as PostgreSQL
    Admin->>FE: 点击删除
    FE->>API: DELETE /projects/{id} (force=false 默认)
    API->>Perm: 校验 admin
    Perm->>Svc: delete_project(id, force=false)
    Svc->>DB: COUNT workpoints/images/daily_logs/weekly/monthly
    DB-->>Svc: counts {workpoints:3, images:27, daily_logs:8, ...}
    alt 任一>0 且 force=false
        Svc-->>API: 抛 ConflictException(409, data=counts)
        API-->>FE: 409 {data: counts}
        FE->>FE: 弹窗"存在3工点/27影像/8日报"<br/>[级联删除(二次确认)] 默认禁用
        Admin->>FE: 确认 force=true
        FE->>API: DELETE /projects/{id}?force=true
        API->>Svc: delete_project(id, force=true)
        Svc->>DB: DELETE projects (FK CASCADE 清下挂)
        DB-->>Svc: 成功
        Svc-->>API: 200 删除成功
        API-->>FE: 200
    else 全部=0
        Svc->>DB: DELETE projects
        DB-->>Svc: 成功
        Svc-->>API: 200
    end
```

### 5.3 技术员登录后数据过滤

```mermaid
sequenceDiagram
    actor Tech as 技术员
    participant FE as 前端(React)
    participant API as 后端 API
    participant Dep as get_current_user
    participant Flt as effective_project_id
    participant Svc as *Service
    participant DB as PostgreSQL
    Tech->>FE: 登录(technician/密码)
    FE->>API: POST /auth/login
    API->>DB: 校验密码
    DB-->>API: user (project_id=IBETO-2024)
    API-->>FE: {token, user(含 project_id)}
    FE->>API: GET /projects (JWT)
    API->>Dep: 解析 user
    Dep->>Flt: 非 admin → 强制 project_id=user.project_id
    Flt->>DB: SELECT projects WHERE id=user.project_id
    DB-->>API: 仅 1 个项目
    API-->>FE: [归属项目]
    FE->>FE: setCurrentProject(唯一) + 锁定下拉(禁用切换)
    Tech->>FE: 进入影像中心
    FE->>API: GET /images?project_id=前端选中
    API->>Flt: 非 admin → 忽略前端值，强制=user.project_id
    Flt->>Svc: list_images(db, project_id=user.project_id)
    Svc->>DB: SELECT site_images WHERE project_id=user.project_id
    DB-->>API: 仅归属项目影像
    API-->>FE: 影像列表
    Tech->>FE: 尝试访问他人项目影像 GET /images/{other_id}
    FE->>API: GET /images/{other_id}
    API->>Svc: get_image(other_id)
    Svc->>DB: 取影像 → project_id=OTHER
    API->>Flt: assert_project_access(user, OTHER)
    Flt-->>API: 抛 ForbiddenException(403)
    API-->>FE: 403 越权
```

---

## 六、任务列表（按实现顺序）

> 遵循主理人指定的 T1→T8 顺序；每个任务 ≥3 文件；含依赖关系。

```json
[
  {
    "id": "T1",
    "name": "数据模型 + 迁移",
    "priority": "P0",
    "dependencies": [],
    "description": "User 增加 project_id（UUID, FK→projects ON DELETE SET NULL, 可空, 索引）+ project 关系；Project 增加 is_active（Boolean 默认 True）+ members 关系；对应 schema（user.py/project.py）增加字段；database.py 的 init_db() 改造为先 alembic upgrade 再 create_all 兜底；新增 Alembic 修订 002_project_isolation（加两列，幂等处理存量库）。",
    "files": [
      "backend/app/models/user.py",
      "backend/app/models/project.py",
      "backend/app/schemas/user.py",
      "backend/app/schemas/project.py",
      "backend/app/database.py",
      "backend/alembic/versions/002_project_isolation.py"
    ]
  },
  {
    "id": "T2",
    "name": "权限依赖与过滤基础设施",
    "priority": "P0",
    "dependencies": ["T1"],
    "description": "permissions.py 新增 require_admin（=require_roles([admin])）、effective_project_id(user, requested)、assert_project_access(user, resource_project_id) 三个 helper；exceptions.py 新增 ConflictException(code=409, 带 data)。全局异常处理器已就绪，无需改 main.py。",
    "files": [
      "backend/app/core/permissions.py",
      "backend/app/core/exceptions.py"
    ]
  },
  {
    "id": "T3",
    "name": "项目 CRUD 接口与权限 + 删除校验 + 停用/恢复",
    "priority": "P0",
    "dependencies": ["T1", "T2"],
    "description": "api/projects.py：写接口（POST/PUT/DELETE）加 require_admin（403）；GET 按角色过滤 + include_inactive 参数；DELETE 加 force 参数 + 前置计数校验（409）；PUT 支持 is_active（停用/恢复）。project_service.py：list 角色过滤、delete 增加 force+count_descendants、update 支持 is_active、project_to_dict 增加 is_active。users.py/users_service.py：GET /users 增加 project_id 过滤、create/update 写入 project_id、_user_to_dict 增加 project_id。",
    "files": [
      "backend/app/api/projects.py",
      "backend/app/services/project_service.py",
      "backend/app/api/users.py",
      "backend/app/services/user_service.py"
    ]
  },
  {
    "id": "T4",
    "name": "各业务 API project 过滤注入",
    "priority": "P0",
    "dependencies": ["T1", "T2"],
    "description": "在 API 层将 list 接口的 project_id 改为经 effective_project_id 注入：workpoints.py、images.py（list + detail/file/thumbnail 加 403 校验 + upload 强制 project_id）、daily_logs.py（list + detail 校验 + 创建强制）、reports.py（list + detail 校验）、dashboard.py（6 端点注入）、recognition.py + recognition_service.py（经 image.project_id 校验）。",
    "files": [
      "backend/app/api/workpoints.py",
      "backend/app/api/images.py",
      "backend/app/api/daily_logs.py",
      "backend/app/api/reports.py",
      "backend/app/api/dashboard.py",
      "backend/app/api/recognition.py",
      "backend/app/services/recognition_service.py"
    ]
  },
  {
    "id": "T5",
    "name": "seed 改造（用户-项目归属）",
    "priority": "P1",
    "dependencies": ["T1"],
    "description": "seed.py：先建 4 个项目并取 id；技术员/工程师 demo 用户 project_id 绑定 IBETO-2024；admin project_id=NULL。保证与既有 4 项目 seed 数据兼容、不破坏。",
    "files": [
      "backend/seed.py"
    ]
  },
  {
    "id": "T6",
    "name": "前端项目管理页 + 用户归属表单",
    "priority": "P0",
    "description": "新增 ProjectManagePage（项目表格/新建/编辑/删除含 409 处理/停用恢复/成员按钮）+ ProjectFormDialog + ProjectMembersDialog（经 GET/PUT /users 设 project_id）；SettingsPage 用户表单加「归属项目」下拉；api/projects.ts（include_inactive + deactivate/reactivate）、api/users.ts（project_id 参数）、types/index.ts（User.project_id / Project.is_active）、constants.ts（NAV_ITEMS 加 admin 专属「项目管理」）、App.tsx（注册 /settings/projects 路由）。",
    "files": [
      "frontend/src/pages/ProjectManagePage.tsx",
      "frontend/src/components/project/ProjectFormDialog.tsx",
      "frontend/src/components/project/ProjectMembersDialog.tsx",
      "frontend/src/pages/SettingsPage.tsx",
      "frontend/src/api/projects.ts",
      "frontend/src/api/users.ts",
      "frontend/src/types/index.ts",
      "frontend/src/utils/constants.ts",
      "frontend/src/App.tsx"
    ]
  },
  {
    "id": "T7",
    "name": "TopBar / ProjectContext 收敛",
    "priority": "P0",
    "dependencies": ["T1", "T4"],
    "description": "ProjectContext 消费后端按角色过滤的 /projects；非 admin 仅得归属项目 → 锁定 currentProject 并禁用切换；依赖 useAuth 取 role/project_id。TopBar 非 admin Select 置 disabled。AuthContext 确认透传 user.project_id。",
    "files": [
      "frontend/src/store/ProjectContext.tsx",
      "frontend/src/components/layout/TopBar.tsx",
      "frontend/src/store/AuthContext.tsx"
    ]
  },
  {
    "id": "T8",
    "name": "联调与验收",
    "priority": "P0",
    "dependencies": ["T3", "T4", "T5", "T6", "T7"],
    "description": "前后端集成 + 验收走查：① 非 admin 无法越权获取非归属数据；② 项目写接口仅 admin（403）；③ 删除有下挂数据被 409 拦截不误 cascade；④ 与现有 project_id 贯通兼容、不破坏 4 项目 seed；⑤ 停用/恢复与成员绑定生效。可选新增 backend/tests/test_project_isolation.py 作自动化验收。",
    "files": [
      "backend/tests/test_project_isolation.py"
    ]
  }
]
```

### 任务依赖图

```mermaid
graph LR
    T1["T1 数据模型+迁移"]
    T2["T2 权限依赖/过滤基础设施"]
    T3["T3 项目CRUD+权限+删除校验"]
    T4["T4 各业务API过滤注入"]
    T5["T5 seed改造"]
    T6["T6 前端管理页+归属表单"]
    T7["T7 TopBar/ProjectContext收敛"]
    T8["T8 联调与验收"]

    T1 --> T2
    T2 --> T3
    T2 --> T4
    T1 --> T5
    T3 --> T6
    T4 --> T6
    T4 --> T7
    T1 --> T7
    T3 --> T8
    T4 --> T8
    T5 --> T8
    T6 --> T8
    T7 --> T8

    style T1 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T2 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T3 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T4 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T5 fill:#00C853,stroke:#00C853,color:#fff
    style T6 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T7 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T8 fill:#00C853,stroke:#00C853,color:#fff
```

**建议执行顺序**：`T1 → T2 → (T3 ‖ T4) → T5 → (T6 ‖ T7) → T8`。T3/T4 可部分并行（共用 T2 基础设施）。

---

## 七、依赖包列表

**本次不引入任何新依赖**。后端沿用 FastAPI/SQLAlchemy/Alembic/Pydantic 等既有栈；前端沿用 React/MUI/Tailwind/Axios 等。迁移使用既有的 Alembic（`requirements.txt` 已含 `alembic==1.13.1`）。

---

## 八、共享知识（跨文件约定）

1. **统一 project 过滤写法**：所有 list 接口在 API 层先调用
   `eff = effective_project_id(user, requested_project_id)`：
   - admin → 返回 `requested`（可为 `None` = 全部）；
   - 非 admin → 返回 `user.project_id`（忽略前端传入，强制隔离）。
   然后将 `eff` 传入既有 service（service 已支持 `project_id` 参数，**不要在 service 内读取 user**）。
2. **越权校验**：detail/文件/绑定类接口取资源后调用
   `assert_project_access(user, resource.project_id)`：非 admin 且 `resource.project_id != user.project_id` → 抛 `ForbiddenException`（**403**）。
3. **创建类强制归属**：非 admin 创建 workpoint/image/daily_log 时，后端强制 `project_id = user.project_id` 并校验所选 workpoint 归属该项目（防越权写入）。
4. **权限装饰器**：项目写接口与项目管理页用 `require_roles([UserRole.admin])`；既有业务权限维持 `require_permission(...)`。SideNav 菜单靠 `NAV_ITEMS` 的 `roles:['admin']` 自动隐藏（双重保证：前端不可见 + 后端 403）。
5. **错误码约定**（全局异常处理器已就绪）：
   - `401` 未认证（`UnauthorizedException`）；
   - `403` 无权限 / 越权（`ForbiddenException`）；
   - `404` 不存在（`NotFoundException`）；
   - `409` 删除有下挂数据冲突（**新增 `ConflictException`**，code=409，`data` 含各表计数 `{workpoints, images, daily_logs, weekly_reports, monthly_reports}`）；
   - `422` 校验失败（`ValidationException`）。
   响应统一 `{code, message, data}`。
6. **成员关系查询**：`SELECT users WHERE project_id = X`；项目成员列表 = `GET /users?project_id=X`（admin）。
7. **`is_active` 语义**：停用项目 `is_active=False`，对**非 admin 不可见**（列表/下拉仅返回 `is_active=True`），admin 始终可见（含停用，UI 标"已停用"）；既有 `status`（在建/完工/暂停）业务语义保留不动。
8. **JWT 不变**：token 仍含 `sub/role/exp`，`project_id` 从 DB 的 `user` 对象取，不写入 token；`get_current_user` 已加载完整 User 对象，直接读 `user.project_id`。
9. **迁移与 seed 顺序**：启动先 `alembic upgrade head`（加列/建表），空库再 `create_all` 兜底；seed 仅在用户表为空时执行（main.py 既有逻辑）。迁移 `002` 须幂等（存量库已存在列时不报错）。

---

## 九、待明确事项（技术层面仍需确认，不含 Q1–Q5）

1. **非 admin 且 `project_id` 为 NULL（未分配）时的行为**：本期 seed 会绑定，但防御性考虑——建议返回空列表/空看板，并在前端提示"未分配项目，请联系管理员"，而非 403。需确认。
2. **「停用」UI 文案与 `status` 共存**：采用 `is_active` 布尔后，列表"状态"列建议仍显示业务 `status`（在建/完工/暂停），另加"启用/停用"标记（Chip）。需 UI 确认展示方案。
3. **删除级联（force=true）是否清理 `uploads/` 物理文件**：本期仅 DB 级联（FK CASCADE 已覆盖全链路），不删磁盘文件；文件清理留 P2。需确认是否可接受（竞赛演示环境通常可接受）。
4. **Alembic 与现有 `create_all` 双轨冲突**：确认 `init_db()` 改造后不会与 `001_initial` 冲突（`002` 在 `001` 之后）；若目标环境已跑过 `001`，需保证 alembic 版本表存在，建议在 T1 一并验证迁移幂等性。
5. **目标环境数据状态**：若既存库在跑本增量前已写入 4 项目 + demo 用户，`002` 迁移必须幂等（Alembic 默认不幂等，需用 `if not exists` 或先检查列是否存在）；若是全新库，`create_all` 直接建好带新列的表。需工程师实现时确认环境状态并据此验证。
6. **`GET /users` 的 `project_id` 过滤是否对 admin 开放即可**：成员弹窗依赖此参数；非 admin 调 `/users` 本就需权限（现有 `users:view`），确认成员管理仅 admin 可用（与 Q3 一致）。

---

## 附录：增量类图（数据模型变更）

```mermaid
classDiagram
    class User {
        +UUID id
        +string username
        +UserRole role
        +bool is_active
        +UUID project_id
    }
    class Project {
        +UUID id
        +string code
        +ProjectStatus status
        +bool is_active
    }
    class ProjectService {
        +list_projects(db, status, include_inactive, viewer) List
        +create_project(data, db) dict
        +update_project(id, data, db) dict
        +delete_project(id, db, force) void
        +count_descendants(id, db) dict
    }
    class PermissionHelpers {
        +require_admin() Dependency
        +effective_project_id(user, requested) UUID|None
        +assert_project_access(user, resource_pid) void
    }
    class ConflictException {
        +int code = 409
        +data counts
    }
    User "0..1" --> "0..1" Project : project_id(FK, SET NULL)
    Project "1" --> "*" User : members(project_id)
    ProjectService ..> PermissionHelpers : uses
    PermissionHelpers ..> ConflictException : raises(409)
```

*— 增量架构设计结束 —*
