# 增量架构设计：工点管理重做（分部分项工程树 + 进度产值 + 日报影像联动）

| 项目信息 | 内容 |
|---------|------|
| 文档版本 | v1.0（增量 / 仅描述本次变更） |
| 编制人 | 高见远（架构师） |
| 关联 PRD | `docs/PRD_workpoint_rebuild_incremental.md`（已确认，含主理人拍板的 4 个待确认问题） |
| 关联全量架构 | `ARCHITECTURE.md` v2.0（本增量在其之上做局部改造） |
| 语言 | 中文 |
| 本期范围 | P0 全部（WP0-01 ~ WP0-06）；P1/P2 仅预留，本期不实现 |

> **增量说明**：本文件不重写全量架构，仅描述「把现有半成品工点管理（Workpoint + 独立 ConstructionPart 两级部位树）重做成单一多级分部分项工程树 + 进度产值 + 日报影像联动」这一增量范围内的架构决策、接口设计、文件清单与有序任务分解。

---

## 一、核心决策：数据模型统一方案（必选）

**采用方案 A（最小变更、推荐）**：保留 `Workpoint` 表并改造为单一多级自引用树（节点即工点），废弃 `ConstructionPart` 表（保留空表以保证外键完整、停止一切写入，存量数据并入 `Workpoint` 树）。

### 1.1 Workpoint 表增强（新增 4 个结构字段 + 6 个业务字段）

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `parent_id` | UUID（自引用 FK → workpoints.id，`ondelete=CASCADE`） | 可空 | 空 = 根节点（单位工程）；非空 = 父节点 id |
| `hierarchy_level` | Integer | 否，默认 0 | 深度序号：根=0，子=父+1（Q2 层级不限，后端只存序号） |
| `node_type` | 枚举字符串 `NodeType` | 否，默认 `unit` | `unit`单位工程 / `division`分部工程 / `subdivision`分项工程 / `inspection_batch`检验批（Q3 按节点类型预设单位） |
| `code` | String(50) | 可空 | 分部分项编码（如分部/分项规范编号），可选 |
| `start_date` | Date | 可空 | 开工日期（WP0-05） |
| `planned_end_date` | Date | 可空 | 计划完工日期（WP0-05） |
| `progress_percent` | Integer | 可空，0–100 | 形象进度%（WP0-05，Q4 手填为主） |
| `quantity_value` | Numeric(18,3) | 可空 | 工程量数值（WP0-05） |
| `quantity_unit` | String(20) | 可空 | 工程量单位（WP0-05，Q3 预设下拉+自定义） |
| `output_value` | Numeric(18,2) | 可空 | 产值（元，WP0-05） |

> 原 `Workpoint` 字段（`project_id`/`name`/`location`/`manager`/`status`/`description`/`created_at`/`updated_at`）全部保留，`project_id` 归属底座不动。

### 1.2 ConstructionPart 表处置（明确）

- **保留表结构，不 DROP**：因为 `site_images.part_id` 仍外键引用它（`ondelete=SET NULL`）。保留表 = 保留外键完整性，存量影像的 `part_id` 关联继续有效。
- **停止一切写入路径**：移除 `Workpoint.parts` 关系、`WorkpointService` 的 `get_parts`/`get_part_tree`/`create_part` 方法、`/workpoints/{id}/parts` 两个路由。
- **存量数据并入（幂等迁移）**：提供一次性迁移脚本，把每个 `construction_parts` 行转写为一条 `workpoints` 节点——**复用同一 UUID 作为 workpoint.id**，`parent_id` 转写（指向同为 construction_part 迁移来的父 workpoint）、`hierarchy_level = 原 level`、`node_type` 按 `level` 映射（0→`division`，1→`subdivision`）、`name`/`project_id` 取自原所属工点；按 `level` 升序迁移以保证自引用父先于子存在。迁移后 `construction_parts` 表清空；存量影像因 `SET NULL` 自动失联 `part_id`，但 `workpoint_id` 主关联保留 → 影像不丢失。
- **幂等守卫**：以「目标 workpoint.id 是否已存在」判定是否跳过，重复执行安全（详见第八节迁移脚本）。

