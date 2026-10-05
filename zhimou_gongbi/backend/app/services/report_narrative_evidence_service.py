"""Report AI cites a bounded catalogue from the report's frozen ledger, never live diaries.

Reference and number checks are deterministic. They do not certify the model's
interpretation; proposals and paraphrases still require an accountable human.
"""
import copy
import json
import re
import unicodedata

from app.ai.factory import AIServiceUnavailable
from app.core.exceptions import ValidationException
from app.services.report_ledger_service import content_digest
from app.services.report_measurement_service import CONTRACT, build_measurements, render_measurement, selected_measurements

SCHEMA_VERSION = 2
LIMITS = ["量化事实由冻结目录生成；AI解释仍是待核判断，不等于语义或工程判断已确认。",
          "批准实绩不等于业主计量认证、支付或结算。",
          "物理进度仅引用冻结的已确认权重与同日计划点；无依据不计算。P6节点仅作参照，不预测影响天数或完工日期。"]
FIELDS = {
    "daily_log": ("date", "completion", "personnel", "personnel_count", "machinery", "issues", "source_kind"),
    # A current task target must never override its frozen cutoff configuration.
    "work_task": ("process_name", "process_code", "source_kind"),
    # Net quantities/amounts come only from grouped statistics, never a selected original entry.
    "actual_entry": ("occurrence_date", "unit", "currency", "kind", "source_kind"),
    "p6_task": ("task_name", "task_code", "planned_start", "planned_end", "target_start", "target_end", "baseline_start", "baseline_end", "source_kind"),
    "p6_import": ("data_date", "file_name", "source_kind"),
    "issue": ("title", "description", "status", "risk_level", "deadline", "source_kind"),
    "plan_task": ("name", "week_start", "target_quantity", "quantity_unit", "source_kind"),
}
NUMBER = re.compile(r"(?<!\d)[-+]?\d+(?:\.\d+)?(?!\d)")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?")
CURRENCIES = {"¥": {"CNY", "RMB"}, "￥": {"CNY", "RMB"}, "$": {"USD"}, "€": {"EUR"}, "£": {"GBP"}, "₦": {"NGN"}}
UNSUPPORTED = re.compile(r"计划完成率|计划曲线|工期预测|预测完工|预计完工|影响天数|进度偏差[^。；]*(?:%|％|百分)")
CHINESE_MEASURE = re.compile(r"(?:[零〇一二三四五六七八九十百千万亿两]+\s*(?:立方米|平方米|公里|米|方|吨|台|人|元|美元|奈拉|天|日|小时|个|班|%|％)|百分之?[零〇一二三四五六七八九十百千万亿两]+)")
ENGLISH_MEASURE = re.compile(r"\b(?:(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|hundred|thousand|million|dozen|half|quarter)[ -]*)+(?:cubic|square|metres?|meters?|tonnes?|tons?|people|persons?|workers?|units?|percent|dollars?|naira|days?|hours?)\b", re.I)
ENTITY_FIELDS = {"process_name", "process_code", "task_name", "task_code", "file_name", "work_task_name", "name"}


def _same_json(left, right):
    try:
        options = {"ensure_ascii": False, "sort_keys": True, "separators": (",", ":"), "allow_nan": False}
        return json.dumps(left, **options) == json.dumps(right, **options)
    except (TypeError, ValueError):
        return False


def _historical_reasons(evidence):
    value = evidence.get("stale_reasons")
    if value is None:
        return []
    if isinstance(value, list) and all(isinstance(reason, str) for reason in value):
        return list(value)
    evidence.setdefault("historical_stale_reasons", copy.deepcopy(value))
    return ["历史建议校验状态格式异常，原文保留，须重新生成"]


def _explanation_has_numbers(text, references):
    """Identifiers and referenced dates are text, never a quantity permission pool."""
    remaining = unicodedata.normalize("NFKC", text)
    for ref in sorted(references, key=lambda row: len(str(row["value"])), reverse=True):
        value = unicodedata.normalize("NFKC", str(ref["value"]))
        if ref["field"].split(".")[-1] in ENTITY_FIELDS and re.search(r"[A-Za-z\u4e00-\u9fff]", value):
            remaining = remaining.replace(value, "")
    # Exact plan/scope dates are rendered as labelled frozen references. A date
    # in free prose could otherwise turn a plan end into an asserted actual end.
    return bool(NUMBER.search(remaining) or CHINESE_MEASURE.search(remaining) or ENGLISH_MEASURE.search(remaining))


