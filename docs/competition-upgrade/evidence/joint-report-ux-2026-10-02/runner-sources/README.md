# R08复现边界

仅合成账号、PNG与历史账本。六个helper复制到忽略目录.runtime，用backend/venv/Scripts/python.exe -X utf8 .runtime/run_joint_report_ux_real_http.py。依赖已有backend/tools/mainline_pg_acceptance.py的目标/容器守卫。每次新建自有046 PostgreSQL、实际App生命周期与独立端口。

业务API无模拟，所有业务写由UI产生，程序回读仅GET。根控制器先将本次受控loopback接收器切http_error，再恢复valid，最后只替换本次合成原图；不能改为原业务目标。所有源码运行前后摘要一致，原R07脚本/证据未改。受控协议响应不代表真实模型能力或准确率，原业务库/8001不属于范围。
