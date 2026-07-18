# 架构设计：产值统计模块（基于 BOQ）— 智眸·工笔

> 编制：高见远（架构师）｜输入：PRD_boq_output_incremental.md、boq_sample_lot2_analysis.md、现有 ARCHITECTURE/代码约定
> 适用范围：在现有多项目 + 工点多级树 + RBAC 平台上新增「产值统计」独立模块
> 技术栈（已定，严格遵守）：FastAPI + SQLAlchemy(async) + SQLite/PostgreSQL · JWT · React18 + TS + MUI5 + Tailwind + Vite · 响应包裹 `{code,message,data}`

---

## 1. 实现方案 + 框架选型

### 1.1 核心难点与对策

| 难点 | 对策（落实到本设计） |
|------|----------------------|
| BOQ 解析容错（合并单元格/表头漂移/TOTAL 行/缺列） | 选 **openpyxl(.xlsx) + xlrd(.xls)** 做「原始矩阵读取」，先展开合并单元格，再按关键词**动态定位表头列索引**，按「ITEM 编码为可解析标识 + 非 TOTAL/SUB-TOTAL 行」识别子目；量/单价/合价三者**互相推导补全**，缺关键列进 `errors` 列表而非崩溃 |
| 与既有 `Workpoint.output_value`（WP0-05）语义冲突 | **解耦**：BOQ 聚合产值为权威来源；`workpoints.output_value` 不动、不反向写；P1 才把项目总产值同步到看板 KPI。本模块完全独立建表，零改动 workpoint 表 |
| 聚合性能与一致性 | **读取时聚合**：累计量/产值/比例全部由 `quantity_entries` 实时 `SUM`/`GROUP BY` 算出，不冗余存储；服务层用一条分组 SQL + Python 二次汇总（避免 N+1）；`item_id + date` 唯一约束 + 索引支撑；趋势按日聚合后在 Python 做累积 |

### 1.2 BOQ 解析库选型：**openpyxl + xlrd（不引入 pandas）**

- **结论**：后端新增 `openpyxl`（xlsx）+ `xlrd`（xls，>=2.0 仅支持 xls）。
- **理由**：
  1. 我们需要**细粒度控制原始单元格**（展开合并单元格、识别「BILL NO.x」标题行、跳过 TOTAL 行、按关键词定位漂移表头），pandas `read_excel` 会 eager 类型推断、自动 flatten 合并单元格、丢弃空行，反而丢失定位信息。
  2. `.xls` 只读 xlrd（openpyxl 不支持）；`.xlsx` 用 openpyxl。两者都把文件读成「二维原始值矩阵」，交给统一解析器处理，依赖最小（pandas 体积大、且底层仍调这两个库）。
  3. 解析是**一次性、低频次**操作（管理员上传时），不是热路径，无需 pandas 的向量化性能。
- 解析器输出**纯结构化预览**（不落库），由前端确认后再 POST 入库，保证「解析失败也不污染数据库」。

### 1.3 架构分层（沿用现有风格）

```
前端 React 页(Tab:统计/填报/BOQ管理)
   └─ api/boq.ts ──HTTP──▶ 后端 /api/v1/boq/*
                              ├─ api/boq.py        (路由 + 权限注入)
                              ├─ services/boq_parser.py   (脏 Excel -> 结构化预览)
                              ├─ services/boq_service.py  (版本/子目/填报 upsert)
                              ├─ services/boq_statistics_service.py (读取时聚合)
                              └─ models/boq.py      (boqs/boq_bills/boq_items/quantity_entries)
```

---

## 2. 数据模型设计

### 2.1 新增 4 张表（约定：主键 `StrSafeUUID`、金额 `Numeric(18,2)`、数量 `Numeric(18,3)`、枚举小写、表名 snake_case 复数、`created_at/updated_at`、项目级 `ondelete=CASCADE`）