### 1.3 既有关联实体（字段不变，无需改表）

- `DailyLog.workpoint_id` → `workpoints.id`：日报继续经 `workpoint_id` 挂在某个树节点（即工点）上。✅
- `SiteImage.workpoint_id` → `workpoints.id`：`part_id` 遗留可空，主关联仍是 `workpoint_id`。✅

> **结论**：日报/影像的两张表与 `workpoint_id` 外键完全不动，WP0-06 联动仅前端打通，无需改这两张表或其后端接口。

### 1.4 树形查询方案

沿用现有 `WorkpointService._build_tree` 的**应用层组装**方式（取某项目全部节点 → 内存 build_tree），而非递归 CTE——与现有代码风格一致、跨库（SQLite/PG）零方言差异、数据量（单项目工点数百级）完全够用。递归 CTE 作为未来超大规模的可选升级，本期不引入。

- 根节点：`parent_id IS NULL`。
- 树接口：`GET /workpoints/tree` 返回 `WorkpointTreeNode[]`（服务端已组装好 `children`）。
- 平列表接口：`GET /workpoints`（保留）用于弹窗「父节点选择」下拉。

---

## 二、实施方法（Implementation Approach）

| 技术难点 | 选型 / 处理 |
|---------|------------|
| 两级部位树 → 多级自引用树 | 方案 A：`Workpoint` 加 `parent_id`+`hierarchy_level`+`node_type`+`code`，废弃 `ConstructionPart` 写入 |
| 进度产值字段补齐 | `Workpoint` 直接加 `start_date`/`planned_end_date`/`progress_percent`/`quantity_value`/`quantity_unit`/`output_value` |
| 日报/影像联动 | **复用现有** `GET /daily-logs?workpoint_id=` 与 `GET /images?workpoint_id=`（后端已支持过滤，前端已封装 `workpoint_id` 参数），零新增接口 |
| 权限底座 | 全部写接口 + 树读取沿用 `effective_project_id` / `assert_project_access`（`app/core/permissions.py`） |
| 删除级联 | `workpoints.parent_id` 自引用 `ondelete=CASCADE` → 删节点自动删整棵子树（SQLite 已 `PRAGMA foreign_keys=ON`） |
| 防环（改父） | `update_node` 中校验新父不是自身或后代 |
| 框架/库 | **零新增**。后端沿用 FastAPI + SQLAlchemy 2.0 async；前端沿用 React + MUI + 现有 axios client；无新 npm 依赖 |

架构模式：后端保持「Router → Service → ORM」分层；前端保持「Page → 组件 + api 层 + ProjectContext」分层，沿用现有明亮工程台账视觉（色板 `#1F2933`/`#5A6675`/`#2E7D5B`/`#1565A0`，无 AI 感元素）。

---

## 三、文件清单（变更文件表）

### 后端

| 文件 | 操作 | 说明 |
|------|------|------|
| `backend/app/models/workpoint.py` | 改 | `Workpoint` 增 10 字段 + 自引用 `parent`/`children` 关系；移除 `parts` 关系；`ConstructionPart` 类保留（标记 deprecated，停止写入） |
| `backend/app/schemas/workpoint.py` | 改 | `WorkpointCreate`/`WorkpointUpdate` 增字段；新增 `WorkpointTreeNode`；移除 `ConstructionPart*` schema（或保留兼容但前端不再用） |
| `backend/app/services/workpoint_service.py` | 改 | 新增 `list_nodes`（项目全量）、`get_tree`（_build_tree 组装）、`create_node`（算 hierarchy_level/校验父同项目）、`update_node`（防环）、`delete_node`（级联）；移除 `get_parts`/`get_part_tree`/`create_part`；可选 `rollup_progress` |
| `backend/app/api/workpoints.py` | 改 | 新增 `GET /workpoints/tree`；`POST/PATCH/DELETE /workpoints` 适配新字段与权限；**移除** `GET/POST /workpoints/{id}/parts` |
| `backend/app/database.py` | 改 | `_migrate_sqlite_incremental_columns` 增 workpoints 4 结构列 + 幂等「并入 construction_parts」数据迁移 |
| `backend/alembic/versions/003_workpoint_tree.py` | **新增** | PG 迁移：workpoints 加列 + 数据并入（复用 id）+ 保留 construction_parts 空表 |

