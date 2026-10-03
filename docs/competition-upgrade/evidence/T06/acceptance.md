# T06 数据来源只读审计 —— 独立验收记录

- 任务：`03-施工与验收清单.md` T06（数据来源和演示隔离）中的**只读来源审计**部分。
- 执行范围：只读核验 + 产出可重跑台账工具。未改业务库、未改 `app/**`、未改前端、未改 `STATUS.json`、未运行任何 seed 写入路径。
- 执行时间：2026-09-24（生成时间见台账 `generated_at`）。
- 验收人：本任务执行 Agent（独立于台账生成动作，另行用未调用审计工具的 sqlite3 直连复核，见第 5 节）。

---

## 1 实际运行命令与输出摘要

工作目录：`D:\桌面\CHEC\竞赛\人工智能+竞赛\作品开发\智眸工笔_产品开发_WB\zhimou_gongbi\backend`

### 命令 1 —— 人类可读摘要（默认不写任何文件）

```
.\venv\Scripts\python.exe tools\provenance_audit.py
```

关键输出原文摘录：

```
== T06 只读来源台账 ==
数据库路径 : D:\桌面\CHEC\竞赛\人工智能+竞赛\作品开发\智眸工笔_产品开发_WB\zhimou_gongbi\backend\zhimou.db
打开方式   : file:D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB/zhimou_gongbi/backend/zhimou.db?mode=ro  [read-only (mode=ro + PRAGMA query_only)]
演示清单   : D:\...\zhimou_gongbi\backend\tools\.seeded_leki.json
清单条数   : {'daily_logs': 149, 'images': 155, 'plans': 32, 'issues': 13, 'workpoints': 8, 'log_images': 149, 'image_files': 150}

表                          总行数       与清单相交     未相交        其中来源未知
daily_logs                 387         149     238            11
site_images                506         155     351            15
weekly_plan_tasks           42          32      10             8
issues                      20          13       7             1

[daily_logs] 未相交行（238 行）来源分类：
    demo_project_code         226  所属项目编码声明为演示（DEMO-*）
    ai_generated_marker         1  AI 生成草稿标记（来源可辨为模型，不证明真实采集）
    unknown_source             11  来源未知（不在清单内≠真实）
    分类合计等于未相交行：True
[site_images] 未相交行（351 行）来源分类：
    demo_project_code         336  所属项目编码声明为演示（DEMO-*）
    unknown_source             15  来源未知（不在清单内≠真实）
    分类合计等于未相交行：True
[weekly_plan_tasks] 未相交行（10 行）来源分类：
    demo_project_code           2  所属项目编码声明为演示（DEMO-*）
    unknown_source              8  来源未知（不在清单内≠真实）
    分类合计等于未相交行：True
[issues] 未相交行（7 行）来源分类：
    demo_project_code           6  所属项目编码声明为演示（DEMO-*）
    unknown_source              1  来源未知（不在清单内≠真实）
    分类合计等于未相交行：True

来源字段检查（缺失即无法在库内区分来源）：
    daily_logs            无来源类字段
    site_images           ['original_filename']
    weekly_plan_tasks     无来源类字段
    issues                无来源类字段
    唯一带来源列的表 recognition_results：[{'source': 'ai', 'ai_provider': 'jiaorong', 'is_demo': 0, 'rows': 90}, {'source': 'demo', 'ai_provider': 'rule_engine', 'is_demo': 0, 'rows': 120}, {'source': 'rule_engine', 'ai_provider': 'rule_engine', 'is_demo': 0, 'rows': 3}]
    （is_demo 全部为 0 —— 该标记当前不可用于区分演示）

评测快照失联情况：
    快照条数         : 100
    引用日报 ID 条数  : 100
    日报 ID 在当前库 : 0
    影像 ID 在当前库 : 0
    recognition_source 分布 : {'ai': 2, 'None': 98}
    ai_provider 分布         : {'jiaorong': 2, 'None': 98}

日报—影像关联：
    关联总行数 1392，涉及影像 1392 张，其中属演示清单 150 张
影像文件缺失：336 / 506  （按项目 {'DEMO-2026': 336}）
```

### 命令 2 —— 生成台账（唯一一次落盘，写的是 evidence 目录，不是业务库）

```
.\venv\Scripts\python.exe tools\provenance_audit.py --out "D:\桌面\CHEC\竞赛\人工智能+竞赛\作品开发\智眸工笔_产品开发_WB\docs\competition-upgrade\evidence\T06\provenance-ledger.json"
```

stderr：`台账已写入：D:\...\docs\competition-upgrade\evidence\T06\provenance-ledger.json`（退出码 0）。

### 命令 3 —— `--json` 到 stdout

```
.\venv\Scripts\python.exe tools\provenance_audit.py --json
```

