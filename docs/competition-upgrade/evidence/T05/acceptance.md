# T05 手机弱网、账号归属与幂等

- 日期：2026-09-24；规则 R11（幂等键与用户/项目/载荷摘要绑定；同键不同载荷冲突）、R12（离线草稿与队列绑定采集账号和项目；换账号不得自动用新身份上传旧队列）；验收人：Sol。
- 基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。

## 问题（旧实现的实际缺陷）

| # | 缺陷 | 成因 | 后果 |
|---|---|---|---|
| 1 | 换账号替他人上传 | 队列记录没有 `ownerId`；`syncQueue` 用**当前 token** 上传队列里任何一条 | 同一台手机上，B 登录后把 A 拍的现场影像以 B 的身份传进影像库 —— 采集人错误、责任落错人 |
| 2 | 换项目传错工地 | 队列记录虽然存了 `projectId`，但续传不校验当前项目 | 弱网期间切了项目，待传影像被传进另一个工地 |
| 3 | 服务端成功但回包丢失 → 重复影像 | 手机端从不发送幂等键（后端 `idempotency_key` 早已支持，但客户端未接） | 一次采集在库里出现多条 site_image |
| 4 | 整批上传只进一张 / 假成功 | `uploadQueued` 把整批文件塞进一次请求并共用一个键；而服务端的键语义是"每次上传任务一个键"，重放只回第一条 | 界面显示"已续传 N 批"，实际只入库一张 |
| 5 | 未确认就删除队列 | 上传后直接 `offlineQueue.remove`，不校验服务端确认的条数 | 显示同步成功但库里没有，且本机数据已删 |
| 6 | 本机写失败被吞 | `saveOffline` 抛错只在 `!online` 分支被捕获；在线失败分支没有 try | 技术员以为照片已安全，实际既没上传也没暂存 |
| 7 | 历史队列无归属 | 旧 IndexedDB 记录没有 `ownerId` | 无从判断归属；旧实现会直接用当前账号上传 |

## 修复

### 后端（权威侧）

- `app/models/image.py`：新增 `content_sha256`（原件内容 SHA-256）。
- `app/services/image_service.py`：
  - 读取请求体后计算 `content_sha256` 并入库；
  - 幂等的**重放判定移到读取内容之后**：同键 + 同内容 → 返回原记录（`idempotent_replayed`）；同键 + 不同内容 → `ConflictException`（409）。旧实现的早退分支在读取请求体之前，物理上无法比较内容，只能把不同内容也当重放 —— 这是本次修复的关键点。
  - 并发分支（唯一索引冲突后重查）同样做内容比对；
  - 历史记录 `content_sha256` 为空时不做内容判定（当时没有留摘要，不凭"不知道"判用户传错）。
- `alembic/versions/031_image_content_sha256.py`：PG 加列（SQLite no-op，演示库由 `create_all` 管理）；head 由 030 → 031。

### 前端（手机端）

- 新增 `src/mobile/queuePolicy.ts`（纯逻辑）：归属与续传判定（`ok` / `legacy-unassigned` / `other-account` / `project-mismatch` / `no-files`）、按文件生成稳定幂等键 `ml:<recordKey>#<index>`（≤80 字符列宽）、队列分区、按账号统计待传数量、**只有服务端确认足量才允许移除**、本机存储失败的分类提示。
- `src/mobile/types.ts`：`QueuedUpload` 增加 `ownerId` / `ownerName` / `clientRecordId`。
- `src/mobile/offlineQueue.ts`：IndexedDB 升级到 v2（新增按 `ownerId` 的索引，升级不猜测归属）；新增 `assignOwner` 供用户**显式**认领历史记录。
- `src/mobile/api.ts`：`uploadFiles` 支持 `idempotencyKey`；`uploadQueued` 改为**逐文件上传**，每个文件用自己稳定的键（修掉"整批共用一个键只进一张"）。
- `src/mobile/MobileApp.tsx`：
  - 采集时固化 `ownerId`/`ownerName`/`clientRecordId`；在线直传也带幂等键（`<recordKey>#0`）；
  - `syncQueue` 只续传"当前账号 + 当前项目"的记录，其余按原因提示、绝不代传；
  - 成功判定改为"服务端确认条数 ≥ 本批文件数"才移除，否则保留并标记；
  - 待传列表逐条显示采集账号与阻塞原因，未归属记录提供"归属到当前账号"；
  - 本机写入失败（配额/隐私模式）给出具体提示，不再静默。