### 前端

| 文件 | 操作 | 说明 |
|------|------|------|
| `frontend/src/types/index.ts` | 改 | `Workpoint` 增 10 字段；新增 `WorkpointNode`（含 `children`）；`ConstructionPart` 标记废弃 |
| `frontend/src/api/workpoints.ts` | 改 | 新增 `getTree(projectId)`；`create`/`update` 类型对齐；移除 `getParts`/`createPart` |
| `frontend/src/pages/WorkpointPage.tsx` | 改（重写） | 左树 + 右详情四分区布局；顶部「新建工点」绑事件；选中加载详情与下挂日报/影像 |
| `frontend/src/components/workpoint/WorkpointTree.tsx` | **新增** | 多级树：展开/选中、行内/右键增删改、父节点选择 |
| `frontend/src/components/workpoint/WorkpointDetail.tsx` | **新增** | 右详情四分区：基本信息 / 进度产值 / 下挂日报 / 下挂影像 |
| `frontend/src/components/workpoint/WorkpointFormDialog.tsx` | **新增** | 新建/编辑弹窗，字段对齐 P0-05 |
| `frontend/src/components/workpoint/PartTree.tsx` | 废弃 | 被 `WorkpointTree` 替代（保留文件标记删除，不再引用） |
| `frontend/src/components/workpoint/WorkpointCard.tsx` | 废弃 | 被树+详情替代（保留文件标记删除，不再引用） |

### 复用（不改）

- `frontend/src/components/common/PageHeader.tsx`（页头）
- `frontend/src/api/dailyLogs.ts`（`list({workpoint_id})` 已支持）
- `frontend/src/api/images.ts`（`list({workpoint_id})` 已支持）
- `frontend/src/store/ProjectContext.tsx`（当前项目上下文）
- 后端 `app/core/permissions.py`、`app/core/exceptions.py`、`app/schemas/common.py`

---

## 四、数据模型与接口设计

### 4.1 类图（mermaid，详见 `docs/workpoint_incremental_class.mermaid`）

```mermaid
classDiagram
    class Workpoint {
        +UUID id
        +UUID project_id
        +String name
        +UUID parent_id  自引用,可空=根
        +Integer hierarchy_level  0=根
        +NodeType node_type
        +String code
        +Date start_date
        +Date planned_end_date
        +Integer progress_percent
        +Numeric quantity_value
        +String quantity_unit
        +Numeric output_value
    }
    class NodeType {
        <<enum>>
        unit 单位工程
        division 分部工程
        subdivision 分项工程
        inspection_batch 检验批
    }
    class DailyLog { +UUID workpoint_id }
    class SiteImage { +UUID workpoint_id +UUID part_id }
    Workpoint "1" *--o "0..n" Workpoint : parent/children
    Workpoint "1" --> "0..n" DailyLog
    Workpoint "1" --> "0..n" SiteImage
```

### 4.2 REST 接口（本次新增 / 变更）