> 表名采用 PRD 附录命名：`boqs`（即「BOQ 版本」载体，含 `version` 列 + `status=active` 标记激活版）、`boq_bills`、`boq_items`、`quantity_entries`。

| 表 | 关键字段 | 约束 / 关系 |
|----|---------|------------|
| `boqs` | `id, project_id(FK→projects CASCADE, idx), name, source_filename, currency(enum usd), version(int, default 1), status(enum active/superseded/archived, idx), uploaded_by(FK→users SET NULL), created_at, updated_at` | 每项目**单一激活版本**（status=active）；重传生成新行（version+1），旧行置 superseded |
| `boq_bills` | `id, boq_id(FK→boqs CASCADE, idx), bill_no(str), name, sort_order(int), created_at` | 分部（三级结构第 1 级） |
| `boq_items` | `id, boq_id(FK→boqs CASCADE, idx), bill_id(FK→boq_bills CASCADE, idx), item_code(str), description(Text), unit(str?), contract_quantity(Numeric18,3)?, contract_rate(Numeric18,2)?, contract_amount(Numeric18,2)?, created_at` | 子目（第 2 级）；`contract_amount` 由解析推导（量×单价） |
| `quantity_entries` | `id, project_id(FK→projects CASCADE, idx), boq_id(FK→boqs CASCADE, idx), item_id(FK→boq_items CASCADE, idx), workpoint_id(FK→workpoints SET NULL, idx?), date(Date, idx), completed_quantity(Numeric18,3), remark(Text?), created_by(FK→users SET NULL), created_at` + **唯一约束 `uq_quantity_entry_item_date(item_id, date)`** | 每日填报增量；同日同子目 = upsert 覆盖 |

**派生/聚合（不落库，读取时计算）**：
- 累计完成量 = `SUM(completed_quantity) GROUP BY item_id`
- 累计产值 = 累计量 × `contract_rate`
- 子目完成比例 = 累计量 ÷ `contract_quantity`（为 0 时置空）
- 分部汇总 = 该 Bill 下所有 Item 的 `contract_amount` 之和 / 累计产值之和
- 项目总进度 = Σ子目累计产值 ÷ Σ合同合价

### 2.2 与现有模型关系（Mermaid classDiagram）

```mermaid
classDiagram
    %% ===== 现有模型（仅展示与 BOQ 的关联侧）=====
    class Project {
        +UUID id
        +string name
        +string code
    }
    class User {
        +UUID id
        +UserRole role
        +UUID project_id
    }
    class Workpoint {
        +UUID id
        +UUID project_id
        +Numeric output_value
    }

    %% ===== 新增 BOQ 模型 =====
    class Boq {
        +UUID id
        +UUID project_id
        +string name
        +string source_filename
        +BoqCurrency currency
        +int version
        +BoqStatus status
        +UUID uploaded_by
        +datetime created_at
        +datetime updated_at
    }
    class BoqBill {
        +UUID id
        +UUID boq_id
        +string bill_no
        +string name
        +int sort_order
    }
    class BoqItem {
        +UUID id
        +UUID boq_id
        +UUID bill_id
        +string item_code
        +string description
        +string unit
        +Numeric contract_quantity
        +Numeric contract_rate
        +Numeric contract_amount
    }
    class QuantityEntry {
        +UUID id
        +UUID project_id
        +UUID boq_id
        +UUID item_id
        +UUID workpoint_id
        +date date
        +Numeric completed_quantity
        +string remark
        +UUID created_by
        +datetime created_at
    }

    class BoqCurrency {
        <<enumeration>>
        usd
    }
    class BoqStatus {
        <<enumeration>>
        active
        superseded
        archived
    }

    %% ===== 服务层 =====
    class BoqParser {
        +parse_xlsx(bytes) BoqParseResult
        +parse_xls(bytes) BoqParseResult
        -_expand_merged(ws) matrix
        -_locate_header(rows) col_map
        -_is_item_row(row) bool
    }
    class BoqService {
        +create_version(payload, user) Boq
        +get_active(project_id) Boq
        +activate(version_id, user) Boq
        +upsert_entries(payload, user) List~QuantityEntry~
    }
    class BoqStatisticsService {
        +summary(project_id, boq_id, from, to) dict
        +item_completion(project_id, boq_id, limit) List
        +trend(project_id, boq_id, granularity, from, to) dict
    }

    %% ===== 关系 =====
    Project "1" --> "*" Boq : CASCADE
    Project "1" --> "*" QuantityEntry : CASCADE
    User "1" --> "*" Boq : uploaded_by SET NULL
    User "1" --> "*" QuantityEntry : created_by SET NULL
    Workpoint "1" --> "*" QuantityEntry : workpoint_id SET NULL

    Boq "1" --> "*" BoqBill : CASCADE
    Boq "1" --> "*" BoqItem : CASCADE
    Boq "1" --> "*" QuantityEntry : CASCADE
    BoqBill "1" --> "*" BoqItem : CASCADE
    BoqItem "1" --> "*" QuantityEntry : CASCADE

    Boq ..> BoqCurrency
    Boq ..> BoqStatus

    BoqParser ..> BoqBill : produces draft
    BoqParser ..> BoqItem : produces draft
    BoqService --> Boq : manages
    BoqService --> QuantityEntry : upserts
    BoqStatisticsService --> QuantityEntry : aggregates
    BoqStatisticsService --> BoqItem : reads rate
```

