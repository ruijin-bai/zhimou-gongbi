# 复现边界

所有输入、账号及PNG均合成。真实 app.main 生命周期、PostgreSQL、业务HTTP、UI登录和供应商adapter均运行；adapter调用只允许自有loopback协议接收器，不能当作真实模型效果。

把本目录六个helper复制到仓库忽略目录`.runtime`，使用backend的`venv/Scripts/python.exe -X utf8 .runtime/run_joint_report_real_http.py`。既有backend/tools/mainline_pg_acceptance.py提供新随机DB、禁dotenv及容器身份/清理守卫，禁止改成业务目标。每次创建全新run；原图变更只操作新run中的合成PNG。原库/8001不在此工具范围。

首三次UI失败保持：并发预览下CDP响应体取证有歧义，修为真正Blob窗口和鉴权GET的双字节SHA校验；建议按钮没有限定对应finding，修为指定AI标题且按钮唯一；报告采纳网络断言等待具体请求而非已满足的networkidle。另保留后台已就绪但177路由目录读取5秒超时的一次预检，工具目录读取改30秒，业务门槛不变。产品源码未修改；既有已有效果和CLI验收沿用。
