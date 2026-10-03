# 运行回退边界

本轮没有数据库迁移或数据写入，回退只涉及app/ai/jiaorong_provider.py与启动帮助器的可选加载回执。私有运行目录保留rollback/provider、旧元数据及移除本次可选回执的启动帮助器；原业务资料/备份不进Git。

回退须先按当前processes-active/listeners-verified核对新后台PID、创建时间、命令与监听端口；仅停当前副本后台。恢复旧provider和兼容帮助器，再用当前副本相同私有环境启动，捕获新PID并核对健康/源码/数据保全。不能把旧processes/listeners直接覆盖成活动记录，也不能复用旧PID去终止进程。前端不需回退。

更新控制器是本轮单次动作，不能再次执行以重新启动实例；已有r33-backend-update目录及活动源码变化使它拒绝。不得为了回退恢复数据库或运行种子。实际回退未执行，只证明旧provider字节与原Git一致并保留帮助器/状态依据。