### 2.3 索引与聚合性能

- `quantity_entries`: `(item_id, date)` 唯一约束（同时支撑 upsert 与按子目分组）；另建 `project_id`、`boq_id`、`date` 单列索引。
- `boq_items`: `boq_id`、`bill_id` 索引。
- 统计查询：一条 `GROUP BY item_id` 取累计量 → Python 按 `bill_id` 二次汇总（O(n)），避免对每条 item 发 SQL（原 dashboard 的 N+1 模式在此不用）。
- 数据量再大（十万级 entry）时，可选 `item_id+date` 复合索引已足够；物化汇总表属 P2，本 P0 不做。

---

## 3. API 接口定义

### 3.1 后端端点清单（前缀 `/api/v1/boq`，注册于 `api/router.py`）

| # | 方法 / 路径 | 权限 | 说明 | 关键入参 | 返回 |
|---|------------|------|------|---------|------|
| 1 | `POST /boq/parse` | `boq:manage`(admin) | 上传 xls/xlsx，返回解析预览（**不落库**） | `multipart: file, project_id` | `{preview:{bills:[{bill_no,name,items:[...]}], items_count, contract_total, errors:[{row,reason}], warnings:[...]}}` |
| 2 | `POST /boq/versions` | `boq:manage`(admin) | 确认入库：从预览新建一版 BOQ（旧激活版置 superseded） | JSON `{project_id,name,source_filename,currency,bills:[{bill_no,name,sort_order,items:[{item_code,description,unit,contract_quantity,contract_rate}]}]}` | `Boq`(含 id) |
| 3 | `GET /boq/versions` | `boq:view` | 版本列表（项目隔离；admin 可见全部含历史） | `?project_id` | `Boq[]`（含 status/version） |
| 4 | `GET /boq/versions/{id}` | `boq:view` | 版本详情（bill+item 树） | path | `Boq` 含 `bills[].items[]` |
| 5 | `POST /boq/versions/{id}/activate` | `boq:manage`(admin) | 切换激活版本（P1 回滚） | path | `Boq` |
| 6 | `GET /boq/active` | `boq:view` | 取当前项目激活 BOQ 树 | `?project_id` | `Boq` 含 `bills[].items[]` |
| 7 | `GET /boq/items` | `boq:view` | 子目列表 + **读取时累计**（用于填报页累计列/比例列） | `?project_id&boq_id&bill_id?` | `[{...item, cumulative_completed, cumulative_output, completion_pct?}]` |
| 8 | `POST /boq/entries` | `boq:fill` | 技术员批量填报/更新某日（upsert by item_id+date） | JSON `{project_id,boq_id,date,entries:[{item_id,completed_quantity,workpoint_id?,remark?}]}` | `QuantityEntry[]` |
| 9 | `GET /boq/entries` | `boq:fill`/`boq:view` | 取某日已填报记录（加载历史日期） | `?project_id&boq_id&date` | `[{item_id,completed_quantity,workpoint_id,remark}]` |
| 10 | `GET /boq/statistics/summary` | `boq:view` | 分部汇总 + 项目总进度（值口径） | `?project_id&boq_id&date_from?&date_to?` | `{project:{contract_total,output_total,completion_pct,...}, bills:[{bill_no,name,contract_amount,output_value,completion_pct,item_count}], date_from, date_to}` |
| 11 | `GET /boq/statistics/items` | `boq:view` | 子目完成比例榜（Top N / 全部） | `?project_id&boq_id&limit?` | `[{item_code,description,contract_quantity,cumulative_completed,completion_pct?,over_completed}]` |
| 12 | `GET /boq/statistics/trend` | `boq:view` | 时间趋势（日/周/月累计） | `?project_id&boq_id&granularity=day|week|month&date_from?&date_to?` | `{granularity, points:[{period, value, cumulative}]}` |

