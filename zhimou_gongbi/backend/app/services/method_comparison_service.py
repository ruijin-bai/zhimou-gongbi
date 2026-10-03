"""Bounded, memory-only inspection of externally declared formal evaluation files.

The CLI is the sole scoring authority. No file path, provider, or business write
is used here; validated declarations still are not authenticated field evidence.
"""
import json
import math
from decimal import DecimalException
from uuid import UUID

from fastapi import HTTPException, Request
try:
    from python_multipart.multipart import MultipartParser, parse_options_header
except ImportError:  # The repository also supports pinned python-multipart 0.0.9.
    from multipart.multipart import MultipartParser, parse_options_header

from tools.eval_compare import compare
from tools.eval_findings import image_sources, visible_sources
from tools.eval_protocol import FORMAL_METHODS


LIMITS = {
    "file_bytes": 3 * 1024 * 1024, "total_body_bytes": 10 * 1024 * 1024,
    "samples": 200, "method_records": 600, "json_depth": 24,
    "json_nodes": 60000, "string_chars": 16384,
    "sources_per_context": 200, "images_per_sample": 32,
}
_NO_STORE = {"Cache-Control": "private, no-store"}


def reject(message="文件结构或冻结协议不符合要求", status=422):
    raise HTTPException(status_code=status, detail=message, headers=_NO_STORE)


async def read_uploads(request: Request):
    """Parse multipart callbacks directly; never spool an UploadFile to disk."""
    kind, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary")
    if kind != b"multipart/form-data" or not boundary or len(boundary) > 200:
        reject("请上传 set、manifest、results 三个 JSON 文件")
    parts, state = {}, {}
    complete = False

    def begin():
        if len(parts) >= 3:
            reject("仅允许三个文件")
        state.clear()
        state.update(headers={}, field=bytearray(), value=bytearray(), body=bytearray(), header_bytes=0)

    def header_piece(target, data, start, end):
        state["header_bytes"] += end - start
        if state["header_bytes"] > 8192:
            reject("文件头超出限制", 413)
        state[target].extend(data[start:end])

    def header_end():
        key = bytes(state["field"]).lower()
        if key in state["headers"]:
            reject("文件头重复")
        state["headers"][key] = bytes(state["value"])
        state["field"].clear()
        state["value"].clear()

    def headers_done():
        disposition, values = parse_options_header(state["headers"].get(b"content-disposition", b""))
        name, filename = values.get(b"name"), values.get(b"filename", b"")
        if disposition != b"form-data" or name not in (b"set", b"manifest", b"results"):
            reject("仅允许 set、manifest、results 三个文件字段")
        name = name.decode("ascii")
        if name in parts or not filename or b"content-transfer-encoding" in state["headers"]:
            reject("文件缺失、重复或编码不受支持")
        extension = filename.lower().rsplit(b".", 1)[-1]
        if extension not in ((b"json", b"jsonl") if name == "set" else (b"json",)):
            reject("样本集仅支持 .json/.jsonl，其余文件须为 .json")
        state.update(name=name, jsonl=extension == b"jsonl")

    def data_piece(data, start, end):
        if len(state["body"]) + end - start > LIMITS["file_bytes"]:
            reject("单个文件不得超过 3 MiB", 413)
        state["body"].extend(data[start:end])

    def part_end():
        if "name" not in state:
            reject()
        parts[state["name"]] = (bytes(state["body"]), state["jsonl"])

    def end():
        nonlocal complete
        complete = True

    callbacks = {"on_part_begin": begin, "on_header_field": lambda d, s, e: header_piece("field", d, s, e),
        "on_header_value": lambda d, s, e: header_piece("value", d, s, e), "on_header_end": header_end,
        "on_headers_finished": headers_done, "on_part_data": data_piece, "on_part_end": part_end, "on_end": end}
    parser = MultipartParser(boundary, callbacks)
    total = 0
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > LIMITS["total_body_bytes"]:
                reject("上传总量不得超过 10 MiB", 413)
            parser.write(chunk)
        parser.finalize()
    except HTTPException:
        raise
    except (ValueError, KeyError, TypeError):
        reject("multipart 文件结构不正确")
    if not complete or set(parts) != {"set", "manifest", "results"}:
        reject("三个文件均须完整上传")
    return parts


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _number(text):
    if len(text) > 128:
        raise ValueError("number too long")
    result = float(text)
    if not math.isfinite(result):
        raise ValueError("nonfinite number")
    return result


def _constant(_):
    raise ValueError("nonfinite constant")


