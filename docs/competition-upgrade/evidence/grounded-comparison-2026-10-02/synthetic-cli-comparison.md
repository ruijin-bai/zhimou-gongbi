# 三方法正式离线对照

口径：formal_v2；以下为固定标签吻合程度，不构成真实准确率达标声明。

| 方法 | 固定样本 | 完成 | 失败 | 未执行 | 覆盖率 | 已知耗时ms | 已知费用（分币种） |
|---|---:|---:|---:|---:|---:|---|---|
| single_image | 2 | 0 | 0 | 2 | 0.0% | 未知 | 未知 |
| evidence_check | 2 | 0 | 0 | 2 | 0.0% | 未知 | 未知 |
| cross_record | 2 | 1 | 0 | 1 | 50.0% | 未知 | 未知 |

single_image 疑点口径 finding_labels_v1：固定队列2，明确标签0，已评价0，未知2。
标签覆盖 labelled / queue_total = 0/2 (0.0)；已标注评价覆盖 evaluated / labelled = 0/0 (None)；全队列评价覆盖 evaluated / queue_total = 0/2 (0.0)。
TP=None / FP=None / FN=None；precision=None；recall=None；引用匹配=None。None表示未知或分母为空。
未评价原因：{"not_run": 2}

single_image 数值正确 0/0；单位正确 0/0。拒答：该拒答 0、正确 0、过度拒答 0、无依据回答 0。

| 字段 | 已评分 | 正确 | 数值错 | 单位错 | 漏/文本错 |
|---|---:|---:|---:|---:|---:|

evidence_check 疑点口径 finding_labels_v1：固定队列2，明确标签0，已评价0，未知2。
标签覆盖 labelled / queue_total = 0/2 (0.0)；已标注评价覆盖 evaluated / labelled = 0/0 (None)；全队列评价覆盖 evaluated / queue_total = 0/2 (0.0)。
TP=None / FP=None / FN=None；precision=None；recall=None；引用匹配=None。None表示未知或分母为空。
未评价原因：{"not_run": 2}

evidence_check 数值正确 0/0；单位正确 0/0。拒答：该拒答 0、正确 0、过度拒答 0、无依据回答 0。

| 字段 | 已评分 | 正确 | 数值错 | 单位错 | 漏/文本错 |
|---|---:|---:|---:|---:|---:|

cross_record 疑点口径 finding_labels_v1：固定队列2，明确标签1，已评价1，未知1。
标签覆盖 labelled / queue_total = 1/2 (0.5)；已标注评价覆盖 evaluated / labelled = 1/1 (1.0)；全队列评价覆盖 evaluated / queue_total = 1/2 (0.5)。
TP=1 / FP=1 / FN=0；precision=0.5；recall=1.0；引用匹配=0.5。None表示未知或分母为空。
未评价原因：{"not_run": 1}

cross_record 数值正确 1/1；单位正确 1/1。拒答：该拒答 0、正确 0、过度拒答 0、无依据回答 0。

| 字段 | 已评分 | 正确 | 数值错 | 单位错 | 漏/文本错 |
|---|---:|---:|---:|---:|---:|
| personnel | 1 | 1 | 0 | 0 | 0 |

- 指标是固定标签的严格吻合程度；自由文本不代表工程事实认证。
- 失败/未执行独立保留，字段评分仅针对成功输出，须同时查看 coverage。
- 离线凭证是外部声明，未验证模型生产执行、原图真实性或独立标注；不能宣布真实75%达标。
- 费用按原币种分列；缺耗时/费用为 null，不补0，不做汇率换算。
- 疑点评分仅适用于完整输出v2及每方法独立冻结标签；旧输出、缺标签、失败和未执行均为unknown。
- 疑点按受控代码与精确引用集一对一匹配；字节摘要只定位原图，不证明画面解释真实。