**权限注入**：所有接口先 `effective_project_id(user, requested)` 强制项目隔离；非 admin 忽略前端 project_id，用 `user.project_id`。`boq:manage` 走 `require_permission("boq:manage")`（=admin）；`boq:fill` 含 technician/project_manager/manager/admin；`boq:view` 含全部 5 角色。需在 `core/permissions.py` 的 `ROLE_PERMISSIONS` 新增这三个权限键。

### 3.2 关键 schema（Pydantic，放 `schemas/boq.py`）

```python
# 解析预览
class BoqItemDraft(BaseModel):
    item_code: str
    description: str
    unit: Optional[str] = None
    contract_quantity: Optional[float] = None
    contract_rate: Optional[float] = None
    contract_amount: Optional[float] = None   # 解析推导得到

class BoqBillDraft(BaseModel):
    bill_no: str
    name: str
    sort_order: int = 0
    items: List[BoqItemDraft]

class BoqParseResult(BaseModel):
    bills: List[BoqBillDraft]
    items_count: int
    contract_total: float
    errors: List[dict]      # {"row": int, "reason": str}
    warnings: List[dict]    # {"row": int, "reason": str}

# 入库
class BoqItemCreate(BaseModel):
    item_code: str
    description: str
    unit: Optional[str] = None
    contract_quantity: Optional[float] = None
    contract_rate: Optional[float] = None

class BoqBillCreate(BaseModel):
    bill_no: str
    name: str
    sort_order: int = 0
    items: List[BoqItemCreate]

class BoqVersionCreate(BaseModel):
    project_id: str
    name: str
    source_filename: Optional[str] = None
    currency: str = "usd"
    bills: List[BoqBillCreate]

# 填报
class QuantityEntryInput(BaseModel):
    item_id: str
    completed_quantity: float = Field(gt=0)   # 正数；0 表示清空当天
    workpoint_id: Optional[str] = None
    remark: Optional[str] = None

class QuantityEntryBatch(BaseModel):
    project_id: str
    boq_id: str
    date: date
    entries: List[QuantityEntryInput]

# 统计返回（节选）
class BoqBillSummary(BaseModel):
    bill_id: str
    bill_no: str
    name: str
    contract_amount: float
    output_value: float
    completion_pct: Optional[float]
    item_count: int

class BoqSummary(BaseModel):
    contract_total: float
    output_total: float
    completion_pct: float
    bill_count: int
    item_count: int
    bills: List[BoqBillSummary]
    date_from: Optional[str]
    date_to: Optional[str]
```