| 方法 & 路径 | 入参 | 出参 | 变更 | 权限 |
|------------|------|------|------|------|
| `GET /workpoints/tree` | `project_id`（由 `effective_project_id` 注入，前端可不传） | `WorkpointTreeNode[]` | **新增**（替代旧 `/parts` 树） | `effective_project_id` 注入 |
| `GET /workpoints` | 同前（status/project_id） | `Workpoint[]` 平列表 | 保留（父节点下拉用） | `effective_project_id` 注入 |
| `POST /workpoints` | `WorkpointCreate`（含 `parent_id`/`node_type`/`code`/进度产值字段） | 新节点 dict | 改：支持建子节点、写进度产值；非 admin 强制归属 | `effective_project_id`；校验 `parent_id` 同项目 |
| `PATCH /workpoints/{id}` | `WorkpointUpdate` | 更新后节点 | 改：支持改父（防环）、改状态/进度产值 | `assert_project_access` |
| `DELETE /workpoints/{id}` | — | 200 | 改：自引用 CASCADE 删子树 | `assert_project_access` |
| `GET /workpoints/{id}/parts` | — | — | **移除**（废弃） | — |
| `POST /workpoints/{id}/parts` | — | — | **移除**（废弃） | — |
| `GET /daily-logs?workpoint_id=` | `workpoint_id` | `PaginatedResponse<DailyLog>` | **复用，无改动** | 后端已支持过滤 |
| `GET /images?workpoint_id=` | `workpoint_id` | `PaginatedResponse<SiteImage>` | **复用，无改动** | 后端已支持过滤 |

> WP0-06 联动：前端 `WorkpointDetail` 选中节点后并行调用 `dailyLogsApi.list({workpoint_id})` 与 `imagesApi.list({workpoint_id})`，渲染日报列表与影像缩略图（`getThumbnailUrl(id)`）。**后端零改动**。

### 4.3 可选（非阻断，Q4 自动折算辅助）

`POST /workpoints/{id}/rollup-progress`：按子节点 `progress_percent` 以 `quantity_value` 为权重聚合，回写父节点 `progress_percent`。前端「自动折算」按钮触发，不阻断手填。标记为 P0 可选增强，可放入 T4/T7 顺带实现。

---

## 五、程序调用流（mermaid，详见 `docs/workpoint_incremental_sequence.mermaid`）

```mermaid
sequenceDiagram
    autonumber
    actor U as 技术员
    participant FE as WorkpointPage
    participant Tree as WorkpointTree
    participant Detail as WorkpointDetail
    participant API as /workpoints
    participant SVC as WorkpointService
    participant DL as /daily-logs
    participant IMG as /images
    FE->>API: GET /workpoints/tree
    API->>SVC: list_nodes + _build_tree
    API-->>FE: WorkpointTreeNode[]
    U->>Tree: 选中节点 N
    par 日报
        FE->>DL: GET /daily-logs?workpoint_id=N.id
    and 影像
        FE->>IMG: GET /images?workpoint_id=N.id
    end
    U->>Tree: 右键加子节点
    FE->>API: POST /workpoints {parent_id:N.id,...}
    API->>SVC: create_node(算 hierarchy_level)
    U->>Detail: 改状态/字段
    FE->>API: PATCH /workpoints/{id}
    U->>Tree: 删除节点 M
    FE->>API: DELETE /workpoints/{M.id}(级联)
```

---

## 六、前端架构（组件拆分）

```
WorkpointPage (重写)
├── PageHeader (复用)            [+ 新建工点 按钮 → 打开 WorkpointFormDialog]
├── WorkpointTree (新增)        左：多级树
│    ├─ 展开/收起、选中高亮
│    ├─ 行内 [+加子节点][编辑][删除] + 右键菜单
│    └─ props: nodes, selectedId, onSelect, onAddChild, onEdit, onDelete
└── WorkpointDetail (新增)      右：四分区
     ├─ 基本信息 (名称/层级/状态/归属项目/开工/计划完工/描述)
     ├─ 进度产值 (形象进度%进度条/工程量+单位/产值)
     ├─ 下挂日报 (dailyLogsApi.list({workpoint_id}) → 列表 + [打开])
     └─ 下挂影像 (imagesApi.list({workpoint_id}) → 缩略图网格 + 空态)

WorkpointFormDialog (新增)      新建/编辑弹窗
├─ name*  node_type*(单位/分部/分项/检验批下拉)
├─ parent_id*(树选择，根=单位工程)  status*(在建/完工/暂停)
├─ start_date  planned_end_date
├─ progress_percent(%)  quantity_value(+ quantity_unit 预设下拉+自定义)  output_value(元)
└─ description
```