输出为完整台账 JSON（与命令 2 落盘内容同构）；已确认 stdout 可被管道/重定向消费，且此时**不写任何文件**（因为未传 `--out`）。

### 只读模式确认

- 工具用 `sqlite3.connect("file:<abs>?mode=ro", uri=True)` 打开，并随后执行 `PRAGMA query_only = ON`。
- 运行前后业务库主文件指纹完全一致：
  - `SHA256 = 484B494CF27D49FBEE18AFDAC52590ED2407753A17D3A2B715F85A4A3AAC3C2E`（多次运行前后相同）
  - `Length = 3809280`，`LastWriteTime = 2026/9/19 22:29:41`（未变）

---

## 2 台账工具本身的设计要点

`zhimou_gongbi/backend/tools/provenance_audit.py`

- 只读：`mode=ro` URI + `PRAGMA query_only`；任何写入都会被 SQLite 拒绝。
- 默认不写文件；仅 `--out <path>` 落盘，且只写该 JSON。`--json` 走 stdout。
- 打印实际数据库绝对路径与只读 URI（`access_mode.db_path` / `access_mode.uri`），便于复核。
- 不读 `.env`、不读密钥/令牌；用户维度**只输出不同用户数**（`distinct_created_by_in_unmatched_unknown` 等），不逐条导出用户名或创建人标识。
- 分类口径（只用可判定证据，不做文本猜测）：

| 分类 | 判定条件 |
|---|---|
| `demo_manifest` | id 出现在 `.seeded_leki.json` 对应键中（精确字符串交集） |
| `demo_project_code` | 所属项目 code 以 `DEMO` 开头（DEMO-2026） |
| `demo_upload_path` | 仅影像：`file_path` 含 `leki_demo` 或 `original_filename` 以 `seed_unassigned_` 开头 |
| `ai_generated_marker` | 仅日报：`ai_generated=1` 或 `ai_draft_snapshot` 非空 |
| `real_source_marker` | 存在真实外部来源标识字段。当前四张关键表**没有**该字段，因此恒为 0 |
| `unknown_source` | 以上都不成立。未知就是未知 |

- 自校验：`classification_sums_to_unmatched` 必须为 `true`（未相交行分类合计 = 未相交行数）。本次四张表全部 `true`。
- 清单漂移校验：`cross_links.manifest_drift` 显示清单内 149/155/32/13 个 id **全部仍在库中**，没有"清单有、库没有"的悬空项。

---

## 3 关键数字（工具实际跑出，非手写估计）

### 3.1 四张关键表

| 表 | 总行数 | 与演示清单精确相交 | 未相交 | 未相交中来源未知 | 未相交中明确演示类 |
|---|---|---|---|---|---|
| `daily_logs`（日报） | 387 | **149** | 238 | 11 | 226（DEMO-2026）+ 1（AI 草稿标记） |
| `site_images`（影像） | 506 | **155** | 351 | 15 | 336（DEMO-2026） |
| `weekly_plan_tasks`（计划） | 42 | **32** | 10 | 8 | 2（DEMO-2026） |
| `issues`（问题） | 20 | **13** | 7 | 1 | 6（DEMO-2026） |

> 命名说明：任务书写的是 `production_plans`，但当前库**不存在**该表；计划数据实际在 `weekly_plan_tasks`（台账里以 `design_table_name` 注明）。本审计按实际表名执行。

### 3.2 未相交行的可判定证据（只输出计数）

- `daily_logs` 未相交 238 行：226 行属项目编码 `DEMO-2026`（项目名自称"演示数据"），1 行带 AI 草稿标记（属 `SPFL-2024`），11 行来源未知（`LEKKI-LOT1-LOT2` 3 + `P6VERIFY-*` 2 个项目各 3 + `SPFL-2024` 2）。未相交行的状态分布：`submitted` 7 / `draft` 4 / `pending_review` 1。
- `site_images` 未相交 351 行：336 行属 `DEMO-2026`；15 行来源未知（`LEKKI-LOT1-LOT2` 13 + `SPFL-2024` 2），拍摄方式 `phone` 14 / `drone` 1，涉及不同上传者 1 人。
- `weekly_plan_tasks` 未相交 10 行：2 行属 `DEMO-2026`，8 行来源未知（全部 `LEKKI-LOT1-LOT2`）。
- `issues` 未相交 7 行：6 行属 `DEMO-2026`，1 行来源未知（`LEKKI-LOT1-LOT2`）。

### 3.3 来源字段现状（这是 T06 最关键的结构性发现）

- `daily_logs` / `weekly_plan_tasks` / `issues` **完全没有**来源类字段；`site_images` 只有一个 `original_filename`。
- 全库唯一带来源列的表是 `recognition_results`：`source` / `ai_provider` / `is_demo`。
  - `source=ai, ai_provider=jiaorong` → 90 行
  - `source=demo, ai_provider=rule_engine` → 120 行
  - `source=rule_engine, ai_provider=rule_engine` → 3 行
  - **`is_demo` 在 213 行里全部为 0**，包括 `source=demo` 的 120 行 —— 该标记当前不能用来区分演示与真实。