### 3.3 前端 api 封装规划（`frontend/src/api/boq.ts`）

```ts
export const boqApi = {
  parse: (file: File, projectId: string) => // POST /boq/parse (FormData)
  createVersion: (payload) => // POST /boq/versions
  listVersions: (projectId?) => // GET /boq/versions
  getVersion: (id) => // GET /boq/versions/{id}
  activateVersion: (id) => // POST /boq/versions/{id}/activate
  getActive: (projectId?) => // GET /boq/active
  getItems: (params) => // GET /boq/items (带累计)
  saveEntries: (payload) => // POST /boq/entries
  getEntries: (params) => // GET /boq/entries
  getSummary: (params) => // GET /boq/statistics/summary
  getItemCompletion: (params) => // GET /boq/statistics/items
  getTrend: (params) => // GET /boq/statistics/trend
}
```

---

## 4. 程序调用流程（Mermaid sequenceDiagram）

### ① 管理员上传 BOQ 并解析入库

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant FE as 前端(React)
    participant BE as 后端 /boq
    participant Parser as BoqParser
    participant DB as SQLite
    Admin->>FE: 选项目 + 拖入 .xlsx
    FE->>BE: POST /boq/parse (file, project_id) [boq:manage]
    BE->>BE: effective_project_id 强制隔离
    BE->>Parser: parse_xlsx(bytes)
    Parser->>Parser: 展开合并单元格 → 定位表头列
    Parser->>Parser: 按 BILL NO. 切分部 / 按编码识别子目 / 跳 TOTAL
    Parser->>Parser: 量×单价 推导合价 / 缺列进 errors
    Parser-->>BE: BoqParseResult(预览+错误行)
    BE-->>FE: {code:200, data:preview}
    FE-->>Admin: 左 Bill 树 + 右 Item 表 + 错误高亮 + 合同总额
    Admin->>FE: 点「确认入库」
    FE->>BE: POST /boq/versions (preview 原样回传)
    BE->>DB: 旧激活版 status=superseded
    BE->>DB: INSERT boqs + boq_bills + boq_items (单事务)
    DB-->>BE: 新 boq.id
    BE-->>FE: {code:200, data:boq}
    FE-->>Admin: 入库成功提示
```

### ② 技术员每日填报

```mermaid
sequenceDiagram
    actor Tech as 技术员
    participant FE as 前端(填报 Tab)
    participant BE as 后端 /boq
    participant DB as SQLite
    Tech->>FE: 进入填报，选日期
    FE->>BE: GET /boq/active (project_id) [boq:view]
    BE->>DB: SELECT 激活 boq + bills + items
    DB-->>FE: BOQ 树
    FE->>BE: GET /boq/items?boq_id= (带累计) [boq:view]
    BE->>DB: GROUP BY item_id SUM(completed_quantity)
    DB-->>FE: 各子目累计量/产值/比例
    FE->>BE: GET /boq/entries?date= (已存当天) [boq:fill]
    DB-->>FE: 当天 entries
    FE-->>Tech: 按 Bill 分组表：本期完成量(可填)+累计/比例
    Tech->>FE: 填若干子目本期完成量 + 备注
    FE->>BE: POST /boq/entries (entries[]) [boq:fill]
    BE->>DB: UPSERT ON CONFLICT(item_id,date) 覆盖
    DB-->>BE: QuantityEntry[]
    BE-->>FE: {code:200}
    FE-->>Tech: 保存成功（实时刷新累计/比例）