## 验收执行

### 后端（HTTP 级，`tests/test_t05_upload_idempotency.py`，3 passed）

| 用例 | 结果 |
|---|---|
| 同键同内容重传（模拟"服务端已入库但回包丢失"） | 200，返回**同一条**影像 id，`idempotent_replayed=true`，不新增记录 |
| 同键不同内容 | 409，且原记录未被覆盖（详情仍可读） |
| 同键换分项 | 409/422，拒绝 |

### 前端（`node --test`，13 项 T05 用例）

- 归属判定：正确归属可续传；无 owner → `legacy-unassigned`（文案含"不会自动猜测归属"）；他人账号 → `other-account`；未登录 → 拒绝；异项目 → `project-mismatch`；文件丢失 → `no-files`。
- 幂等键：同一批任意次重试键完全相同；不同文件键不同；≤80 字符。
- 队列分区与按账号计数（未归属单列 `__unassigned__`）。
- `resolveUploadOutcome`：确认足量才 `remove=true`；不足量保留并给出 `2/3` 具体提示。
- `storageFailureMessage`：配额不足给具体提示。

### 门禁

- `npm run lint`（tsc --noEmit）通过；`npm run test:unit` 37 passed；`npm run build`（可达性 + 单测 + tsc + vite）通过。
- 后端迁移链守卫更新到 head 031，并新增"031 必须接在 030 之后"的链断言；`test_stage1b_guards`、`test_stage2a_guards`、`test_migration_fk_type_consistency` 共 18 passed。

## 独立反例（未照抄既有用例）

- 我构造了"同键不同内容"的反例，并**先证明旧实现会返回 200 + 旧记录**（用 `ZHIMOU_IDEM_TRACE_FILE` 记录到：`dup-hit recorded=ebda… incoming=3944…` 仍走重放分支）——根因是重放判定发生在读取请求体之前，因此它拿不到新内容。修好后同一反例返回 409。
- 前端反例：`syncQueue` 的旧逻辑对 `ownerId=user-b` 的记录会直接用当前 token 上传；现在 `planQueueItem` 返回 `other-account` 且不产生任何上传调用。
- 前端反例：旧 `uploadQueued` 整批一个键；新实现逐文件上传，键数为文件数，且每个键可重算。

## 限制与未验证

- **未做真实浏览器/真机验收**：本机没有可用的浏览器自动化通道，IndexedDB 升级路径、`blob` 丢失场景、实际离线-在线切换未在浏览器中实操。规则已抽成纯函数并被单测覆盖（含损坏数据与配额失败），但"组件接线是否正确"只由 tsc + 可达性门禁 + 代码审读保证。
- **未接后续业务写入的幂等键**：本次只覆盖影像上传。上报日报/批量复核等后续写入的幂等属 T08 账本范围，未在本任务声称完成。
- **PG 未运行**：031 的 PG 分支未实跑。
- **开发库需要迁移**：本地 `zhimou.db` 当前 schema 停在 030，而 ORM 已要求 `site_images.content_sha256`；下次启动前需执行 `alembic upgrade head`。本轮**未**对业务库执行迁移（属需授权的数据变更）。

## 结论

**accepted（含浏览器/真机未验证项）**。T05 的四类缺陷已修复并有可重跑证据：队列绑定采集账号与项目、换账号/换项目不再代传、幂等键稳定且逐文件、同键不同内容冲突、只有服务端确认才清队列、本机写失败如实提示。
