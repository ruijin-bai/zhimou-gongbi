# 受控集成复跑

四份源文件是此次实际执行的负责人脚本原始字节，只使用唯一自有容器/运行根和合成账户/PNG。它们不包含原业务备份工具、原业务资料或真实凭据。

从仓库根把这四份文件复制到自己的`.runtime/`（先确认不存在同名新修改，不覆盖已有工作），执行`zhimou_gongbi/backend/venv/Scripts/python.exe -X utf8 .runtime/run_decision_real_http.py`。需要现有依赖和本机已经存在的postgres:15-alpine镜像。它创建新loopback端口，所有App生命周期/fixture均先校验自有目标；不使用8001、原.env或产品seed，不调用真实模型/外部通知。测试通过或失败都会保留唯一目录，并按ID/名称只移除自己的容器及终止自己的子进程。

普通图片上传接口会把新增影像记为采集；本跑次所有账户、数量、图片和目标仍是合成验收资料，不能作为实际施工试点。当前证据只有测试源和汇总，不包含integration-fixture.json中的合成登录凭据输出。