def _bounded(value, project_id):
    stack, nodes = [(value, 0)], 0
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > LIMITS["json_nodes"] or depth > LIMITS["json_depth"]:
            reject("JSON 深度或节点数超出公开限制")
        if isinstance(item, str):
            if len(item) > LIMITS["string_chars"]:
                reject("JSON 字符串超出公开限制")
            item.encode("utf-8")  # Reject lone surrogate escapes before response serialization.
        elif isinstance(item, dict):
            if "project_id" in item:
                scoped = item["project_id"]
                if not isinstance(scoped, str) or str(UUID(scoped)) != project_id:
                    reject("文件中的项目声明必须与当前项目一致")
            for key, child in item.items():
                stack.append((key, depth + 1))
                stack.append((child, depth + 1))
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)


def _parse(raw, jsonl, project_id):
    if len(raw) > LIMITS["file_bytes"]:
        reject("单个文件不得超过 3 MiB", 413)
    text = raw.decode("utf-8-sig")
    def load(content):
        return json.loads(content, object_pairs_hook=_pairs, parse_constant=_constant, parse_float=_number)
    value = [load(line) for line in text.splitlines() if line.strip()] if jsonl else load(text)
    _bounded(value, project_id)
    return value


def _shape(samples, manifest, results, project_id):
    if not isinstance(samples, list) or not 1 <= len(samples) <= LIMITS["samples"]:
        reject("样本集须为 1–200 条完整样本，不截取超限队列")
    if not isinstance(manifest, dict) or not isinstance(results, dict):
        reject()
    if manifest.get("methods") != list(FORMAL_METHODS):
        reject("必须使用 single_image、evidence_check、cross_record 三种固定方法")
    for rows, limit in ((manifest.get("samples"), LIMITS["samples"]),
                        (manifest.get("queue"), LIMITS["method_records"]),
                        (results.get("records"), LIMITS["method_records"])):
        if not isinstance(rows, list) or len(rows) > limit:
            reject("冻结样本或方法记录超出公开限制")
    for sample in samples:
        if not isinstance(sample, dict) or not isinstance(sample.get("images"), list):
            reject()
        if len(sample["images"]) > LIMITS["images_per_sample"]:
            reject("每条样本影像不得超过 32 个")
        contexts = sample.get("contexts")
        if not isinstance(contexts, dict) or set(contexts) != set(FORMAL_METHODS):
            reject("每条样本必须明确三种方法的冻结上下文和项目范围")
        for context in contexts.values():
            if not isinstance(context, dict) or not isinstance(context.get("project_id"), str):
                reject("方法上下文必须明确当前项目范围")
            if str(UUID(context["project_id"])) != project_id:
                reject("方法上下文不属于当前项目")
            for field in ("current_evidence", "approved_history", "p6_reference"):
                rows = context.get(field, [])
                if not isinstance(rows, list) or len(rows) > LIMITS["sources_per_context"] or any(not isinstance(row, dict) for row in rows):
                    reject("上下文来源结构或数量超出公开限制")


def _sources(sample, method):
    try:
        return list(visible_sources(sample, method).values()), "passed"
    except (ValueError, KeyError, TypeError):
        # Historical formal_v2 has no full visibility extension. Preserve its
        # declarations for inspection without upgrading its scoring eligibility.
        context = sample["contexts"][method]
        fields = () if method == "single_image" else (("current_evidence",) if method == "evidence_check"
                  else ("current_evidence", "approved_history", "p6_reference"))
        sources = [{key: row.get(key) for key in ("source_kind", "source_id", "source_version", "content_sha256", "authority", "data")}
                   for field in fields for row in context.get(field, [])]
        sources += image_sources([image for image in sample["images"] if image["image_id"] in context["image_ids"]])
        return sources, "legacy_unverified"


def inspect_documents(parts, project_id):
    """Strict recomputation; all supplied and omitted frozen queue rows survive."""
    try:
        project_id = str(UUID(str(project_id)))
        samples, manifest, results = (_parse(*parts[key], project_id) for key in ("set", "manifest", "results"))
        _shape(samples, manifest, results, project_id)
        comparison = compare(samples, manifest, results)
        by_id = {sample["sample_id"]: sample for sample in samples}
        for case in comparison["cases"]:
            case["context_sources"], case["context_source_validation"] = _sources(by_id[case["sample_id"]], case["method_id"])
        result = {"schema_version": "method_comparison_inspect_v1", "project_id": project_id,
            "read_only": True, "persisted": False, "can_claim_real_accuracy": False,
            "comparison": comparison,
            "samples": [{key: sample.get(key) for key in ("sample_id", "split", "provenance", "labels", "images", "contexts", "finding_labels")} for sample in samples],
            "declarations": {"source_and_label_evidence_verified": False, "external_execution_verified": False},
            "limits": dict(LIMITS)}
        json.dumps(result, allow_nan=False, ensure_ascii=False).encode("utf-8")
        return result
    except HTTPException:
        raise
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError, DecimalException):
        # Engine exceptions can contain caller paths, labels, or adapter strings.
        reject("文件未通过严格冻结校验；请核对样本、manifest、完整输出及执行凭证")