- 视觉：沿用现有色板与 MUI 组件（Card/Dialog/List/Grid/Chip/LinearProgress），明亮工程台账风，**不引入 AI 感元素**。
- 状态管理：页面级 `useState`（tree、selectedId、dialog 开关/编辑对象），沿用 `useProject()` 取当前项目；不新增全局 store。
- 死链修复对照：
  - WP0-02 新建/编辑/删除 → `WorkpointFormDialog` + `POST/PATCH/DELETE` 真实落库 + 删除二次确认。
  - WP0-03 树增删改多级 → `WorkpointTree` 行内/右键接真实 `onAddChild/onEdit/onDelete`。
  - WP0-04 状态切换 → `WorkpointDetail` 状态 Chip/Select → `PATCH`。

---

## 七、权限校验（沿用底座）

- 所有写接口（`POST/PATCH/DELETE /workpoints`）与树读取（`GET /workpoints/tree`）沿用 `effective_project_id`（非 admin 强制自身项目）+ `assert_project_access`（越权 403）。
- `create_node` 额外校验 `parent_id` 所指向节点同属当前项目，防止跨项目挂接。
- 路由依赖 `get_current_user`，与现有 `daily_logs`/`images` 路由一致。

---

## 八、迁移脚本（SQLite 幂等 + PG Alembic）

### 8.1 SQLite 开发库（`backend/app/database.py` → `_migrate_sqlite_incremental_columns` 追加）

```python
# ---- 4. workpoints 树结构列（幂等）----
wp_existing = {row[1] for row in conn.execute(text("PRAGMA table_info(workpoints)")).fetchall()}
if "parent_id" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN parent_id VARCHAR"))
    try: conn.execute(text("CREATE INDEX ix_workpoints_parent_id ON workpoints (parent_id)"))
    except Exception: pass
if "hierarchy_level" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN hierarchy_level INTEGER NOT NULL DEFAULT 0"))
if "node_type" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN node_type VARCHAR NOT NULL DEFAULT 'unit'"))
if "code" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN code VARCHAR"))
if "start_date" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN start_date DATE"))
if "planned_end_date" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN planned_end_date DATE"))
if "progress_percent" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN progress_percent INTEGER"))
if "quantity_value" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN quantity_value NUMERIC(18,3)"))
if "quantity_unit" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN quantity_unit VARCHAR(20)"))
if "output_value" not in wp_existing:
    conn.execute(text("ALTER TABLE workpoints ADD COLUMN output_value NUMERIC(18,2)"))

# ---- 5. 幂等并入 construction_parts → workpoints（复用 id）----
# 守卫：目标 workpoint.id 已存在则跳过；construction_parts 无行则跳过
part_rows = conn.execute(text(
    "SELECT id, workpoint_id, name, parent_id, level FROM construction_parts ORDER BY level ASC"
)).fetchall()
for pid, wp_id, name, parent_id, level in part_rows:
    already = conn.execute(text("SELECT 1 FROM workpoints WHERE id = :id"), {"id": pid}).fetchone()
    if already:
        continue
    proj = conn.execute(text("SELECT project_id FROM workpoints WHERE id = :id"), {"id": wp_id}).fetchone()
    proj_id = proj[0] if proj else None
    node_type = "division" if level == 0 else "subdivision"
    conn.execute(
        text(
            "INSERT INTO workpoints (id, project_id, name, parent_id, hierarchy_level, node_type, status, description, created_at, updated_at) "
            "VALUES (:id, :pid, :name, :parent_id, :lvl, :nt, 'active', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"id": pid, "pid": proj_id, "name": name, "parent_id": parent_id, "lvl": level, "nt": node_type},
    )
# 并入后清空 construction_parts（保留空表以保全 site_images.part_id 外键）
conn.execute(text("DELETE FROM construction_parts"))
logger.info("✅ SQLite workpoints 树列 + construction_parts 并入完成")
```