def _literal_fact_text(references):
    """Quoted records preserve their own authority, never become approved quantities."""
    labels = {"daily_log": "冻结日报记录原文（不等于批准净量）", "work_task": "冻结任务记录",
        "p6_task": "冻结P6计划参考（不等于实际完工）", "p6_import": "冻结P6导入资料",
        "issue": "冻结责任事项", "plan_task": "冻结旧周计划参考（不等于批准实绩）",
        "actual_entry": "冻结账本字段", "ledger_snapshot": "冻结报告范围"}
    return "\n".join(f"{labels.get(ref['source_kind'], '冻结记录')} · {ref['field']}：{json.dumps(ref['value'], ensure_ascii=False)}" for ref in references)


def _fact(kind, source_id, field, value, sha256):
    return {"fact_id": f"{kind}:{source_id}#{field}", "source_kind": kind,
            "source_id": source_id, "field": field, "value": value, "source_sha256": sha256}


def build_context(report, period_label):
    """A hash covers identity, revision, cutoff and the exact facts sent to the model."""
    snapshot = report.ledger_snapshot
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("records"), list):
        raise ValidationException("报告缺少冻结账本，不能生成有依据的AI建议；请显式重算草稿或修订")
    ledger = copy.deepcopy(snapshot)
    ledger_sha = ledger.pop("content_sha256", None)
    if not ledger_sha or content_digest(ledger) != ledger_sha:
        raise ValidationException("报告冻结账本摘要不一致，不能生成AI建议")
    scope = ledger.get("scope") or {}
    if str(scope.get("project_id")) != str(report.project_id):
        raise ValidationException("报告冻结来源项目不一致")
    expected_wp = str(report.workpoint_id) if report.workpoint_id else None
    if scope.get("workpoint_id") != expected_wp or (report.as_of and scope.get("as_of") != report.as_of.isoformat()) or (report.fact_cutoff and scope.get("fact_cutoff") != report.fact_cutoff.isoformat()):
        raise ValidationException("报告范围或事实截点与冻结账本不一致")
    facts, seen = [], set()
    for record in ledger["records"]:
        if not isinstance(record, dict):
            raise ValidationException("报告冻结来源格式不正确")
        kind, source_id, data = record.get("source_kind"), str(record.get("source_id") or ""), record.get("data")
        if not source_id or not isinstance(data, dict) or content_digest(data) != record.get("content_sha256"):
            raise ValidationException("报告冻结来源载荷或摘要不一致")
        if data.get("project_id") and str(data["project_id"]) != str(report.project_id):
            raise ValidationException("报告冻结来源包含其他项目记录")
        if (kind, source_id) in seen:
            raise ValidationException("报告冻结来源身份重复")
        seen.add((kind, source_id))
        for field in FIELDS.get(kind, ()):
            value = data.get(field)
            if value is not None and value != "":
                facts.append(_fact(kind, source_id, field, value, record["content_sha256"]))
    # These are already frozen, grouped ledger statistics, not sums invented by AI.
    for group in ("period", "cumulative"):
        stats = ledger.get(group) or {}
        for collection, fields in (("actuals", ("work_task_id", "work_task_name", "metric_code", "net_quantity", "unit", "source_kind")),
                                   ("amounts", ("amount", "currency", "source_kind"))):
            for index, item in enumerate(stats.get(collection, [])):
                for field in fields:
                    value = item.get(field)
                    if value is not None and value != "":
                        facts.append(_fact("ledger_snapshot", ledger_sha, f"{group}.{collection}.{index}.{field}", value, ledger_sha))
        for field in ("entries_without_price",):
            if type(stats.get(field)) is int and stats[field] >= 0:
                facts.append(_fact("ledger_snapshot", ledger_sha, f"{group}.{field}", stats[field], ledger_sha))
    for task_id, config in (ledger.get("task_configuration") or {}).items():
        if not isinstance(config, dict):
            continue
        if str(config.get("id")) != str(task_id) or str(config.get("project_id")) != str(report.project_id):
            raise ValidationException("冻结任务配置对象或项目不一致")
        for field in ("target_quantity", "unit", "process_name", "process_code", "metric_code"):
            value = config.get(field)
            if value is not None and value != "":
                facts.append(_fact("ledger_snapshot", ledger_sha, f"task_configuration.{task_id}.{field}", value, ledger_sha))
    for field in ("as_of", "fact_cutoff", "start_date"):
        if scope.get(field):
            facts.append(_fact("ledger_snapshot", ledger_sha, f"scope.{field}", scope[field], ledger_sha))
    from app.services.report_upgrade_narrative_facts import append_upgrade_facts
    append_upgrade_facts(ledger, ledger_sha, facts, _fact, content_digest)
    facts.sort(key=lambda fact: fact["fact_id"])
    if not facts:
        raise ValidationException("报告没有可引用的冻结事实，仍可人工编写正文")
    context = {"schema_version": SCHEMA_VERSION, "report_id": str(report.id),
               "revision_number": report.revision_number, "project_id": str(report.project_id),
               "workpoint_id": str(report.workpoint_id) if report.workpoint_id else None,
               "period_label": period_label, "ledger_sha256": ledger_sha,
               "as_of": scope.get("as_of"), "fact_cutoff": scope.get("fact_cutoff"),
               "facts": facts, "measurements": build_measurements(ledger, ledger_sha, facts),
               "claim_rendering": CONTRACT, "limits": LIMITS}
    context["context_sha256"] = content_digest(context)
    context["daily_log_count"] = sum(kind == "daily_log" for kind, _ in seen)
    return context


