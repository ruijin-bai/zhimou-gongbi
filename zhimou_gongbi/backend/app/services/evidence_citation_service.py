"""只认可冻结目录中的具体字段，不把合法ID等同语义结论成立。"""
from app.core.exceptions import ValidationException
from app.core.ids import normalize_uuid
from app.services.report_ledger_service import content_digest, json_value


def field_value(data, path):
    value = data
    for key in path.split("."):
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            raise ValidationException("引用字段不在冻结来源中")
    return value


def citation(source, path):
    return {key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")} | {
        "field_path": path, "value": field_value(source["data"], path)}


class EvidenceCitationService:
    @staticmethod
    def validate(ref, sources):
        source = next((item for item in sources if item["source_kind"] == ref["source_kind"]
            and normalize_uuid(item["source_id"]) == normalize_uuid(ref["source_id"])), None)
        if source is None:
            raise ValidationException("引用来源不属于本次冻结的任务上下文")
        if source["source_version"] != ref["source_version"] or source["content_sha256"] != ref["content_sha256"]:
            raise ValidationException("引用版本或内容摘要不一致")
        if content_digest(source["data"]) != source["content_sha256"]:
            raise ValidationException("冻结来源摘要不一致")
        if json_value(field_value(source["data"], ref["field_path"])) != json_value(ref["value"]):
            raise ValidationException("引用字段值与冻结来源不一致")
        return citation(source, ref["field_path"])