### 8.2 PostgreSQL 生产库（`backend/alembic/versions/003_workpoint_tree.py` 新增）

```python
"""工点树迁移 — workpoints 加列 + construction_parts 并入（保留空表）
Revision ID: 003
Revises: 002
Create Date: 2026-01-03
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"

def _uuid():
    bind = op.get_bind()
    d = getattr(getattr(bind, "dialect", None), "name", "postgresql")
    if d == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)

def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("workpoints")}
    if "parent_id" not in cols:
        op.add_column("workpoints", sa.Column("parent_id", _uuid(),
                     sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=True))
        op.create_index("ix_workpoints_parent_id", "workpoints", ["parent_id"])
    for c, t in [("hierarchy_level", sa.Integer()), ("progress_percent", sa.Integer()),
                 ("quantity_value", sa.Numeric(18, 3)), ("output_value", sa.Numeric(18, 2)),
                 ("quantity_unit", sa.String(20)), ("code", sa.String(50)),
                 ("start_date", sa.Date()), ("planned_end_date", sa.Date())]:
        if c not in cols:
            op.add_column("workpoints", sa.Column(c, t, nullable=True))
    if "node_type" not in cols:
        op.add_column("workpoints", sa.Column("node_type",
                     sa.Enum("unit","division","subdivision","inspection_batch", name="nodetype"),
                     nullable=False, server_default="unit"))

    # 数据并入（与 SQLite 同逻辑，按 level 升序，目标 id 守卫）
    parts = bind.execute(sa.text(
        "SELECT id, workpoint_id, name, parent_id, level FROM construction_parts ORDER BY level ASC")).fetchall()
    for pid, wp_id, name, parent_id, level in parts:
        if bind.execute(sa.text("SELECT 1 FROM workpoints WHERE id=:id"), {"id": pid}).first():
            continue
        proj = bind.execute(sa.text("SELECT project_id FROM workpoints WHERE id=:id"), {"id": wp_id}).first()
        bind.execute(sa.text(
            "INSERT INTO workpoints (id, project_id, name, parent_id, hierarchy_level, node_type, status, created_at, updated_at) "
            "VALUES (:id,:pid,:name,:parent_id,:lvl,:nt,'active',now(),now())"),
            {"id": pid, "pid": proj[0] if proj else None, "name": name,
             "parent_id": parent_id, "lvl": level, "nt": "division" if level == 0 else "subdivision"})
    bind.execute(sa.text("DELETE FROM construction_parts"))

def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("workpoints")}
    for c in ["parent_id","hierarchy_level","node_type","code","start_date",
              "planned_end_date","progress_percent","quantity_value","quantity_unit","output_value"]:
        if c in cols:
            if c == "parent_id":
                try: op.drop_index("ix_workpoints_parent_id", table_name="workpoints")
                except Exception: pass
            op.drop_column("workpoints", c)
```

---

## 九、任务分解（有序，T1–T9）

