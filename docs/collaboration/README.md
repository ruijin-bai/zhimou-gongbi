# 智眸工笔两人开发：照着做

2026-10-03。仓库已经在你的账号下：`https://github.com/ruijin-bai/zhimou-gongbi`，目前为私有仓库，你有管理员权限。队友不另建仓库、不拿你的账号登录，也不通过网盘交换整套源码和业务库。

## 当前协作基线

共同仓库为 `ruijin-bai/zhimou-gongbi`，共同分支 `main`。你现在使用独立项目目录 `智眸工笔_Codex`；队友在自己的电脑clone同一私有仓库。旧工作目录有历史与未提交成果，不把其旧分支直接推回新的main。

当前代码以已验证协作基线为底，整合前端b8569600与后台8d924fbf的最新交融适配及相关回归/联合验收脚本。版本和真实接口阻塞统一见[当前基线](../CURRENT.md)，不沿旧Agent任务卡继续派单。

旧GitHub历史已在本机 `.runtime/github-before-clean-20261003.bundle` 验证归档；旧文档已撤出当前目录，恢复方法见[清理说明](../CLEANUP.md)。

| 条件 | 状态 |
|---|---|
| 私有仓库和你的管理员权限 | 已只读核实 |
| 固定新成果的本地共同分支、独立目录 | 已创建 |
| 启动、安装、端口与数据库隔离脚本 | 已提供；实测结果见 acceptance-current.md |
| PR、任务卡、私有文件门禁、Node 24 CI | 已在共同分支准备 |
| main 上传 / 旧分支清理 / 云端 CI | 已完成；5/5作业通过，详见 acceptance-current.md |
| main保护 | 当前私有方案API403；本地防误推已配置并实测，仍需互审PR |
| 队友权限 | 用户自行在GitHub邀请；队友接受后才生效，当前状态见CURRENT |
| 队友电脑安装与启动 | 须队友执行，不能由本机测试代替 |

两人各有代码目录、分支、数据库、上传目录和配置。分享的是**代码变更**。旧目录业务快照单独保留，其数据不会复制给队友；当前启动状态见CURRENT。最新共享代码云端CI已通过（SQLite1878、真实PG8、前端133及两项安全门禁）；详细收据见[最新共享验收](acceptance-latest.md)。GitHub代码合并不等于运行副本自动发布。

## 先理解四个词

- 仓库：你们共用的代码档案，放在你的 GitHub 账号下。
- 克隆 clone：从仓库下载一份完整代码到自己的电脑，只需第一次做。
- 分支 branch：从共同版本分出一条个人修改路线；你改完不会立即覆盖队友。
- PR：请求把个人分支合入共同分支，GitHub 会展示逐行差异，另一人能检查并提出修改意见。

流程：共同分支 → 你/队友任务分支 → 自测与 PR → 另一人复核 → 你合入共同分支 → 双方取回新版本。

## 第一次：你做什么

