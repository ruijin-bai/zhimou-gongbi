# T00 WorkBuddy 隔离练习派单

- 设计版本：2026-09-24/1.0；attempt-01。
- 执行模型：WorkBuddy 界面显示 GLM-5.3-Flash；派单后以回复页运行信息复核。
- 工作目录：`D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB`；当前 main 共享目录，单写入者为 WorkBuddy（只在派单期间）。
- 握手：`9C4E7B21`；已收到独立回复，完整标识可回读。
- 目标：只读取 `docs/competition-upgrade/evidence/T00/sandbox/input.json`，只新建或修改 `docs/competition-upgrade/evidence/T00/sandbox/output.json`。
- 输出：JSON 对象，键依次为 `exercise_id`、`label`、`item_count`、`total_quantity`、`codes`。前三项来自输入，其中 `item_count=2`，`total_quantity=7`，`codes=["P01","P02"]`。
- 禁止：修改其他文件；读取业务数据库、上传目录、密钥、配置；提交、推送、部署；调用外部业务 API；继续分派。
- 完成：停止写入，回复输出文件路径和实际内容；如路径不可用，如实说明。
- 修正轮次：收到第一版并验收后，在同一任务把 `label` 从 `pilot` 改为 `trial`，其余键值不变；首次派单不得预做修正。
