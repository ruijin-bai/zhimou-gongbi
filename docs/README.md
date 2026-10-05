# 智眸工笔文档入口

更新：2026-10-05。只维护当前基线；先查本页，再按任务阅读对应文档。

| 要做的事 | 入口 |
|---|---|
| 查阅产品升级范围、领域契约与验收定义 | [升级文档入口](upgrade/00-review.md)；实际授权与执行状态见 [CURRENT](CURRENT.md) / [STATUS](competition-upgrade/STATUS.json) |
| 核对版本、完成范围和剩余条件 | [当前基线](CURRENT.md) |
| 两人开发、安装、启动、提交 PR | [协作指南](collaboration/README.md) |
| 理解产品角色和业务流程 | [产品说明](PRD.md) |
| 找代码与模块边界 | [架构说明](ARCHITECTURE.md) |
| 维护业务不变量 | [顶层设计](competition-upgrade/01-顶层设计.md)、[P6与计量决策](competition-upgrade/11-P6主线与计量融合决策.md)、[领域契约](competition-upgrade/domain-contracts.md) |
| 查看当前技术验收及实际失败 | [验收索引](ACCEPTANCE.md) |
| 使用本机独立副本 | [运行入口](RUNTIME.md) |
| 部署新环境、备份、升级和恢复 | [部署手册](部署手册.md) |
| 开发手机采集或执行走查 | [手机采集](MOBILE_CAPTURE.md)、[走查规则](走查脚本安全规范.md) |
| 恢复开发任务 | [接手入口](competition-upgrade/00-接手入口.md)、[当前状态](competition-upgrade/STATUS.json) |
| 查文档清理范围和找回旧材料 | [清理说明](CLEANUP.md) |

当前状态只写入 `competition-upgrade/STATUS.json`，版本与限制只写入 `CURRENT.md`，协作步骤只维护 `collaboration/README.md`。根目录 `更新记录.md` 是既有变更历史，不重复抄写。