- 结论：当前库内**无法靠字段**区分四张关键表的来源，只能靠外部清单交集 + 项目编码 + 上传路径这些间接证据。这正是 T06 要补来源字段的原因。

### 3.4 评测快照失联实况

文件：`zhimou_gongbi/backend/tools/eval_set/leki_weak_labels.jsonl`

- 数据行 **100**（另有 6 行 `#` 注释）。
- 100 行全部带 `provenance.daily_log_id`；**0** 个能在当前库找到；**0** 个落在演示清单里。
- 100 行的 `image_id` **0** 个能在当前库里找到。
- `recognition_source`：`ai` 2 行，缺失 98 行；`ai_provider`：`jiaorong` 2 行，缺失 98 行。

---

## 4 来源字段与文件完整性附带发现

- 日报—影像关联 `daily_log_images`：1392 行关联到 1392 张不同影像，其中属于演示清单的 **150** 张；**149** 条关联来自演示清单日报，另有 **1** 条关联是「非演示日报 → 演示影像」。
- `site_images.file_path` 磁盘存在性：506 行有路径，**336 行文件在磁盘上不存在**，全部属 `DEMO-2026` 项目（即演示项目的影像记录 100% 指向缺失文件）。LEKKI 的 168 行、SPFL 的行都有实际文件。

---

## 5 独立复核（不依赖审计工具）

用一段与工具无关的一次性 sqlite3 只读脚本，直接对清单做交集：

```
.\venv\Scripts\python.exe -c "...set(id from table) & set(manifest ids)..."
```

输出：

```
cross-check matched: {'daily_logs': 149, 'site_images': 155, 'weekly_plan_tasks': 32, 'issues': 13}
```

与工具输出完全一致。业务库主文件 SHA256 在全部运行前后保持 `484B494CF27D49FBEE18AFDAC52590ED2407753A17D3A2B715F85A4A3AAC3C2E`。

### 关于 `-shm` 旁文件的如实说明（我制造的唯一一次磁盘副作用）

只读连接 WAL 模式库时，SQLite 会在同目录创建/刷新 `zhimou.db-shm`（32768 字节，共享内存索引），即使没有任何写事务。实测：

1. 删除 `zhimou.db-shm` 后，仅用 `mode=ro` 连接一次，该文件即被重新创建，`LastWriteTime` 更新。
2. 同一操作后 `zhimou.db` 的 SHA256、长度 `3809280`、`LastWriteTime 2026/9/19 22:29:41` 全部不变；`zhimou.db-wal` 仍为 0 字节且时间戳仍为 2026/9/24 10:24:36（早于本次审计）。

结论：**业务数据零写入**，但严格的"不产生任何文件系统变化"没有做到 —— 这是 SQLite 只读访问 WAL 库的引擎行为，不是数据写入。