```

### ③ 打开产值统计页加载聚合数据

```mermaid
sequenceDiagram
    actor Mgr as 项目经理/管理层
    participant FE as 前端(统计 Tab)
    participant BE as 后端 /boq
    participant DB as SQLite
    Mgr->>FE: 进入「产值统计」
    par 并发 4 类聚合
        FE->>BE: GET /boq/statistics/summary [boq:view]
        BE->>DB: 激活版 items + GROUP BY item_id 累计
        BE->>BE: 按 bill 二次汇总 + 项目总进度
        DB-->>BE: bills 汇总 + 项目总额
        BE-->>FE: BoqSummary
    and
        FE->>BE: GET /boq/statistics/trend?granularity=month [boq:view]
        BE->>DB: SELECT date, SUM(qty*rate) GROUP BY date
        BE->>BE: 按 月 分桶 + 累积
        DB-->>BE: 日值序列
        BE-->>FE: {points:[{period,value,cumulative}]}
    and
        FE->>BE: GET /boq/statistics/items?limit=10 [boq:view]
        DB-->>BE: 子目完成比例榜
        BE-->>FE: 比例榜
    and
        FE->>BE: GET /boq/active [boq:view]
        DB-->>BE: BOQ 树(分部名)
        BE-->>FE: bills 元数据
    end
    FE-->>Mgr: KPI卡 + 项目总进度条 + 趋势折线 + 分部汇总表 + 比例榜
