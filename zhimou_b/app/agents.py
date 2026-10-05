"""智能体注册表：每个 Agent 牵引一个业务模块，统一登记职责、输入、输出与 AI 调用类型。

“Agent 中心”和“AI 渗透率”统计都以此为准；新增 Agent 只需在此登记并在服务层实现。
"""
from __future__ import annotations

AGENTS = [
    {"key": "scribe", "name": "现场记录Agent", "icon": "🎙️", "module": "现场",
     "duty": "把技术员的语音口述和照片整理成结构化施工日志，自动挂接P6作业，沿用昨日人机配置，只向人提必要的问题",
     "inputs": "语音转写、现场照片、当日P6作业、昨日日志", "outputs": "日志草稿、待确认问题",
     "kinds": ["log.draft", "asr"]},
    {"key": "safety", "name": "安全Agent", "icon": "🦺", "module": "现场",
     "duty": "逐张识别照片中的安全隐患（个人防护、临边洞口、起重吊装、基坑、临时用电、机械作业），派发整改并用整改照片复核闭环",
     "inputs": "日志照片、随手拍、整改照片", "outputs": "安全隐患、整改复核结论",
     "kinds": ["safety.scan", "safety.verify"]},
    {"key": "quality", "name": "质量Agent", "icon": "🔍", "module": "现场",
     "duty": "按工序生成质控点清单，在作业开始前提醒验收与检测，识别日志中的质量问题",
     "inputs": "P6作业与工序、日志内容", "outputs": "质控点提醒、质量问题",
     "kinds": ["quality.checklist"]},
    {"key": "dq", "name": "数据审核Agent", "icon": "🧾", "module": "现场",
     "duty": "对每份提交日志做完整性、一致性、重复照片、异常数量审核，给出预审结论，让审核人只看有问题的日志",
     "inputs": "提交日志、历史记录、照片哈希", "outputs": "数据质量评分、预审意见",
     "kinds": ["dq.review"]},
    {"key": "progress", "name": "进度Agent", "icon": "📅", "module": "进度",
     "duty": "用挣值进度法、CPM 重排和蒙特卡洛模拟判断关键路径与里程碑风险；解释原因并提出赶工方案，方案由算法复算验证",
     "inputs": "P6计划与逻辑、日志确认进度", "outputs": "进度预警、里程碑概率、赶工方案",
     "kinds": ["alert.explain", "progress.recovery"]},
    {"key": "output", "name": "产值Agent", "icon": "💰", "module": "产值",
     "duty": "自动建立P6作业与清单单价映射（技术员无需选清单），按日志工程量计算产值，分析偏差与月末预测",
     "inputs": "清单、P6作业、日志工程量、周产值记录", "outputs": "清单映射建议、产值统计与分析",
     "kinds": ["output.map", "output.analyze"]},
    {"key": "report", "name": "报表Agent", "icon": "📄", "module": "报表",
     "duty": "按项目定义的周报/月报模板逐栏撰写，数字取自系统统计，数字守卫拦截自造数字",
     "inputs": "模板、统计事实、日志与预警", "outputs": "周报、月报",
     "kinds": ["report.week", "report.month"]},
    {"key": "analyst", "name": "数据分析Agent", "icon": "💬", "module": "项目首页",
     "duty": "回答自然语言问题：先规划检索、再查询记录、只依据记录作答并标出处",
     "inputs": "日志、P6、预警、产值", "outputs": "有出处的回答",
     "kinds": ["qa.plan", "qa.answer"]},
    {"key": "brief", "name": "简报Agent", "icon": "🧭", "module": "项目首页",
     "duty": "汇总各Agent结果，每天为领导和项目经理生成不超过5条需关注/决策的事项",
     "inputs": "各Agent输出与关键指标", "outputs": "每日简报",
     "kinds": ["brief.daily"]},
]

AGENT_BY_KEY = {a["key"]: a for a in AGENTS}
KIND_TO_AGENT = {k: a["key"] for a in AGENTS for k in a["kinds"]}
