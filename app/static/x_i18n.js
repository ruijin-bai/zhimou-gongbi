// 属地员工（港湾现场技术员）英文界面：账号 lang=en 时，把界面固定文字换成英文。
// 只换界面用语（按钮、标题、提示、状态）；项目数据（作业名称、日志正文、单位名称等）保持原文。
// 做法：观察 DOM 变化，对文字节点与 placeholder/title/aria-label 按词典整句替换，再按规则替换带数字的句式。
(function () {
  const EN = {
    "部位":"Location", "工序":"Operation", "内容":"Description", "P6作业":"P6 activity", "今日完成量":"Daily quantity",
    "单位":"Unit", "累计%":"Cumulative %", "备注":"Remarks", "添加":"Add", "移除":"Remove", "核定":"Approved", "自报":"Reported",
    "修改日志":"Edit daily log", "修改尚未保存":"Changes not saved", "编辑中":"Editing", "完成修改":"Save changes",
    "（未挂接）":"(Not linked)", "已移除一行":"Row removed", "撤销":"Undo", "只填数字，不含单位":"Enter a number without a unit",
    "工种":"Trade", "人数":"Headcount", "台数":"Equipment count", "数量":"Quantity", "重新汇总":"Summarize again",
    "本周日报、补充说明或 P6 计划已变化，请重新汇总后逐项核对":"Sources changed. Summarize the week again and check each item.",
    "账号或项目已切换，暂存记录请用原账号补传":"Account or project changed. Return to the original account to upload.",
    "账号或项目已切换，请刷新后核对。暂存内容保留给原账号。":"Account or project changed. Refresh this page. Pending entries stay with the original account.",
    "请选择作业并填写数量和单位":"Choose an activity and enter the quantity and unit", "人工填写":"Entered manually",
    "待上传":"Pending upload", "立即重试":"Retry now", "离线模式：":"Offline", "记录会先存在本机，联网后自动上传":"Saved here until you reconnect",
    "信号不好，没连上服务器。网络恢复后点“重试”。":"Cannot reach the server. Retry when connected.",
    "照片内容待核实（离线模拟草稿）":"Verify photo contents (simulated draft)", "下周计划":"Next week",
    "计划":"Plan", "没有网络，显示本机暂存内容":"Offline. Showing entries saved on this device.",
    "工程量须为非负有限数字":"Enter a valid quantity of zero or more", "未取得定位":"No location",
    "等待网络":"Waiting for connection", "等待上传":"Waiting to upload", "网络不通":"Offline", "重新登录":"Sign in again",
    "已全部上传":"All uploads complete", "已上传，转写中":"Uploaded · Transcribing", "上传失败":"Upload failed",
    "等待重试":"Waiting to retry", "已暂存，等待重试":"Saved on device · Waiting to retry", "请重新登录后上传":"Sign in again to upload",
    "重新识别":"Retry scan", "重新识别中":"Scanning again", "稍后再说":"Later", "原声":"Audio", "回放原声":"Play recording",
    "识别超时：等了约 6 分钟仍没有结果，照片已保存；可以重新识别，也会在“待我处理”里提示":"No scan result after 6 minutes. Photo saved. Retry now or check your tasks later.",
    "实际完成了哪项作业？请补数量和单位，不确定可留空。":"Which activity did you complete? Enter the quantity and unit, or leave them blank if unsure.",
    "补录工程量":"Add quantity", "请核对原声与转写":"Check the recording against the transcript",
    "请核对数量、单位和作业归属。":"Check the quantity, unit and activity.", "照片内容待核实":"Photo pending verification",
    "改量依据":"Reason for change", "请说明改量依据":"Explain the change", "改量依据，如实测扣除重复量":"Reason, e.g. duplicate quantities removed",
    "原单已更新，请刷新后再起草":"This record changed. Refresh it before drafting again.",
    "未发现明显隐患（离线模拟识别，仅供演示）":"No obvious hazards flagged (offline simulation only)",
    "现场施工（离线模拟草稿）":"Site work (simulated draft)", "次日计划":"Next day", "可选答，不影响提交":"Optional. You can still submit.",
    "AI 汇总来自每日日志，点开“依据”可看是哪几天哪条记录。选“无法判断”或“不采纳”的作业不提交数量，不会补零。":"Open Sources to check daily logs. Unsure and Reject both omit the quantity. Neither counts as zero.",
    "AI 汇总的本周工程量":"AI suggestion", "依据（哪几天哪条）":"Daily records", "人工决定":"Your decision", "已修改":"Revised",
    "不采纳":"Reject", "无法判断":"Unsure", "候选·待确认":"To review", "AI 未给出":"No estimate",
    "修改后的值":"Revised quantity", "请填写修改后的值":"Enter a revised quantity", "请填写不小于 0 的数字":"Enter zero or a positive number",
    "人员投入（日均）":"Daily average workforce", "机械投入（日均）":"Daily average equipment",
    "已退回":"Returned", "待处理":"Open", "收发文":"Letters", "项目资料":"Files", "收起":"Collapse",
    "仅填累计%":"Cumulative % only", "仅作核对，不重复计入":"For reference only. Not counted twice.",
    "周确认内容":"Weekly details", "补充说明（可选）：漏记或需更正内容":"Omissions or corrections (optional)",
    "退回补正":"Revision needed", "核改工程量":"Check quantities", "补充说明":"Add a note", "重新提交":"Resubmit",
    "请核对原记录后重新提交":"Check the original entry and resubmit.",
    "已退回，原数量（不计入）":"Previous quantities (excluded)", "已计入统计的工程量":"Quantities counted",
    "复核通过":"Approved", "工程主管已复核通过":"Approved by the engineering supervisor",
    "已退回，请查看复核意见":"Returned. Read the reviewer’s comments.",
    "暂时无法更新复核状态。":"Review status unavailable.", "暂时无法更新复核状态":"Review status unavailable",
    "两图同步缩放":"Linked zoom", "滑动对照":"Slide to compare", "左右对照":"Side by side",
    "未填摘要，查看记录":"No summary. View log", "已退回，查看意见":"Returned. View feedback",
    "本周已确认：每日日志一并提交，进度计划随之更新":"Week confirmed. Daily logs submitted and progress updated.",
    "已提交，进度计划随之更新，审核智能体预审中":"Submitted. Progress updated. AI review in progress.",
    "日志预览":"Log preview", "修改":"Edit", "口述":"Spoken note", "确认提交":"Confirm and submit", "提交中":"Submitting…",
    "关闭原图":"Close photo", "查看原图":"View photo", "整改前后对照":"Before and after", "整改前":"Before", "整改后":"After",
    "放大":"Zoom in", "缩小":"Zoom out", "还原":"Reset", "两图同步缩放，拍摄角度可能不同":"Linked zoom. Camera angles may differ.",
    "放大对照整改前后":"Compare before and after", "办理记录":"Activity history", "去执行":"Open task", "处理说明":"Action taken",
    "仿真": "Sim", "说一句": "Voice note", "现在没有待办": "No open tasks",
    "当前没有需要你办理的事项。": "You're all caught up.", "其他记录方式": "Other entry methods",
    "核对来源与补充": "Review sources", "本周记录": "This week", "核对本周工程量": "Check weekly quantities",
    "离线模拟模型：草稿不代表真实识别能力": "Simulated draft. Not a live AI result.",
    "天": "days", "手动填写": "Manual entry", "返回随手记": "Back to notes",
    "写下部位和工作量，如 3 号墩绑扎钢筋 2 吨": "Location and quantity, e.g. 2 t of rebar at Pier 3",
    "录音转文字": "Transcribe audio", "先保存录音": "Save audio", "再点一下结束": "Tap to stop",
    "删除这条记录": "Delete this note", "本周已提交，新记录留待下次确认": "Submitted. Review late notes next week.",
    "已保留手改或导入内容": "Edits and imports kept", "已整理，核对后随本周提交": "Review before weekly submission",
    "每天 20:00 自动整理": "Drafted daily at 20:00", "按今天的记录生成草稿": "Draft from today’s notes",
    "查看日志": "View log", "核对日志": "Check log", "日报导入结果": "Imported log", "AI 整理结果": "AI draft",
    "保存并去周确认": "Save & review week", "去本周确认": "Review week", "未挂接 P6": "Not linked to P6",
    "数量待核": "Check quantity", "未提取到工程量，请检查记录": "No quantities found. Check your notes.",
    "现场记录": "Field notes", "① 现场记录": "① Field notes", "文字": "Typed text", "录音转写": "Audio transcript",
    "来源待核": "Source unverified", "文字、照片": "Typed text and photos", "录音转写、照片": "Transcript and photos",
    "文字、录音转写": "Typed text and transcript", "文字、录音转写、照片": "Typed text, transcript and photos",
    "补充记录或照片": "Add notes or photos", "补充记录、照片或重新生成": "Edit notes, add photos or regenerate",
    "查看现场原图": "Open original photo", "导入说明": "Import notes", "整理依据": "Source", "查看现场照片": "Site photos",
    "补充口述、照片或重新生成": "Edit notes, add photos or regenerate", "收起原始记录": "Hide source",
    "补充本周遗漏或更正": "Add notes or corrections", "收起补充说明": "Hide notes", "已交工程主管复核": "Sent for engineering review",
    "回到随手记": "Back to notes",
    // 外壳与导航
    "智眸·工笔": "ZhiMou·GongBi", "施工现场 AI 助手": "Site AI Assistant", "随手记": "Quick Notes", "随手记与待办": "Notes & Tasks",
    "随手记 · 待办 · 报表": "Notes · Tasks · Reports", "随手记 · 待办": "Notes · Tasks", "报表": "Reports", "智眸现场": "Site", "现场圈": "Site Feed",
    "消息": "Messages", "我的": "Me", "属地员工": "Local Staff", "中国港湾（属地员工）": "CHEC (Local Staff)", "· 中国港湾（属地员工）": "· CHEC (Local Staff)",
    "技术员": "Technician", "安全员": "Safety Officer", "工程主管": "Engineering Supervisor", "安全主管": "Safety Supervisor", "项目经理": "Project Manager",
    "离线模拟模型": "Offline simulation model", "修改密码": "Change password", "退出登录": "Sign out", "中国港湾 CHEC": "CHINA HARBOUR CHEC",
    "包容 诚信 创新 奉献": "Inclusion · Integrity · Innovation · Dedication", "收起侧栏": "Collapse sidebar", "随手记与待办 · 报表": "Notes & Tasks · Reports",
    "这一页做什么": "What is this page for", "交融大模型 已连接": "Jiaorong LLM connected", "交融大模型 未就绪": "Jiaorong LLM not ready",
    "尼日利亚拉各斯第七轴线公路（莱基疏港路）项目LOT1": "7th Axial Road (Lekki Deep Sea Port Access Road) Project LOT1",
    "找功能": "Find", "查找本岗位功能": "Find a task", "输入功能或业务名称": "Search tasks",
    "未提交，当前标签页已暂存": "Draft saved in this tab", "未提交": "Not sent", "清空": "Clear", "记下": "Save", "保存中": "Saving",
    "随手记内容": "Site note", "说或写下部位、工作量和问题": "Location, work done, issues",
    "还没有记录。试着说“3 号墩绑扎钢筋 2 吨，下午因雨停工”。": "Example: Fixed 2 t of rebar at Pier 3. Rain stopped work after lunch.",
    "搜索日志概述": "Search log summaries", "日志月份": "Month", "记录类型": "Type", "全部类型": "All types", "查找": "Search",
    "全部标为已读": "Mark all as read", "周进度确认": "Weekly progress",
    // 首页：随手记
    "说一句、拍一张，AI 帮你整理成日志": "Say it or snap it — AI turns it into your daily log",
    "AI 只整理你说的和拍的，日志与进度由你确认后才提交。": "AI only organizes what you say and photograph; logs and progress are submitted after you confirm.",
    "记录现场事实": "Record site facts", "拍一张": "Take a photo", "自动加水印": "Auto watermark", "语音": "Voice", "记": "Save",
    "今日记录": "Today's notes", "待我处理": "My tasks", "已超期": "Overdue", "我今天的记录": "My notes today",
    "今天还没有随手记。上面说一句、拍一张就行，不用填任何结构。": "No notes yet today. Just say a sentence or take a photo above — no forms to fill.",
    "打字，或点右侧话筒说一句": "Type, or tap the mic to speak", "点一下开始说，说完再点一下就记下了": "Tap to start speaking, tap again to save",
    "只看已超期的事项": "Show overdue only", "搜索事项": "Search tasks", "搜索待办": "Search tasks",
    "全部": "All", "进度": "Progress", "质量": "Quality", "安全": "Safety", "其他": "Other", "报表 ": "Reports",
    "应开未开": "Start overdue", "临近缺项": "Missing items soon", "看放行条件": "View start conditions", "更多": "More",
    "按紧迫度列出前几项": "Top items by urgency", "查看全部": "View all", "本周进度确认": "Weekly progress confirmation", "草稿": "Draft",
    "一": "Mon", "二": "Tue", "三": "Wed", "四": "Thu", "五": "Fri", "六": "Sat", "日": "Sun",
    "今日施工日志": "Today's daily log", "待整理": "To be organized", "每晚 20:00 统一整理，也可点“立即整理”": "Organized every evening at 20:00, or tap “Organize now”",
    "立即整理": "Organize now", "已用 Excel 写了日报": "Already wrote an Excel daily report", "导入生产日报 .xlsx，逐行核对后生成当天日志草稿": "Import the .xlsx daily report, check each row, then generate today's log draft",
    "导入": "Import", "已记下": "Saved", "已记下，待上传": "Saved, waiting to upload", "转写中": "Transcribing", "转写失败": "Transcription failed",
    "正在上传": "Uploading", "已收到": "Received", "删除": "Delete", "取消": "Cancel", "确定": "OK", "保存": "Save", "提交": "Submit", "关闭": "Close",
    "重试": "Retry", "放弃": "Discard", "编辑": "Edit", "返回": "Back", "完成": "Done", "下一步": "Next", "确认": "Confirm", "是": "Yes", "不是": "No",
    "加载中…": "Loading…", "加载失败": "Failed to load", "暂无": "None", "无": "None", "未取得定位": "Location not available",
    // 报表：日志、周确认
    "日报": "Daily", "周报": "Weekly", "我的日志": "My logs", "查看 AI 整理的日志和审核状态": "View AI-organized logs and review status",
    "待审核": "Pending review", "退回": "Returned", "已通过": "Approved", "已提交": "Submitted", "全部日志": "All logs",
    "本人日志与周确认，按周归组": "My logs and weekly confirmations, grouped by week", "日期": "Date", "概述": "Summary", "照片": "Photos",
    "需确认": "To confirm", "用时": "Time", "修改率": "Edit ratio", "状态": "Status", "待汇总": "Not summarized",
    "手工对照计时（成效测量用）": "Manual comparison timing (for benefit measurement)", "报表类型": "Report type",
    "核对本周完成量，提交后更新进度计划": "Check this week's quantities; progress plan updates after you submit",
    "AI 汇总来自每日日志，数量以你逐项核对为准；提交后由项目部核定。": "The AI summary comes from daily logs; quantities follow your item-by-item check and are verified by the project team after submission.",
    "汇总": "Summarize", "核对": "Check", "项目部核定": "Project verification", "离线模拟模型：草稿不代表真实识别能力": "Offline simulation model: drafts do not reflect real recognition",
    "本周记录": "This week's notes", "周一": "Mon", "周二": "Tue", "周三": "Wed", "周四": "Thu", "周五": "Fri", "周六": "Sat", "周日": "Sun",
    "无记录": "No record", "本周还没有记录": "No notes this week",
    "本周还没有记录，先去随手记说一句，AI 会把每天的记录整理进周确认": "No notes this week yet. Add a quick note first; AI will organize each day into the weekly confirmation.",
    "去随手记": "Go to notes", "AI 汇总本周": "AI summarize this week", "流程：汇总，核对，提交，项目部核定": "Steps: summarize, check, submit, project verification",
    "点击开始录音": "Tap to start recording", "补充说明（可选）：漏记或需更正内容": "Additional notes (optional): anything missed or to correct",
    "施工日志": "Daily log", "周确认": "Weekly confirmation", "施工内容": "Work done", "人员": "Labour", "机械": "Equipment", "天气": "Weather",
    "问题": "Issues", "明日计划": "Tomorrow's plan", "工程量": "Quantities", "重新生成": "Regenerate", "口述记录": "Spoken notes", "现场拍照": "Site photos",
    "可选": "optional", "拍照": "Take photo", "由随手记自动整理，随本周确认一并提交。去本周确认 →": "Organized automatically from notes and submitted with this week's confirmation. Go to weekly confirmation →",
    // 日志页、拍照、提示
    "① 口述记录": "① Spoken notes", "② 现场拍照": "② Site photos", "③ 生成日志": "③ Generate log", "③ 重新生成": "③ Regenerate", "查看": "View",
    "说明施工内容、完成量、问题与次日计划；人员机械与昨日相同可省略。": "Describe work done, quantities, issues and tomorrow's plan; labour and equipment may be omitted if unchanged from yesterday.",
    "照片用于形象进度与安全识别": "Photos are used as progress evidence and for safety checks",
    "例：3号墩承台钢筋绑扎完成六成，钢筋工12人；钢筋缺口8吨；明日继续绑扎、支模。": "e.g. Pier 3 pile cap rebar 60% tied, 12 steel fixers; 8 t rebar short; continue tying and formwork tomorrow.",
    "工作地点（必填）": "Location (required)", "工作内容（必填）": "Work content (required)", "如 CH10+950 / 3#墩": "e.g. CH10+950 / Pier 3",
    "如 轨道梁基础开挖换填": "e.g. Foundation excavation and replacement", "边拍边说": "Talk while shooting", "停止录音": "Stop recording",
    "听": "Play", "停": "Stop", "重新识别": "Re-run recognition", "提交中…": "Submitting…", "定位中": "Locating", "不对？": "Wrong?",
    "已收到": "Received", "识别中": "Recognizing", "已保存": "Saved", "已记录": "Recorded", "已更新": "Updated", "已补上": "Added",
    "已重新整理": "Re-organized", "已重新转写": "Re-transcribed", "链接已复制": "Link copied", "已标为误报": "Marked as false alarm",
    "已回答，正在更新日志": "Answered, updating the log", "已沿用昨日人员机械": "Yesterday's labour and equipment reused",
    "已改作随手拍，上传后 AI 识别隐患": "Changed to a hazard photo; AI will check it after upload",
    "已暂存，联网后自动提交复核": "Saved on device; will submit for review when online", "无信号，已暂存，联网后自动上传": "No signal — saved on device, uploads when online",
    "无信号，照片已暂存，联网后自动上传": "No signal — photo saved on device, uploads when online",
    "未配置语音识别模型，请使用输入法语音": "Speech recognition is not configured; please use your keyboard's voice input",
    "点一个作业、填个数量，或说一句": "Pick an activity and enter a quantity, or say a sentence", "照片无法处理，请重拍": "The photo could not be processed, please retake",
    "请横屏拍摄：竖拍照片已丢弃": "Please shoot in landscape: the portrait photo was discarded", "须现场拍照，不接受相册或旧照片": "Photos must be taken on site; gallery or old photos are not accepted",
    "识别暂不可用，照片已保存，可由安全员重新识别": "Recognition is unavailable now; the photo is saved and can be re-checked by the safety officer",
    "打字记下后，这条录音会自动删掉": "After you type it, this recording will be removed automatically",
    "这台手机播放不了这段录音，录音已保存，上传后可再听": "This phone cannot play the recording; it is saved and can be played after upload",
    "这天的记录已确认，之后记的内容不改动已确认的数量，会列入下次周确认的“迟到记录”": "This day is already confirmed; new notes will not change confirmed quantities and will appear under “late notes” in the next weekly confirmation",
    "重录会替换刚才那段语音，继续？": "Re-recording will replace the previous voice note. Continue?", "请稍后再试": "Please try again later", "请重试": "Please retry",
    "现场": "Site", "未授权": "Not authorized", "无法定位（需 HTTPS）": "Location unavailable (HTTPS required)",
    "由随手记自动整理，随本周确认一并提交。去本周确认 →": "Organized from notes; submitted with this week's confirmation. Go to weekly confirmation →",
    "归类": "Classify", "还没整理": "Not organized yet", "当前步骤": "Current step", "有记录": "Has notes", "刚刚": "just now",
    "已超期": "Overdue", "迟到记录": "Late notes", "本周补充说明": "Additional notes this week",
    // 现场圈、消息
    "作业":"Activity", "本单位":"My team", "关联动态":"Linked post", "查看全部动态":"All posts",
    "未读":"Unread", "上一页":"Previous", "下一页":"Next", "看通知原文":"Read notice", "返回消息":"Back to messages",
    "查看结果":"View result", "当前已核定":"Approved", "已重报，待核定":"Resubmitted for review", "已处理":"Handled", "已解除":"Cleared",
    "更早的消息":"Older messages", "查看动态":"View post", "回复":"Reply", "发送":"Send", "提问":"Ask",
    "AI 点评":"AI review", "请选择有效的照片":"Choose a valid photo", "查看补图":"View photo",
    "照片说明":"Photo caption", "补图":"Add photo", "移除补图":"Remove photo", "补图随原帖共享，不作计量或整改凭证":"Shared with this post. For discussion only.",
    "请输入补图说明":"Add a caption", "输入评论":"Write a comment", "输入评论，@工笔 可提问":"Write a comment or ask @工笔",
    "输入评论，@工笔 本条… 可追问原帖":"Comment, or start with @工笔 本条 to ask about this post", "原单派发":"Assign linked issue", "仅依据本动态可见内容回答":"Based on content visible in this post only",
    "向工笔提问":"Ask @工笔", "刚刚":"Just now", "全部评论":"All comments", "@同事":"@Colleague",
    "当前评论还没发出，放弃并切换动态？":"Discard this unsent comment and switch posts?",
    "放弃还没发出的评论？":"Discard this unsent comment?",
    "现场发布自动汇集，可点赞评论": "Site posts gathered automatically; like and comment", "讨论组": "Groups", "我发的": "My posts", "收藏": "Bookmark",
    "私信": "Direct messages", "刷新": "Refresh", "全文": "Full text", "赞": "Like", "评论": "Comment", "转发": "Share", "阅读": "Read",
    "智能体接力 ▾": "Agent relay ▾", "加载更早动态": "Load earlier posts", "AI精选": "AI picks", "关注": "Following",
    "预警、派单、催办的通知都在这里": "Alerts, assignments and reminders appear here", "按日期分组，新消息在前": "Grouped by date, newest first",
    "全部已读": "Mark all read", "没有消息。预警、派单和催办的通知会出现在这里。": "No messages. Alerts, assignments and reminders will appear here.",
    "回到首页": "Back to home", "今天": "Today", "昨天": "Yesterday",
    // 事项与整改
    "整改": "Rectification", "隐患": "Hazard", "质控": "QC", "待整改": "To rectify", "待复核": "Pending review", "已闭环": "Closed",
    "拍整改照片": "Take rectification photo", "提交整改": "Submit rectification", "期限": "Due", "责任人": "Assignee", "部位": "Location",
    "工作地点": "Location", "工作内容": "Work content", "拍摄时间": "Time taken",
  };
  // 词组片段（用于句中替换）
  const PART = [
    ["前道工序已完成并验收", "preceding work completed and accepted"], ["开工前质控点已完成", "pre-start QC points completed"],
    ["（关键线路）", " (critical path)"], ["相机不可用：", "Camera unavailable: "], ["无法使用麦克风：", "Microphone unavailable: "],
    ["照片上传失败：", "Photo upload failed: "], ["本机存储不足，", "Not enough storage on this device, "], ["重新识别没有开始：", "Recognition did not restart: "], ["关键线路", "critical path"], ["中国港湾（属地员工）", "CHEC (Local Staff)"],
  ];
  const part = (s) => PART.reduce((t, [a, b]) => t.split(a).join(b), s);
  const RULES = [
    [/^已取最近 (\d+) 条$/, "Latest $1 messages"],
    [/^未读 (\d+) 条 · 按日期分组，新消息在前$/, "$1 unread · Newest first"],
    [/^(\d+) 条$/, "$1 items"],
    [/^(\d\d-\d\d) 起一周进度确认被退回$/, "Weekly progress returned · Week of $1"],
    [/^(\d{4}-\d\d-\d\d) 施工日志被退回$/, "Daily log returned · $1"],
    [/^(.+?)（[^（）]+）退回：([\s\S]*)。改好后重新提交。$/, "Returned by $1. Revise and resubmit. Feedback — $2"],
    [/^(.+?)（[^（）]+）退回：([\s\S]*)$/, "Earlier feedback from $1 — $2"],
    [/^回复 (.+)$/, "Reply to $1"],
    [/^(.+) 评论了你的现场动态$/, "$1 commented on your post"],
    [/^(.+) 回复了你的评论$/, "$1 replied to your comment"],
    [/^(.+) · 本单位 · 全部工点$/, "$1 · My team · All locations"],
    [/^(.+) · 本单位 · (.+)$/, "$1 · My team · $2"],
    [/^(.+) · 全部工点$/, "$1 · All locations"],
    [/^查看全部 (\d+) 条评论$/, "View all $1 comments"],
    [/^全部评论 · (\d+) 条$/, "All comments · $1"],
    [/^（离线模拟）本周记录 (\d+) 天$/, "Simulated summary · $1 day(s) recorded"],
    [/^无网络，待上传 (\d+) 条$/, "Offline · $1 pending"],
    [/^待上传 (\d+) 条$/, "$1 pending"],
    [/^上传失败 (\d+) 条$/, "$1 failed to upload"],
    [/^待上传 (\d+) 条，(\d+) 条失败$/, "$1 pending · $2 failed"],
    [/^上传中 1 条，另 (\d+) 条待上传$/, "Uploading 1 · $1 waiting"],
    [/^上传中 (\d+) 条$/, "Uploading $1"],
    [/^已收到 (\d+) 张，识别中(?: · 已等 (\d+) 秒)?$/, (_, n, s) => "Received " + n + " photo(s) · Scanning" + (s ? " · " + s + " s" : "")],
    [/^重新识别中 · 已等 (\d+) 秒$/, "Scanning again · $1 s"],
    [/^识别失败：(\d+) 张没有识别出结果，照片已保存，可以重新识别$/, "Scan failed for $1 photo(s). Photos saved. Retry the scan."],
    [/^登录已过期，(\d+) 条待上传$/, "Session expired · $1 pending"],
    [/^待确认疑问 (\d+) 项$/, "$1 open questions"],
    [/^修改为 (.+)$/, "Revised to $1"],
    [/^已决定 (\d+)\/(\d+) 项$/, "Reviewed $1/$2"],
    [/^依据 (\d+) 条 ([▾▴▲▼])$/, "Sources ($1) $2"],
    [/^无存疑项一键确认（(\d+)）$/, "Confirm unflagged ($1)"],
    [/^AI 有 (\d+) 个问题等你确认$/, "Questions from AI ($1)"],
    [/^(.*) 的人工决定$/, "Decision for $1"], [/^(.*) 修改后的值$/, "Revised quantity for $1"],
    [/^修改为 (.+)$/, "Revised to $1"],
    [/^(\d+(?:\.\d+)?)\s*立方米$/,"$1 m³"], [/^(\d+(?:\.\d+)?)\s*平方米$/,"$1 m²"],
    [/^· 项目部退回：([\s\S]*)$/, "· Returned for revision — $1"],
    [/^审核退回：([\s\S]*)$/, "Returned for revision — $1"],
    [/^(\d{4}-\d\d-\d\d)\s*·\s*草稿$/, "$1 · Draft"],
    [/^用时 (\d+)分(\d+)秒$/, "Elapsed $1m $2s"],
    [/^· 还有 (\d+) 项作业未决定$/, "· $1 activities pending"],
    [/^已超期 (\d+) 项$/, "$1 overdue"], [/^(\d+) 项$/, "$1 items"], [/^今日到期 (\d+)$/, "Due today $1"], [/^紧急待办 (\d+)$/, "Urgent $1"],
    [/^已超期 (\d{4}-\d\d-\d\d)$/, "Overdue $1"], [/^期限 (\d{4}-\d\d-\d\d)$/, "Due $1"], [/^查看全部 (\d+) 项$/, "View all $1"],
    [/^另有 (\d+) 项作业开工条件未齐$/, "$1 more activities not ready to start"],
    [/^应开未开 (\d+) 天；缺 (\d+) 项：(.+)；另 (\d+) 项待现场确认$/, (m, a, b, c, d) => `Should have started ${a} days ago; ${b} missing: ${part(c)}; ${d} to confirm on site`],
    [/^今日开工；缺 (\d+) 项：(.+)；另 (\d+) 项待现场确认$/, (m, b, c, d) => `Starts today; ${b} missing: ${part(c)}; ${d} to confirm on site`],
    [/^(\d{4}-\d\d-\d\d) ~ (\d{4}-\d\d-\d\d) · 每周确认一次，提交后更新进度计划$/, "$1 ~ $2 · Confirm once a week; progress plan updates after you submit"],
    [/^本周（(.+)）$/, "This week ($1)"], [/^上周（(.+)）$/, "Last week ($1)"], [/^周确认 (.+)$/, "Weekly confirmation $1"], [/^照片 (\d+)$/, "Photos $1"],
    [/^提交了施工日志（(.+)）$/, "Submitted daily log ($1)"], [/^· (\d+)天前$/, "· $1 days ago"], [/^(\d+)天前$/, "$1 days ago"],
    [/^· (\d+)小时前$/, "· $1 h ago"], [/^(\d+)小时前$/, "$1 h ago"], [/^· (\d+)分钟前$/, "· $1 min ago"], [/^(\d+)分钟前$/, "$1 min ago"],
    [/^正在上传 (\d+) 张$/, "Uploading $1 photo(s)"], [/^(\d+) 条随手记$/, "$1 note(s)"],
    [/^周([一二三四五六日])（(.+)）$/, (m, d, x) => `${({一: "Mon", 二: "Tue", 三: "Wed", 四: "Thu", 五: "Fri", 六: "Sat", 日: "Sun"})[d]} (${x})`], [/^共 (\d+) 项$/, "$1 in total"], [/^共 (\d+) 条$/, "$1 in total"],
    [/^(.+) · 中国港湾（属地员工） · (.*)$/, (m, a, b) => `${a} · CHEC (Local Staff) · ${b}`],
    [/^(.*) 等 (\d+) 项$/, "$1 … and $2 more"],
  ];
  const HAN = /[一-鿿]/;
  function tr(raw) {
    if (raw.includes("\n")) {  // 多行文字（如“提交了施工日志（日期）”加正文）逐行换界面用语，正文保持原文
      const ls = raw.split("\n"), out = ls.map((l) => trLine(l));
      return out.some((x) => x !== null) ? ls.map((l, i) => (out[i] === null ? l : out[i])).join("\n") : null;
    }
    return trLine(raw);
  }
  function trLine(raw) {
    const t = raw.trim();
    if (!t || !HAN.test(t)) return null;
    let out = EN[t];
    if (out === undefined) {
      for (const [re, rep] of RULES) { if (re.test(t)) { out = t.replace(re, rep); break; } }
    }
    if (out === undefined) { const p = part(t); if (p !== t) out = p; }
    return out === undefined ? null : raw.replace(t, out);
  }
  const ATTRS = ["placeholder", "title", "aria-label", "data-l"];
  const on = () => typeof store !== "undefined" && !!(store.me && store.me.user && store.me.user.lang === "en");
  function walk(root) {
    if (root.nodeType === 3) { const v = tr(root.nodeValue); if (v !== null && v !== root.nodeValue) root.nodeValue = v; return; }
    if (root.nodeType !== 1 || root.closest && root.closest("[data-no-i18n]")) return;
    for (const a of ATTRS) { const v = root.getAttribute && root.getAttribute(a); if (v) { const t = tr(v); if (t !== null && t !== v) root.setAttribute(a, t); } }
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let n;
    while ((n = w.nextNode())) {
      if (n.nodeType === 3) { const v = tr(n.nodeValue); if (v !== null && v !== n.nodeValue) n.nodeValue = v; }
      else for (const a of ATTRS) { const v = n.getAttribute(a); if (v) { const t = tr(v); if (t !== null && t !== v) n.setAttribute(a, t); } }
    }
  }
  let active = false, mo = null;
  function sync() {
    const want = on();
    if (want === active) return;
    active = want;
    document.documentElement.lang = want ? "en" : "zh-CN";
    document.body.classList.toggle("lang-en", want);
    if (want) {
      walk(document.body);
      mo = new MutationObserver((ms) => { for (const m of ms) { if (m.type === "characterData") walk(m.target); else if (m.type === "attributes") walk(m.target); else m.addedNodes.forEach(walk); } });
      mo.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    } else if (mo) { mo.disconnect(); mo = null; }
  }
  window.zbI18n = { tr, sync };
  document.addEventListener("DOMContentLoaded", () => {
    sync();
    if (typeof Vue !== "undefined" && Vue.watch) Vue.watch(on, sync, {flush:"post"});
    else setInterval(sync, 500);
  });
})();
