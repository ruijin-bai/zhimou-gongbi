"""正式三方法离线比较，只消费显式本地JSON；不加载业务配置/数据库/模型。

freeze --strict --set samples.json --manifest manifest.json
compare --strict --set samples.json --manifest manifest.json --results runs.json --out-dir new-report

samples为列表（或JSONL），每条包含sample_id, split, images:[{image_id,sha256}],
labels:{field:value}, contexts:{single_image:{...}, evidence_check:{...}, cross_record:{...}},
provenance:{source_kind,label_kind,...}。无法判断标签须显式填写，不用空值。
三个上下文必须分别准备：单图 / 同任务当日证据 / 同任务批准历史与P6参考。
每个上下文含完整image_ids；所有输入图均声明于images，队列上下文摘要同时覆盖这些图的原件摘要。
methods可显式更换三个ID；默认名称不意味着相应生产支路已经运行。

results为{protocol:'formal_v2',manifest_sha256,records:[{method_id,sample_id,status,
prediction,execution:{execution_id,run_id,adapter,method_id,input_context_sha256,
output_sha256,started_at,elapsed_ms?,cost_amount?,currency?},error_code?}]}。
completed和failed须有独立外部执行凭证；not_run不带预测。缺项补not_run，
绝不把一个预测复制给其他方法。凭证为声明，本工具不替执行或标注真实性作认证。
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_protocol import FORMAL_METHODS, FORMAL_PROTOCOL, FormalProtocolError, canonical_sha256, freeze_formal, save_formal_manifest, validate_formal
from eval_scoring import FieldScore, compare_field_formal_v2, formal_tokens, REFUSAL_MATCH, REFUSAL_FALSE, REFUSAL_WRONG
from eval_findings import OUTPUT_CONTRACT, output_envelope, output_support, evaluate_record, summarize


def load_json(path, *, lines=False):
    target = Path(path)
    if target.suffix.lower() not in (".json", ".jsonl"):
        raise FormalProtocolError("只允许显式 JSON/JSONL 输入")
    text = target.read_text(encoding="utf-8-sig")
    if lines or target.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return json.loads(text)


def _metric(value, name):
    if value is None:
        return None
    if isinstance(value, bool):
        raise FormalProtocolError(name + " 不能是布尔值")
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise FormalProtocolError(name + " 须为非负有限数或 null") from error
    if not result.is_finite() or result < 0:
        raise FormalProtocolError(name + " 须为非负有限数或 null")
    return result


def normalize_results(manifest, payload):
    if not isinstance(payload, dict) or payload.get("protocol") != FORMAL_PROTOCOL or payload.get("manifest_sha256") != manifest["manifest_sha256"]:
        raise FormalProtocolError("执行结果必须绑定同一 formal_v2 manifest 摘要")
    records = payload.get("records")
    if not isinstance(records, list):
        raise FormalProtocolError("results.records 必须是逐样本执行列表")
    queue = {(row["method_id"], row["sample_id"]): row for row in manifest["queue"]}
    supplied, executions = {}, set()
    for record in records:
        if not isinstance(record, dict):
            raise FormalProtocolError("执行项必须为对象")
        key = (record.get("method_id"), record.get("sample_id"))
        if key not in queue or key in supplied:
            raise FormalProtocolError("重复执行项或不属于固定 test 队列")
        status = record.get("status")
        if status not in ("completed", "failed", "not_run"):
            raise FormalProtocolError("逐项 status 必须为 completed/failed/not_run")
        prediction, execution = record.get("prediction"), record.get("execution")
        try:
            support = output_support(record)
        except ValueError as exc:
            raise FormalProtocolError(str(exc)) from exc
        if status == "not_run":
            if prediction is not None or execution is not None:
                raise FormalProtocolError("not_run 不能携带预测或冒充执行凭证")
        else:
            if not isinstance(execution, dict) or any(not isinstance(execution.get(field), str) or not execution[field].strip()
                for field in ("execution_id", "run_id", "adapter", "method_id", "input_context_sha256", "started_at")):
                raise FormalProtocolError("已执行/失败项缺独立执行凭证")
            if execution["execution_id"] in executions:
                raise FormalProtocolError("同一 execution_id 被多个样本/方法复用，不能冒充独立执行")
            executions.add(execution["execution_id"])
            if execution["method_id"] != key[0] or execution["input_context_sha256"] != queue[key]["input_context_sha256"]:
                raise FormalProtocolError("执行方法或输入上下文与冻结队列不一致")
            try:
                started = datetime.fromisoformat(execution["started_at"].replace("Z", "+00:00"))
                if "T" not in execution["started_at"] or started.tzinfo is None:
                    raise ValueError("缺时区")
            except ValueError as error:
                raise FormalProtocolError("执行时间须明确 ISO 日期时间") from error
            _metric(execution.get("elapsed_ms"), "elapsed_ms")
            cost = _metric(execution.get("cost_amount"), "cost_amount")
            if cost is not None and (not isinstance(execution.get("currency"), str) or not re.fullmatch(r"[A-Z]{3}", execution["currency"])):
                raise FormalProtocolError("费用已知时须明确币种，不自动补人民币")
            if status == "completed":
                try:
                    sealed_output = output_envelope(record) if support == OUTPUT_CONTRACT else prediction
                except ValueError as exc:
                    raise FormalProtocolError(str(exc)) from exc
                if not isinstance(prediction, dict) or execution.get("output_sha256") != canonical_sha256(sealed_output):
                    raise FormalProtocolError("成功预测缺失或输出摘要不一致")
            elif prediction is not None or not isinstance(record.get("error_code"), str) or not record["error_code"].strip():
                raise FormalProtocolError("failed 只保留错误类别，不携带成功预测")
        supplied[key] = record
    return [supplied.get((row["method_id"], row["sample_id"]), {**row, "status": "not_run", "prediction": None, "execution": None}) for row in manifest["queue"]]


def compare(samples, manifest, payload):
    validate_formal(samples, manifest)
    queue = normalize_results(manifest, payload)
    frozen = {row["sample_id"]: row["snapshot"] for row in manifest["samples"]}
    methods, cases = [], []
    for method in manifest["methods"]:
        rows = [row for row in queue if row["method_id"] == method]
        finding_cases = {row["sample_id"]: evaluate_record(frozen[row["sample_id"]], row) for row in rows}
        counts = Counter(row["status"] for row in rows)
        fields, value_ok, value_total, unit_ok, unit_total = {}, 0, 0, 0, 0
        expected_refusals = correct_refusals = false_refusals = fabricated = 0
        elapsed, costs, time_known, cost_known = Decimal(0), defaultdict(Decimal), 0, 0
        for row in rows:
            execution = row.get("execution") or {}
            duration, amount = _metric(execution.get("elapsed_ms"), "elapsed_ms"), _metric(execution.get("cost_amount"), "cost_amount")
            if duration is not None:
                elapsed += duration; time_known += 1
            if amount is not None:
                costs[execution["currency"]] += amount; cost_known += 1
            if row["status"] != "completed":
                cases.append({"method_id": method, "sample_id": row["sample_id"], "status": row["status"], "error_code": row.get("error_code"), "fields": [], "findings": finding_cases[row["sample_id"]]})
                continue
            details = []
            for field, expected in frozen[row["sample_id"]]["labels"].items():
                actual = row["prediction"].get(field)
                outcome = compare_field_formal_v2(field, expected, actual)
                fields.setdefault(field, FieldScore(field)).add(outcome)
                exp, act = formal_tokens(expected), formal_tokens(actual)
                if exp:
                    value_total += 1
                    value_ok += [item[0] for item in exp] == [item[0] for item in act]
                    if any(unit is not None for _, unit in exp):
                        unit_total += 1
                        unit_ok += [item[1] for item in exp] == [item[1] for item in act]
                expected_refusals += outcome.expected_kind == "refusal"
                correct_refusals += outcome.status == REFUSAL_MATCH
                false_refusals += outcome.status == REFUSAL_FALSE
                fabricated += outcome.status == REFUSAL_WRONG
                details.append({"field": field, "status": outcome.status, "detail": outcome.detail, "expected": expected, "actual": actual})
            cases.append({"method_id": method, "sample_id": row["sample_id"], "status": "completed", "execution_id": execution["execution_id"], "fields": details, "findings": finding_cases[row["sample_id"]]})
        total = len(rows)
        methods.append({"method_id": method, "queue_total": total, "completed": counts["completed"], "failed": counts["failed"], "not_run": counts["not_run"],
            "coverage": counts["completed"] / total if total else None,
            "fields": {key: value.as_dict() for key, value in sorted(fields.items())},
            "findings": summarize(list(finding_cases.values())),
            "numeric": {"value_correct": value_ok, "value_total": value_total, "unit_correct": unit_ok, "unit_total": unit_total},
            "refusal": {"expected": expected_refusals, "correct": correct_refusals, "over_refused": false_refusals, "answered_without_basis": fabricated},
            "elapsed_ms": float(elapsed) if time_known and time_known == counts["completed"] + counts["failed"] else None,
            "known_elapsed_ms": float(elapsed) if time_known else None, "timed_items": time_known,
            "costs": [{"currency": currency, "amount": str(amount)} for currency, amount in sorted(costs.items())] if cost_known else None, "costed_items": cost_known})
    provenance = Counter(row["snapshot"]["provenance"]["source_kind"] for row in manifest["samples"] if row["split"] == "test")
    test_samples = [row["snapshot"] for row in manifest["samples"] if row["split"] == "test"]
    eligibility = {"declared_real_business_sources": all(sample["provenance"]["source_kind"] == "real_capture" for sample in test_samples),
        "declared_independent_labels": all(sample["provenance"]["label_kind"] in ("independent_double_blind", "independent_adjudicated") for sample in test_samples),
        "all_methods_completed": all(row["completed"] == row["queue_total"] for row in methods),
        "external_execution_verified": False, "source_and_label_evidence_verified": False}
    return {"protocol": FORMAL_PROTOCOL, "manifest_sha256": manifest["manifest_sha256"], "methods": methods, "queue": queue, "cases": cases,
        "real_accuracy_eligibility": eligibility,
        "test_sources": dict(provenance), "can_claim_real_accuracy": False,
        "limitations": ["指标是固定标签的严格吻合程度；自由文本不代表工程事实认证。", "失败/未执行独立保留，字段评分仅针对成功输出，须同时查看 coverage。",
            "离线凭证是外部声明，未验证模型生产执行、原图真实性或独立标注；不能宣布真实75%达标。", "费用按原币种分列；缺耗时/费用为 null，不补0，不做汇率换算。",
            "疑点评分仅适用于完整输出v2及每方法独立冻结标签；旧输出、缺标签、失败和未执行均为unknown。",
            "疑点按受控代码与精确引用集一对一匹配；字节摘要只定位原图，不证明画面解释真实。"]}


def write_report(out_dir, report):
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=False)
    (target / "comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = ["# 三方法正式离线对照", "", "口径：formal_v2；以下为固定标签吻合程度，不构成真实准确率达标声明。", "",
        "| 方法 | 固定样本 | 完成 | 失败 | 未执行 | 覆盖率 | 已知耗时ms | 已知费用（分币种） |", "|---|---:|---:|---:|---:|---:|---|---|"]
    for row in report["methods"]:
        cost = " / ".join(item["currency"] + " " + item["amount"] for item in (row["costs"] or [])) or "未知"
        lines.append(f"| {row['method_id']} | {row['queue_total']} | {row['completed']} | {row['failed']} | {row['not_run']} | {row['coverage']:.1%} | {row['known_elapsed_ms'] if row['known_elapsed_ms'] is not None else '未知'} | {cost} |")
    for row in report["methods"]:
        findings = row["findings"]
        lines += ["", f"{row['method_id']} 疑点口径 finding_labels_v1：固定队列{findings['queue_total']}，明确标签{findings['labelled']}，已评价{findings['evaluated']}，未知{findings['unknown']}。",
            f"标签覆盖 labelled / queue_total = {findings['labelled']}/{findings['queue_total']} ({findings['label_coverage']})；"
            f"已标注评价覆盖 evaluated / labelled = {findings['evaluated']}/{findings['labelled']} ({findings['coverage']})；"
            f"全队列评价覆盖 evaluated / queue_total = {findings['evaluated']}/{findings['queue_total']} ({findings['queue_evaluation_coverage']})。",
            f"TP={findings['true_positive']} / FP={findings['false_positive']} / FN={findings['false_negative']}；precision={findings['precision']}；recall={findings['recall']}；引用匹配={findings['citation_match_rate']}。None表示未知或分母为空。",
            "未评价原因：" + json.dumps(findings["unknown_reasons"], ensure_ascii=False)]
        lines += ["", f"{row['method_id']} 数值正确 {row['numeric']['value_correct']}/{row['numeric']['value_total']}；单位正确 {row['numeric']['unit_correct']}/{row['numeric']['unit_total']}。拒答：该拒答 {row['refusal']['expected']}、正确 {row['refusal']['correct']}、过度拒答 {row['refusal']['over_refused']}、无依据回答 {row['refusal']['answered_without_basis']}。", "",
            "| 字段 | 已评分 | 正确 | 数值错 | 单位错 | 漏/文本错 |", "|---|---:|---:|---:|---:|---:|"]
        for field, score in row["fields"].items():
            lines.append(f"| {field} | {score['scored']} | {score['exact'] + score['refusal_match']} | {score['value_mismatch']} | {score['unit_mismatch']} | {score['miss']} |")
    lines += ["", *["- " + value for value in report["limitations"]]]
    (target / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("freeze", "compare"):
        command = commands.add_parser(name)
        command.add_argument("--strict", action="store_true", required=True)
        command.add_argument("--set", required=True)
        command.add_argument("--manifest", required=True)
        if name == "freeze":
            command.add_argument("--methods", default=",".join(FORMAL_METHODS))
        else:
            command.add_argument("--results", required=True)
            command.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    try:
        samples = load_json(args.set)
        if args.command == "freeze":
            manifest = freeze_formal(samples, tuple(args.methods.split(",")))
            save_formal_manifest(args.manifest, manifest)
            print("已新建 formal_v2 固定队列：" + manifest["manifest_sha256"])
        else:
            report = compare(samples, load_json(args.manifest), load_json(args.results))
            write_report(args.out_dir, report)
            print("已输出固定三方法比较；未执行项目保留 not_run，不构成真实达标声明。")
        return 0
    except (FormalProtocolError, FileExistsError, OSError, ValueError) as error:
        print("评测阻断：" + str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