def validate_claims(data, context):
    """Return only text assembled from checked claims; no unreferenced legacy body."""
    if context.get("schema_version") != SCHEMA_VERSION or context.get("claim_rendering") != CONTRACT:
        raise AIServiceUnavailable("报告AI须使用新版冻结事实协议，旧建议仅供历史查看")
    claims = data.get("claims") if isinstance(data, dict) else None
    if not isinstance(claims, list) or not 1 <= len(claims) <= 20:
        raise AIServiceUnavailable("AI未返回逐项事实引用，请重试；旧结果与人工稿已保留")
    catalogue = {fact["fact_id"]: fact for fact in context["facts"]}
    checked = []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            raise AIServiceUnavailable("AI建议引用格式不正确，请重试")
        if set(claim) - {"section", "kind", "text", "fact_ids", "measurement_ids"}:
            raise AIServiceUnavailable("AI不能覆盖冻结事实的数量、对象、单位或其他属性")
        section, kind, text = claim.get("section"), claim.get("kind"), claim.get("text")
        refs = claim.get("fact_ids", [])
        measures = selected_measurements(claim.get("measurement_ids", []), context)
        if section not in ("summary", "risks", "next_plan") or kind not in ("fact", "proposal") or not isinstance(text, str) or len(text) > 2000 or (kind == "proposal" and not text.strip()):
            raise AIServiceUnavailable("AI建议结构不完整，请重试")
        if section == "next_plan" and kind != "proposal":
            raise AIServiceUnavailable("AI下期建议必须标明为待确认措施，不能冒称已发生事实")
        if not isinstance(refs, list) or len(refs) > 20 or any(not isinstance(ref, str) or ref not in catalogue for ref in refs):
            raise AIServiceUnavailable("AI引用了缺失或不属于该报告的来源，结果未采纳")
        refs = sorted(set([*refs, *(ref for measure in measures for ref in measure["fact_ids"])]))
        if not refs or any(ref not in catalogue for ref in refs):
            raise AIServiceUnavailable("AI引用了缺失或不属于该报告的来源，结果未采纳")
        references = [copy.deepcopy(catalogue[ref]) for ref in dict.fromkeys(refs)]
        explanation = text.strip() if kind == "proposal" else ""
        if kind == "fact":
            dependencies = {ref for row in measures for ref in row["fact_ids"]}
            if measures and any(ref not in dependencies for ref in refs):
                raise AIServiceUnavailable("量化事实不可夹带其他对象或口径的字段，请单独选择完整量化项")
            rendered = "\n".join(render_measurement(row) for row in measures) if measures else _literal_fact_text(references)
            # Do not accept a model's paraphrase of a numeric fact, even if all
            # its numbers appear elsewhere in the correctly cited catalogue.
            if text.strip() and text.strip() != rendered:
                raise AIServiceUnavailable("AI事实正文不能改写冻结数量、单位、对象或口径；请按目录选择事实")
            measure_fields = {ref for row in context.get("measurements", []) for ref in row["fact_ids"]}
            if not measures and any(ref in measure_fields or catalogue[ref]["field"].split(".")[-1] in
                    {"net_quantity", "amount", "known_subtotal", "target_quantity", "entries_without_price",
                     "actual_percent", "planned_percent", "comparison_actual_percent", "gap_pp", "coverage_percent", "known_subscope_percent"} for ref in refs):
                raise AIServiceUnavailable("AI量化事实须选择完整冻结量化项，不能仅摘取单个数值")
        else:
            if _explanation_has_numbers(text, references):
                raise AIServiceUnavailable("AI解释不得自行重写数量或单位；请引用冻结量化项")
            if UNSUPPORTED.search(text):
                raise AIServiceUnavailable("AI建议声称了缺少正式依据的计划预测，结果未采纳")
            prefix = "待核判断：" if section == "risks" else "待确认措施：" if section == "next_plan" else "待核建议："
            rendered = prefix + explanation
            if measures:
                rendered += "\n冻结依据：\n" + "\n".join(render_measurement(row) for row in measures)
        if any(not any(token in str(ref["value"]) for ref in references) for token in DATE.findall(text)):
            raise AIServiceUnavailable("AI建议日期与引用的冻结事实不一致，结果未采纳")
        ref_ids = {ref["fact_id"] for ref in references}
        for ref in references:
            field = ref["field"]
            paired = "unit" if field.endswith(".net_quantity") else "currency" if field.endswith(".amount") else None
            if paired and f"{ref['source_kind']}:{ref['source_id']}#{field.rsplit('.', 1)[0]}.{paired}" not in ref_ids:
                raise AIServiceUnavailable("AI数值引用缺少同一分组的单位或币种，结果未采纳")
            if paired:
                prefix = field.rsplit(".", 1)[0]
                source_ref = f"{ref['source_kind']}:{ref['source_id']}#{prefix}.source_kind"
                if source_ref not in ref_ids:
                    raise AIServiceUnavailable("AI数值引用缺少同一分组的资料来源分类，结果未采纳")
                if paired == "currency":
                    missing_ref = f"ledger_snapshot:{context['ledger_sha256']}#{field.split('.')[0]}.entries_without_price"
                    missing = catalogue.get(missing_ref)
                    if missing and missing["value"] and (missing_ref not in ref_ids or not re.search(r"已计价|部分|缺价|非全量|非完整|缺少", rendered)):
                        raise AIServiceUnavailable("AI金额遗漏缺价范围，不能冒称完整产值")
        currencies = {str(ref["value"]).upper() for ref in references if ref["field"].split(".")[-1] == "currency"}
        if any(symbol in text and not currencies.intersection(codes) for symbol, codes in CURRENCIES.items()):
            raise AIServiceUnavailable("AI建议猜测了未引用的币种，结果未采纳")
        mentioned = set(re.findall(r"\b(?:USD|NGN|CNY|RMB|EUR|GBP|JPY|AED|SAR|XAF|XOF)\b", text.upper()))
        if mentioned - currencies or ("元" in text and not currencies.intersection({"CNY", "RMB"})):
            raise AIServiceUnavailable("AI建议的币种与引用事实不一致，结果未采纳")
        if len(currencies) > 1 and not measures:
            raise AIServiceUnavailable("AI建议混合币种或声称了缺少正式依据的计划预测，结果未采纳")
        checked.append({"id": f"claim-{index + 1}", "section": section, "kind": kind,
                        "text": rendered, "explanation": explanation, "measurements": measures, "references": references})
    if not any(claim["section"] == "summary" for claim in checked):
        raise AIServiceUnavailable("AI未返回有引用的综述正文，请重试")
    return {"summary": "\n".join(c["text"] for c in checked if c["section"] == "summary"),
            "risks": [c["text"] for c in checked if c["section"] == "risks"],
            "next_plan": "\n".join(c["text"] for c in checked if c["section"] == "next_plan"),
            "claims": checked, "raw_model_output": copy.deepcopy(data)}


