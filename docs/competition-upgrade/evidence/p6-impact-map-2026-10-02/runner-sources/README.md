# 复验范围

将三份helper复制到仓库忽略目录`.runtime`。从仓库根运行`node .runtime/r13_build.mjs`，它执行可达性、98单测、类型检查和原配置双入口构建；dotenv关闭、代理显式指向9避免原后台探测，产物只写核定的`.runtime/r13-impact-map-ui/dist`。

再运行`node .runtime/r13_preview.mjs`，使用系统分配的独立环回端口，无API代理。把输出origin设为测试进程的`P6_RISK_UI_BASE`，在frontend目录运行`node tools/e2e/p6-impact-map.mjs`。所有业务接口显式合成拦截，其他外部请求拒绝。最后仅终止自有preview辅助进程。r13_vite仅为保留首轮开发预览失败来源，当前验收使用preview构建版。

此复验不读取真实业务库、原图、dotenv或原后台，不调用真实模型/通知，不证明官方准确率、工程事实或效益。旧运行授权不能由这些脚本获得。