1. 用户自行邀请：确认队友自己的GitHub用户名，不共享本人账号。
2. 打开[仓库邀请页](https://github.com/ruijin-bai/zhimou-gongbi/settings/access) → Add people → 搜用户名 → 邀请。私有仓库不能只发链接就让队友读取。个人私有仓库协作者具有写权限；当前方案无法将其限定为“可推任务分支但绝不能合并main”，不能把双方约定当成服务器权限限制。
3. 队友在自己的 GitHub 通知或邮件中接受邀请。回到 Settings 查看实际权限，不共享你的密码或令牌。
4. GitHub 默认分支维持 `main`；新的 main 是本次最新代码的全新起点。旧 GitHub 代码不再作为开发基线。
5. 私有仓库分支保护取决于账号方案；若支持，对 main 启用：要求 PR、1人批准、最后提交后重新批准、讨论全部解决、必需 CI。检查名称为 `secret-scan`、`collaboration-boundary`、`frontend`、`backend-sqlite`、`backend-postgres`，以首轮云端实际显示为准。若不支持，继续保持私有，通过两人约定执行，不能宣称硬保护已生效。

本次实测：GitHub API 403明确表示当前私有仓库方案不支持分支保护。因此保持私有，Init 自动安装本地 pre-push 防误推：个人电脑直接 push/delete main 会被拒绝，个人任务分支正常。它不是远端强制权限，`--no-verify`或网页仍能绕过，所以两人必须遵守PR复核约定；本轮未购买服务。

你使用本轮从远端重新克隆的新项目 `智眸工笔_Codex`；`.runtime/team-owner` 是上一轮临时副本，后续不再作为你的开发入口。队友在自己电脑另选目录 clone。不要把发布工作树或有未提交修改的原目录当作新的 main 开发目录。

## 第一次：队友做什么（Windows）

先安装：Git、Node.js **24 LTS**、Python **3.11或3.12**、PowerShell **7**、Docker Desktop（启动并切到 Linux containers）。可从各软件官网下载安装；不要用旧 README 的 Node 20 和 SQLite 自动演示启动。

打开 PowerShell 7，在自己选定的开发目录执行（共同分支发布后才可 clone）：

```powershell
git clone --branch main https://github.com/ruijin-bai/zhimou-gongbi.git
cd zhimou-gongbi
git config user.name "你的姓名或GitHub昵称"
git config user.email "你的GitHub提交邮箱"
git switch -c codex/teammate-first-task
pwsh -NoProfile -File tools/team/team.ps1 -Action Init -Role teammate
pwsh -NoProfile -File tools/team/team.ps1 -Action Install
pwsh -NoProfile -File tools/team/team.ps1 -Action Doctor
```

首次 GitHub 认证按 Git Credential Manager 浏览器提示登录**队友自己的账号**；账号密码不能直接用作 Git HTTPS 密码。没有访问权限先核实邀请是否接受，不改成公开仓库。

你在 `智眸工笔_Codex` 做同样操作，但 Init 用 `-Role owner`，个人分支使用 `codex/owner-任务名`。本次新目录已完成 Init、Install 与 Doctor，接下来认领具体任务再开发。本机实测及本轮预配置范围见验收文件，重复 Init 保留配置。

启动分两个终端，两个终端都在同一个代码目录：

```powershell
# 终端1：会先启动独立 PG，迁移这个开发库，再启动后台
pwsh -NoProfile -File tools/team/team.ps1 -Action Backend
```

```powershell
# 终端2：前端明确连接本人的开发后台
pwsh -NoProfile -File tools/team/team.ps1 -Action Frontend
```

| 人员 | 浏览器 | 后台 | PostgreSQL |
|---|---|---|---|
| 你 owner | http://127.0.0.1:3111 | 8111 | 55433 |
| 队友 teammate | http://127.0.0.1:3112 | 8112 | 55434 |

各自电脑上的 `127.0.0.1` 只指各自电脑。队友不能通过你的 localhost3100 访问你的副本；本方案不开放公网。

空库只初始化 admin 和全局模板，**没有演示项目、日报、照片**。用户名 admin；随机密码在自己电脑 `.runtime/team/.env` 的 `INITIAL_ADMIN_PASSWORD`，自己在编辑器查看，别发到聊天或提交。开发验证使用人工创建的明确合成项目/照片，或现有自动化测试的合成 fixtures；不能冒充真实试点，也不能复制原业务资料。

停止：两个终端各按 Ctrl+C；数据库再执行：

```powershell
pwsh -NoProfile -File tools/team/team.ps1 -Action DbStop
```

数据卷保留。再次启动仍用 Backend / Frontend；不要用 `down -v`、清目录或反复 Init 来解决问题。端口被占时查自己已开的终端，不杀不明进程。

## 每天开始：先同步，再做一个小任务

先在[GitHub任务入口](https://github.com/ruijin-bai/zhimou-gongbi/issues/new/choose)选择“两人协作任务”并认领，至少写：解决什么问题、负责人、精确文件范围、验收案例；指定另一人为复核人。可用本目录task-template.md起草。任务状态标签按进展选一个：`状态:待认领`、`状态:开发中`、`状态:待复核`或`状态:阻塞`；共享API/依赖或迁移另标`范围:共享接口`、`范围:数据库迁移`。标签由双方维护，不自动代表验收通过；实际验收后关闭Issue。两人确认没有抢同一文件再开工。

工作区必须干净；若 `git status` 显示改动，先完成当前任务或保存为自己的提交，不能 reset/clean 丢掉它们。然后：

```powershell
git status
git fetch origin --prune
git switch main
git pull --ff-only origin main
# 换成实际任务名，每个任务新分支
git switch -c codex/teammate-image-filter
```

你用 `codex/owner-主题`，队友用 `codex/teammate-主题`。共同分支不直接开发；每次 PR 明确 base=`main`，不要误选旧 main。

## 第一批怎么分工

建议**按页面/文件分工**，不要一开始你改后端、队友同时猜新接口。

- 你：选定优先级；负责跨模块流程、共用 API/模型/迁移、权限、P6/计量规则、集成验收和版本状态。
- 队友：先认领一个接口稳定、当前无人修改的独立页面或组件，只做错误提示、筛选、布局、手机体验等一个可验收问题。
- 两人都能提问题与写测试；谁写代码，另一人复核。你仍掌握合并与运行版本启用。

原目录的竞赛升级已由你暂停，已验收的源码与最新交融受理记录已对齐共享基线。后续任务从新项目认领；涉及 `frontend/src/components/effects/EffectStudiesPanel.tsx` 或 `frontend/tools/e2e/effect-record-queue.mjs` 时，先确认负责人和验收范围。App.tsx、api.ts、package文件、模型、迁移、STATUS 和根更新记录由你统筹。这个清单是启动时观察，认领时重新确认。

给 Codex 的任务可直接复制：

```text
在我的个人任务分支开发智眸工笔。先读 docs/collaboration/README.md、docs/collaboration/AGENTS.md 和竞赛接手入口，不重复规划。
本次问题：<具体问题>。
允许修改：<精确文件列表>；禁止修改：共享接口、迁移、STATUS、更新记录和其他人认领的文件。
验收案例：<正常/失败/保留行为>。
只使用隔离合成数据；交付实际 diff、测试命令和结果，页面行为须浏览器验证。未经我明确授权不推送、合并或部署。
```

## 改完：保存 → 上传个人分支 → 开 PR

按用户2026-10-04要求，每完成一项或一个明确阶段的更改，都必须先保存本地 Git commit，记录范围、验证结果和未完成条件，并回读提交哈希与工作区状态。只有未通过验证的保存点应明确标为 checkpoint/WIP，不宣称验收。Codex默认执行本地提交；下方 push、开PR和合并步骤仍须用户另行明确授权。发现 detached HEAD 先创建 codex/ 任务分支承载成果；只暂存已核对的具体文件，不混入其他任务或私有运行资料。

先看 diff，再验证：

```powershell
git diff --stat
git diff
pwsh -NoProfile -File tools/team/team.ps1 -Action Check
# 后端改动另跑本任务的隔离 pytest；里程碑才执行全量
# pwsh -NoProfile -File tools/team/team.ps1 -Action Check -FullBackend
```

Check 做私有路径检查、前端类型检查、完整构建（含单元/架构/产物检查）。默认**不跑后端全量**；页面行为仍需要实际浏览器案例。后端用新 `.venv`，指定 `DATABASE_URL=sqlite+aiosqlite:///:memory:`、`ZHIMOU_TEST_PG_DSN` 为空；只跑隔离测试，不跑 live_api 到业务服务。

只添加自己任务的文件，路径换成你的实际文件：

```powershell
git add -- "zhimou_gongbi/frontend/src/pages/你的页面.tsx" "本任务测试文件"
git diff --cached --stat
git diff --cached
git commit -m "feat: 说明这次解决的问题"
git push -u origin HEAD
```

不要直接复制示例文件名，不要 `git add .`。commit 是保存在本人电脑；push 是把这条分支上传到 GitHub，仍没有合入共同版本。

到 GitHub → Pull requests → New pull request：base 选 `main`，compare 选自己的任务分支。填写模板，附截图、实际测试结果，邀请对方 Review。若已安装 GitHub CLI，也可：

```powershell
gh pr create --base main --head codex/teammate-image-filter --title "具体问题与结果" --body-file docs/collaboration/pr-body.md
```

先把自己的完整描述另存为 pr-body.md 再执行；未创建文件不要直接运行示例。Codex 创建 PR 后还需附加到对应聊天，便于复核。

## 你怎么验收和合并

1. 看 Files changed：有没有越界、私有资料、规则/测试门槛被削弱。
2. 等所有必需 CI 通过；红的打开 Details，按错误定位返工，不取消门槛。
3. 在独立复核目录或个人干净工作区检出队友分支，实际跑一个有区分度的案例；UI 要在浏览器操作。
4. 需要返工就在 PR 评论具体文件、现象和预期；队友在同一分支提交、push，PR 会自动更新。
5. 通过后由另一人Approve、负责人确认独立验收，再点Merge（仓库只允许Create a merge commit，保留提交和任务关系；合并目的地是main，不自动部署）。当前服务器不强制批准/CI，须本人实际检查。仓库允许Update branch以合入main的新变更，并在合并后自动删除该任务分支；更新后重新核对CI和批准。自己的PR不能由自己Approve。有冲突先协调，由一人处理，不能整文件覆盖另一人的成果。
6. 双方按“每天开始”重新同步共同分支，下一任务再开新分支。不要在已合入的旧任务分支继续堆改动。

正在做的长任务需要取回共同分支更新时，先提交自己的进度，再 `git fetch origin`、`git merge origin/main`，处理冲突后重新验证；不使用 force push。涉及新接口先合接口 PR，再让依赖它的页面同步继续。

## 参考与未完成条件

[GitHub 官方邀请说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository)；[PR 使用说明](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests)；[私有分支保护条件](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)；[Node 原生 TypeScript](https://nodejs.org/api/typescript.html)。

此方案配置代码协作，不宣称真实试点、生产发布或队友电脑已验收。具体本地验收、外部待办和扫描限制以 acceptance-current.md 为准。
