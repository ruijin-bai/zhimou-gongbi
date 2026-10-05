# 智眸工笔云端体验

## 首次打开

1. 在 GitHub 仓库切换到 `claude/sharp-feynman-s7c30b`。
2. 点击 **Code → Codespaces → Create codespace**。首次构建、安装依赖和生成仿真数据需要等待；尚未结束时不要重复运行初始化。
3. 初始化成功后，前端 3000 端口会自动打开。若未打开，在底部 **PORTS** 找到“智眸工笔（电脑 / 手机）”，点击浏览器图标。
4. 登录页下方有"开发环境 · 点角色直接进入"，点"项目总经理"即进入领导工作台，无需输入密码。需要手输时，密码在编辑器打开的 `.runtime/codespaces/login.txt`。
5. 手机登录相同 GitHub 账号，打开 3000 端口的 HTTPS 地址并追加 `/mobile/`，点"LOT1现场工程师"体验现场快报。

端口保持默认 Private，仅本人访问。不需要公开仓库，也不要公开后端或数据库端口。浏览器相机和语音仍需设备支持及授权；HTTPS 不保证所有手机都支持浏览器语音识别。

## 建议体验顺序

| 入口 | 账号 | 体验内容 |
|---|---|---|
| 电脑首页 | `sim_leader` | LOT1/LOT2 概况、偏差依据、建议及跟进 |
| `/mobile/` | `sim_field1` | 输入“K3+200 今天路基填筑120方，18人，2台挖机”，确认任务与数量后提交 |
| 电脑审核台 | `sim_pm1` | 查看现场快报、独立批准，再核查实绩 |
| 电脑安全质量 | `sim_safety` | 仿真隐患、整改派发和复查 |
| 电脑周月报 | `sim_pm1` | 查看 2026-09-28 当周指标、溯源、发布和修订 |

演示账号共用密码和独立管理员密码都在 `login.txt`。本环境不是原先的 `Demo#2026` 默认密码。

角色快捷登录由 `start.sh` 设置 `DEV_QUICK_LOGIN=true` 开启，只对 `sim_` 开头、且只属于 `-SIM` 仿真项目的账号生效（管理员不在其内）。正式部署不设置该变量即默认关闭：接口返回 404，登录页不出现角色按钮。

## 再次打开与代码更新

Codespaces 停止后，在 GitHub Codespaces 列表打开原环境，会自动恢复数据库及前后端。重复打开不会重建演示数据。

手动恢复服务：在仓库根目录终端运行：

```bash
bash .devcontainer/start.sh
```

停止应用但保留数据：

```bash
bash .devcontainer/stop.sh
```

更新代码后，前端和后端源码修改自动重载；修改依赖或容器配置时，先停止服务。依赖更新执行 `bash .devcontainer/setup.sh`，然后执行 `bash .devcontainer/start.sh`；容器配置更新使用 **Codespaces: Rebuild Container**。仅在工作区干净时自行同步分支，不自动覆盖未提交改动。

## 数据与模型

PostgreSQL 15、上传照片、运行日志、虚拟环境和随机配置都位于仓库 `.runtime/codespaces/`，已被 `.gitignore` 排除。仅使用 `127.0.0.1:55435/zhimou_codespaces_race` 专用仿真库，脚本拒绝外部数据库或上传目录。初始化只在没有任何项目时生成数据；发现中断产生的部分项目时停止并保留现场，不删除、不重灌。没有自动重置入口。

演示沿用 SiteLoop 的固定仿真截点 **2026-10-03**，与真实莱基工程量、桩号和价格无关。初始化不调用真实模型，不复制真实库或本机密钥。未配置真实模型时，文字使用规则、安全照片使用明确标注的仿真标注；真实照片的 AI 识别需要另行配置模型。

停止 Codespaces 保留工作区；**删除 Codespaces 会删除其中的体验记录**。Codespaces 是按需启动的体验环境，不能当作持续在线的正式部署。

## 初始化失败

分别查看 `.runtime/codespaces/` 内的 `pip-install.log`、`npm-install.log`、`migration.log`、`simulation.log`、`postgres.log`、`backend.log`、`frontend.log`。修复依赖或网络问题后，重新执行 setup/start。若仿真中断已有项目，先保留日志交由维护人员检查，不运行删除数据库或删除目录命令。

配置校验与生命周期隔离测试可以在普通 Linux 环境运行：

```bash
python3 .devcontainer/verify.py
```

`.github/workflows/codespaces.yml` 另外构建实际 devcontainer，安装真实依赖、生成仿真数据，验证登录、项目可见范围、工作台和电脑/手机入口，并停止/重启确认配置保留。云端运行结果见 GitHub Actions 的 **Codespaces experience**，失败时不得视为容器验收通过。校验仍不等于手机真机或 GitHub 私有端口登录体验验收。