def grounding(context):
    return {**{key: context[key] for key in ("schema_version", "context_sha256", "ledger_sha256", "report_id", "revision_number", "as_of", "fact_cutoff")},
            "reference_validation": "passed", "quantitative_validation": "passed", "claim_rendering": CONTRACT,
            "status": "current", "can_apply": True,
            "stale_reasons": [], "source_verdict": "intact", "limits": LIMITS}


def mark_stale(raw, reason):
    """Keep all historical output, including legacy keys; never delete manual report text."""
    if not raw:
        return raw
    try:
        narrative = json.loads(raw) if isinstance(raw, str) else copy.deepcopy(raw)
        if not isinstance(narrative, dict):
            return raw
    except (ValueError, TypeError):
        return raw
    evidence = narrative.get("grounding")
    if not isinstance(evidence, dict):
        evidence = narrative["grounding"] = {"reference_validation": "unverifiable"}
    evidence.update(status="stale", can_apply=False)
    evidence["stale_reasons"] = list(dict.fromkeys([*_historical_reasons(evidence), reason]))
    return json.dumps(narrative, ensure_ascii=False) if isinstance(raw, str) else narrative


def evaluate(narrative, context=None, *, source_verdict="unverifiable", correction_affected=False):
    """Read-only decoration of historical AI; tampered refs or stale context cannot apply."""
    if not isinstance(narrative, dict):
        return narrative
    result = copy.deepcopy(narrative)
    evidence = result.get("grounding")
    if not isinstance(evidence, dict):
        evidence = result["grounding"] = {"reference_validation": "unverifiable"}
    reasons = _historical_reasons(evidence)
    if context is None:
        reasons.append("报告缺少可校验的冻结上下文")
    elif any(not _same_json(evidence.get(key), context[key]) for key in ("schema_version", "context_sha256", "ledger_sha256", "report_id", "revision_number", "as_of", "fact_cutoff")):
        reasons.append("报告版本或冻结事实截点已变化，旧AI未重新核对")
    if source_verdict != "intact":
        reasons.append("报告来源已变化" if source_verdict == "changed" else "报告来源无法完整校验")
    if correction_affected:
        reasons.append("引用实绩有尚未纳入的更正")
    if evidence.get("schema_version") != SCHEMA_VERSION or evidence.get("claim_rendering") != CONTRACT or evidence.get("quantitative_validation") != "passed":
        reasons.append("历史建议未采用冻结量化事实协议，原文保留，请重新生成")
    if context and evidence.get("reference_validation") == "passed" and evidence.get("schema_version") == SCHEMA_VERSION:
        try:
            input_claims = {"claims": [{"section": c["section"], "kind": c["kind"], "text": c["explanation"], "measurement_ids": [row["measurement_id"] for row in c["measurements"]],
                "fact_ids": [r["fact_id"] for r in c["references"] if r["fact_id"] not in
                    {ref for row in c["measurements"] for ref in row["fact_ids"]}]} for c in result["claims"]]}
            checked = validate_claims(input_claims, context)
            if not _same_json(checked["claims"], result["claims"]) or any(not _same_json(checked[key], result.get(key)) for key in ("summary", "risks", "next_plan")):
                raise ValueError("citation payload differs")
        except (AIServiceUnavailable, KeyError, TypeError, ValueError):
            evidence["reference_validation"] = "failed"
            reasons.append("AI文字或引用字段与冻结事实不一致")
    if evidence.get("reference_validation") != "passed":
        reasons.append("历史AI缺少可验证的逐项引用")
    evidence.update(source_verdict=source_verdict, stale_reasons=list(dict.fromkeys(reasons)),
                    can_apply=not reasons, status="current" if not reasons else "stale" if context else "unverifiable")
    return result