补充实测（副本隔离方案并不能消除 `-shm`）：把 `zhimou.db` 复制到 `%TEMP%\t06_scratch\`（删掉 `-shm`/`-wal` 后），仅用 `mode=ro` 连接一次，`zhimou.db-shm` 与 `zhimou.db-wal` 仍然被创建。因此"连 `-shm` 都不能出现"这一条件在当前 SQLite 版本下**不可达**，除非把副本数据库预先转成非 WAL 模式或改用不可写介质——那已超出只读审计范围，本次未做（见第 8 节）。

---

## 6 与 `00-接手入口.md` 既有结论的逐条对照

| # | 既有交接结论（00-接手入口.md 第 27/28 行） | 本次实测 | 是否一致 |
|---|---|---|---|
| 1 | 本地莱基项目 152 份日报 | `LEKKI-LOT1-LOT2` 日报 **152** 行 | **一致** |
| 2 | 其中 149 个 ID 与演示生成清单精确相交 | 全库与清单相交 **149**；且全部 149 都属 LEKKI（清单只覆盖该项目） | **一致** |
| 3 | 155 图片记录与清单匹配 | `site_images` 与清单相交 **155** | **一致** |
| 4 | 32 计划记录与清单匹配 | `weekly_plan_tasks` 与清单相交 **32** | **一致** |
| 5 | 其他记录不能因为不在清单中就自动认定为真实 | 未相交行一律按证据分类，证据不足即 `unknown_source`；工具不含"不在清单=真实"的分支 | **一致** |
| 6 | 100 条评测快照引用的日报 ID 均未在当前库找到 | 100 行全带 `daily_log_id`，**0** 行命中当前库 | **一致** |
| 7 | 其中 98 条没有真实 AI 来源标识 | `recognition_source` 缺失 98 行、`ai` 仅 2 行；`ai_provider` 缺失 98 行、`jiaorong` 仅 2 行 | **一致** |

**没有任何一条与既有交接记录不一致。** 本次新增（既有记录未覆盖、由本次实测首次量化）：

- 全库总行数：日报 387 / 影像 506 / 计划 42 / 问题 20（既有记录只给了莱基与清单口径）。
- 未相交行中"来源未知"的确切规模：日报 11、影像 15、计划 8、问题 1。
- 关键表缺来源字段；`recognition_results.is_demo` 213 行全为 0。
- 演示项目 `DEMO-2026` 的影像记录 336 行 100% 文件缺失。
- 存在 1 条「非演示日报 → 演示影像」的关联。

---

## 7 明确未验证事项

1. **不能因为某条日报不在演示清单里就判定它是真实试点。** 本审计只做"是否与清单精确相交"和"是否带可判定演示/AI 标记"的二分，剩下的只有 `unknown_source`。莱基项目 3 条未相交日报、13 张未相交影像、8 条未相交计划、1 条未相交问题都只是**来源未知**，没有任何一条被证明是真实现场采集。
2. **照片被演示记录复用的情况未被逐字节证实。**
   - 已证实的事实：`seed_leki_demo.py` 的 `real_image_pool()` 从既有 `site_images` 里挑磁盘上真实存在的文件，用 `shutil.copy2` 复制到 `uploads/leki_demo/...` 作为演示影像。因此**演示影像的字节来自真实照片副本**。
   - 已证实的事实：149 条演示日报关联的演示影像共 150 张，全部只被莱基演示日报引用；13 张未相交的莱基影像**没有**被任何演示日报引用（`links_demo_image_from_non_demo_log=1` 指的是另 1 条非演示日报引用演示影像）。
   - **未验证**：没有做 sha256 逐字节比对，因此不能说清"哪些真实照片被哪条演示记录复用"的完整映射；也没有验证被复用的原始照片在业务上代表哪一天、哪个工点。影像内容与拍摄日期的真实性完全未验证。
3. **评测快照失联的实际情况比"未找到"更复杂。** 100 条快照的 `image_id` 与 `daily_log_id` 在当前库**都不存在**，且其中 0 条落在演示清单里 —— 说明这批样本引用的是**另一批已不在当前库的记录**（既不是当前演示集，也不是当前莱基日报集）。快照的 `has_local_file` 字段自称 `true`，但本审计**没有**去磁盘核对这些影像文件是否真的存在（未做，见第 8 节）。这 100 条快照目前**不能作为真实标签集**，也不能作为演示数据成效，来源状态是"失联未定"。
4. **`recognition_results` 的 `source=demo` 120 行没有被进一步核验。** 它们说明"这条识别结果是演示/规则引擎产物"，但 `is_demo=0` 与之矛盾；本审计只如实列出分布，未判定哪一列是权威。
5. **`unknown_source` 不等于伪造。** 莱基 3 条未相交日报的内容风格（如 `桥面铺装层混凝土浇筑完成，振捣密实，覆盖养护`、带真实用户名下的 `draft`/`pending_review` 状态）与种子脚本的模板化文本不同，但这只是**观察**，不构成真实性证据。

### 限制

- **只做了本地 SQLite 只读核验**：未连接 PostgreSQL，未在其他库/生产库核验，未做跨库一致性检查。
- **未做业务人员确认**：没有任何一条记录经现场人员确认归属；本文件不主张任何工程事实。
- 未运行 `seed_leki_demo.py` / `seed.py` / `seed_demo.py`，未做副本迁移验证（T06 产物中的"副本迁移验证"未包含在本次只读审计范围内）。
- 未运行全量 pytest，未改动 `app/**`、前端、`STATUS.json`。
- 未读取 `.env`、未读取或输出任何密钥/令牌。
- 本文件**不主张**"真实试点""准确率""节省比例"等任何结论；这些不在只读来源审计的证明能力范围内（对应 R13）。

---

## 8 未完成部分

1. **`site_images.file_path` 与磁盘文件的 sha256 逐字节比对（影像复用映射）未做** —— 本轮只统计了"文件是否存在"，没有对演示影像与原始真实照片做内容摘要比对，因此无法给出复用映射表。
2. **评测快照 `has_local_file=true` 的真实性未核验** —— 未去磁盘确认这 100 个影像文件是否真的存在。
3. **`-shm` 旁文件的产生未消除** —— 已实测副本隔离方案同样会产生 `-shm`/`-wal`，因此在只读连接 WAL 库的前提下该副作用不可达零；未尝试"先把副本转为非 WAL 模式"这条路径（那需要写入副本，属另一类方案，本任务不做）。
4. **PostgreSQL / 生产库、业务人员确认**均未进行，按任务边界属本轮明确排除项。