| 任务 | 名称 | 源文件（本节三） | 依赖 | 优先级 |
|------|------|----------------|------|--------|
| **T1** | 后端模型改造 + 迁移 | `models/workpoint.py`、`database.py`、`alembic/versions/003_workpoint_tree.py` | — | P0 |
| **T2** | Schema 改造 | `schemas/workpoint.py` | T1 | P0 |
| **T3** | Service 改造（树/CRUD/防环/级联/可选 rollup） | `services/workpoint_service.py` | T2 | P0 |
| **T4** | API 改造（tree 端点 + CRUD + 移除 parts 端点 + 权限） | `api/workpoints.py` | T3 | P0 |
| **T5** | 前端类型 / API 层 | `types/index.ts`、`api/workpoints.ts` | T1 | P0 |
| **T6** | 树组件 | `components/workpoint/WorkpointTree.tsx`（新增）、`PartTree.tsx`（废弃） | T5 | P0 |
| **T7** | 详情 / 弹窗 | `WorkpointDetail.tsx`、`WorkpointFormDialog.tsx`（新增）、`WorkpointCard.tsx`（废弃） | T5, T6 | P0 |
| **T8** | 页面联动（WorkpointPage 重写 + 日报/影像打通） | `pages/WorkpointPage.tsx` | T6, T7 | P0 |
| **T9** | 联调与验收（启动后端+前端，逐条核对 WP0-01~06） | 无新增（验证性） | T4, T8 | P0 |

### 任务依赖图（mermaid）

```mermaid
graph TD
    T1[T1 模型+迁移] --> T2[T2 Schema]
    T2 --> T3[T3 Service]
    T3 --> T4[T4 API]
    T1 --> T5[T5 类型/API层]
    T5 --> T6[T6 树组件]
    T5 --> T7[T7 详情/弹窗]
    T6 --> T7
    T6 --> T8[T8 页面联动]
    T7 --> T8
    T4 --> T9[T9 联调验收]
    T8 --> T9
```

---

## 十、依赖包列表

- **后端**：无新增 PyPI 依赖（沿用 FastAPI / SQLAlchemy 2.0 / Alembic / Pydantic）。
- **前端**：无新增 npm 依赖（沿用 React / MUI / axios / 现有 axios client）。
- 结论：**本期依赖包增量为 0**。

---

## 十一、共享知识 / 跨文件约定

- **响应格式**：统一 `{code, message, data}`（`ApiResponse`）；列表接口用 `PaginatedResponse`。
- **日期**：新 `Date` 字段后端存 Python `date`，前端以 `YYYY-MM-DD` 字符串传递；展示层本地化。
- **枚举中文映射（前端常量，集中维护）**：
  - `node_type`：`unit`=单位工程，`division`=分部工程，`subdivision`=分项工程，`inspection_batch`=检验批。
  - `status`：`active`=在建，`completed`=完工，`suspended`=暂停（沿用既有 `STATUS_LABELS`）。
- **工程量单位预设（Q3）**：`['m³','t','㎡','个','m','kg','延米']` + 允许自定义（弹窗提供「自定义」选项输入自由文本）。
- **层级不限（Q2）**：后端只存 `hierarchy_level` 序号；前端父节点选择器控制可建深度（默认不限制，可配置上限）。
- **形象进度（Q4）**：`progress_percent` 以技术员手填为主；`rollup_progress` 仅作「自动折算」辅助按钮（按子节点工程量加权），非阻断。
- **删除语义**：`DELETE /workpoints/{id}` 经自引用 `CASCADE` 删除整棵子树；前端必须二次确认。
- **权限**：所有写接口与 `GET /workpoints/tree` 走 `effective_project_id` + `assert_project_access`；`create_node` 校验 `parent_id` 同项目。
- **树构建**：服务端 `WorkpointService._build_tree`（应用层组装），前后端均以 `children[]` 嵌套结构传递。
- **废弃标记**：`ConstructionPart` 类与 `PartTree.tsx`/`WorkpointCard.tsx` 保留文件但标记 `@deprecated`，不再有写入/引用路径。

---

## 十二、待明确事项

**无。** 四个待确认问题（Q1 派工本期不做 / Q2 层级不限 / Q3 单位预设+自定义 / Q4 手填为主+可选折算）主理人已拍板采纳，本设计已逐条落实；P1（派工/考勤）仅预留数据结构不实现，P2（看板/报表/影像筛选）列入后续。

---

*— 增量架构设计结束 —*