```

---

## 5. 任务列表（有序、含依赖、≤5 任务）

> 规则：不超过 5 个任务；每任务 ≥3 文件；按层/功能分组；T01 为基础设施。验收要点可照做不返工。

### T01 — 后端数据模型 + 迁移 + 权限扩展（基础设施）
- **依赖**：无
- **文件**：
  - `zhimou_gongbi/backend/app/models/boq.py`（新增 4 个模型 + `BoqStatus`/`BoqCurrency` 枚举）
  - `zhimou_gongbi/backend/app/models/__init__.py`（导入并导出 4 个模型）
  - `zhimou_gongbi/backend/app/main.py`（在 lifespan 的 import 行追加 `boq`）
  - `zhimou_gongbi/backend/app/core/permissions.py`（在 `ROLE_PERMISSIONS` 加 `boq:manage`/`boq:fill`/`boq:view`）
  - `zhimou_gongbi/backend/app/database.py`（**无需**改：新表由 `create_all` 自动建；仅备注 PostgreSQL 需 Alembic）
  - `zhimou_gongbi/backend/alembic/versions/xxxx_add_boq.py`（**新增** Alembic 迁移：4 张表 + 唯一约束）
- **验收**：
  1. `python -c "from app.models.boq import Boq, BoqBill, BoqItem, QuantityEntry"` 可导入；
  2. 启动后端，`zhimou.db` 出现 `boqs/boq_bills/boq_items/quantity_entries` 四表；
  3. `QuantityEntry` 存在唯一约束 `uq_quantity_entry_item_date`；
  4. PostgreSQL 执行 `alembic upgrade head` 成功建表；
  5. `core/permissions.py` 中 admin 拥有 `boq:manage`，technician/pm/manager 拥有 `boq:fill`+`boq:view`，documenter 拥有 `boq:view`。

### T02 — 后端 BOQ 解析器 + 版本/子目/填报 API
- **依赖**：T01
- **文件**：
  - `zhimou_gongbi/backend/app/services/boq_parser.py`（openpyxl/xlrd 读原始矩阵 → `BoqParseResult`；含合并单元格展开、表头动态定位、BILL/ITEM/TOTAL 识别、量价推导）
  - `zhimou_gongbi/backend/app/services/boq_service.py`（`create_version` 事务入库旧版置 superseded；`get_active`；`activate`；`upsert_entries` 用 `on_conflict_do_update`）
  - `zhimou_gongbi/backend/app/schemas/boq.py`（上述 Pydantic schema）
  - `zhimou_gongbi/backend/app/api/boq.py`（端点 1–9：parse/versions/active/items/entries）
  - `zhimou_gongbi/backend/app/api/router.py`（注册 `boq_router`，prefix=`/boq`）
- **验收**：
  1. 用 `docs/boq_sample_lot2_analysis.md` 对应的 LOT2 真实 xlsx 调 `POST /boq/parse`，成功解析出 7+ 个 Bill、86 个 Item，合同总额 ≈ $68,410,296；
  2. 脏行（缺单价/空量）进入 `errors`/`warnings` 且**不崩溃**；TOTAL/SUB-TOTAL 行被跳过；
  3. `POST /boq/versions` 入库后旧版 `status=superseded`、新版 `active`；
  4. `POST /boq/entries` 同日同子目二次提交 = 覆盖（验证唯一约束 upsert）；
  5. 非 admin 调写接口被 403（项目隔离生效）。

### T03 — 后端 产值聚合统计 API（读取时聚合）
- **依赖**：T01, T02
- **文件**：
  - `zhimou_gongbi/backend/app/services/boq_statistics_service.py`（`summary` 单分组 SQL + 按 bill 二次汇总；`item_completion` 比例榜；`trend` 日值→周/月分桶累积）
  - `zhimou_gongbi/backend/app/api/boq.py`（端点 10–12：statistics/summary、statistics/items、statistics/trend —— 追加到 T02 的同文件）
  - `zhimou_gongbi/backend/app/schemas/boq.py`（追加 `BoqSummary`/`BoqBillSummary`/`BoqTrendPoint` 等 —— 追加到 T02 的同文件）
- **验收**：
  1. 填几条 entry 后 `GET /boq/statistics/summary`：项目总进度 = Σ累计产值 ÷ Σ合同合价，与手工验算误差 < 0.01%；
  2. `contract_quantity=0` 的子目 `completion_pct=null` 不报错；
  3. `GET /boq/statistics/trend?granularity=week`：周为自然周（周一–周日），`cumulative` 单调不减；
  4. `over_completed=true` 在超额子目上正确标记（预警而非拦截）；
  5. 统计接口均走 `effective_project_id` 隔离。

### T04 — 前端 类型 + API 封装 + 导航/路由
- **依赖**：T02, T03（契约已定）
- **文件**：
  - `zhimou_gongbi/frontend/src/types/index.ts`（追加 `BoqVersion`/`BoqBill`/`BoqItem`/`QuantityEntry`/`BoqParsePreview`/`BoqSummary`/`BoqItemCompletion`/`BoqTrendPoint` 及 `BOQ_CURRENCY_LABELS` 等常量）
  - `zhimou_gongbi/frontend/src/api/boq.ts`（T03.3 的 11 个方法）
  - `zhimou_gongbi/frontend/src/utils/constants.ts`（NAV_ITEMS 追加 `{path:'/output-value', label:'产值统计', icon:'output', roles:[全部5角色]}`；追加 `BOQ_GRANULARITY_LABELS`）
  - `zhimou_gongbi/frontend/src/App.tsx`（注册 `<Route path="/output-value" ...>` 套 `MainLayout`+`ProtectedRoute`）
- **验收**：
  1. `npm run lint`（tsc --noEmit）通过，无类型错误；
  2. 导航出现「产值统计」入口，且按角色可见（admin 可见全部 Tab；技术员可见统计+填报；资料员仅统计）；
  3. `boqApi.parse` 以 `FormData` 上传文件并正确处理 `{code,message,data}` 包裹。

### T05 — 前端 产值统计页（三 Tab：统计 / 填报 / BOQ 管理）+ 图表组件
- **依赖**：T04
- **文件**：
  - `zhimou_gongbi/frontend/src/pages/OutputValuePage.tsx`（主页面：角色化 Tab 容器 + 项目切换联动 `useProject`）
  - `zhimou_gongbi/frontend/src/components/boq/BoqStatPanel.tsx`（KPI 卡 + 项目总进度条 + 趋势折线 + 分部汇总表 + 比例榜；复用 `echarts-for-react`）
  - `zhimou_gongbi/frontend/src/components/boq/BoqFillPanel.tsx`（按 Bill 分组填报表、本期完成量输入、行内实时累计/比例、提交）
  - `zhimou_gongbi/frontend/src/components/boq/BoqManagePanel.tsx`（仅 admin：上传/解析预览/错误高亮/确认入库/版本列表与激活）
  - `zhimou_gongbi/frontend/src/components/boq/BoqTrendChart.tsx`（趋势折线，日/周/月切换）
- **验收**：
  1. 统计 Tab 四类视图均来自真实聚合（非 mock）；趋势可切日/周/月；
  2. 填报 Tab 提交后累计/比例即时刷新，同日重复提交=覆盖；
  3. BOQ 管理 Tab 上传 LOT2 样例能展示预览与错误行，确认入库后统计页立即有数据；
  4. 超额完成子目在比例榜醒目提示但不阻断；
  5. 越权：技术员看不到 BOQ 管理 Tab，资料员看不到填报 Tab。

> **测试与验收（贯穿各任务）**：T02 用真实 LOT2 xlsx 做解析单测；T03 用 pytest 断言汇总/趋势数值；T05 手动走查三 Tab + 越权。不单列测试任务以守住 ≤5 上限，验证点已写入各任务验收。

---

## 6. 依赖包列表

**后端**（装到 `zhimou_gongbi/backend/venv`）：
```
openpyxl>=3.1.2     # .xlsx 解析（合并单元格/原始矩阵）
xlrd>=2.0.1         # .xls 解析（仅 xls；注意 2.x 已移除 xlsx 支持，故 xlsx 仍走 openpyxl）
```
> 不引入 pandas（解析逻辑需原始单元格控制，且 pandas 体积大）。其余 FastAPI/SQLAlchemy/PyJWT 等已在项目依赖中。

**前端**：无需新增依赖。`echarts@^5.5.0` 与 `echarts-for-react@^3.0.2` 已在 `package.json`（看板复用）。

---

## 7. 共享知识（跨文件约定）

- **响应包裹**：所有接口返回 `{code:int, message:str, data:Any}`，成功 `code=200`；统一用 `ApiResponse.success(...)`。前端 `client.ts` 拦截器已对 `code!==200` 自动 reject。
- **错误码约定**（沿用 `core/exceptions.py`）：401 未认证 / 403 越权 / 404 不存在 / 422 校验错 / 409 冲突；BOQ 解析业务错误**不抛异常**，而是放进 `data.preview.errors[]` 由前端高亮（解析是预览动作）。
- **金额/数量精度**：金额 `Numeric(18,2)`、数量 `Numeric(18,3)`；Python 侧用 `Decimal` 运算，`contract_amount = round(quantity * rate, 2)`；前端展示统一用 `toLocaleString` + `$` 前缀（P0 仅 USD）。
- **日期与时区**：`date` 类型存**本地业务日期**（无时区），ISO `YYYY-MM-DD`；趋势聚合在区间筛选时用 `date >= from AND date <= to`；周=自然周（周一–周日，复用 `utils/date_utils.get_week_range`），月=`YYYY-MM`。
- **项目隔离**：所有 BOQ 接口必须经 `effective_project_id(user, requested)`；非 admin 忽略前端 `project_id` 强制用 `user.project_id`；`quantity_entries`/`boqs` 均带 `project_id` 并建索引。
- **与 WP0-05 解耦**：本模块**不读写** `workpoints.output_value`；看板 KPI 接入（P1-06）另行通过统计接口取数，不在本模块改 workpoint 表。
- **激活版本语义**：`boqs.status='active'` 当前项目唯一；`create_version` 在单事务内把旧 active 置 `superseded` 再插新行，避免并发双激活。

---

## 8. 待明确事项

**无。** PRD 第五节的默认决策清单已覆盖全部歧歧义（BOQ 归属单一激活版、填报=当日增量、工点可选、固定 USD、读取时聚合、RBAC 五角色、与 WP0-05 解耦）；解析容错、语义冲突、聚合性能三风险已在 §1.1/§2.3/§3 给出具体应对。无需向用户反问。

---

*— 架构设计结束（高见远）—*
