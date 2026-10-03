"""AI 信任三要素测试 —— 理由 / 引用影像 / 置信度不编造

## 为什么锁死这三条

AI 识别是给现场"起草"的，现场要敢用就必须能回答三个问题：
1. **凭什么这么说**（rationale）—— 没有理由的结论无法复核，等于黑箱；
2. **是哪张图看出来的**（citation）—— 多图合成草稿时无法逐句追溯；
3. **有多可信**（confidence）—— 大模型自报置信度**未经校准**，
   系统要么如实标注"未校准"，要么显示"未评估"，**绝不编造数字**。

## 已修复的两个真实缺陷（本测试防回归）

- **假置信度**：`recognition_results.confidence` 曾是 `FLOAT NOT NULL DEFAULT 0.0`，
  服务层写 None 被兜成 **0.0** —— 对外等于宣称"模型对这条识别有 0% 把握"，
  比不显示更糟。现改为可空，NULL 语义 = 未给出。
- **"none" 被当成现场问题**：英文模型返回 `issues: "none"` 意为"无问题"，
  早期只与中文 `"无"` 比较，漏判会把"今日无安全问题"当成一条真实问题推进台账。
"""
import asyncio
import json

import pytest

from app.ai.base_provider import parse_elements_json, parse_rationale, normalize_unknown
from app.core.time_utils import utcnow_naive
from app.ai.prompts import (
    UNKNOWN_TOKEN, build_prompt, is_no_issue, normalize_issue, unknown_tokens,
)


# ---------------------------------------------------------------- 理由（rationale）

def test_parse_rationale_accepts_vendor_key_variants():
    """各模型对"判断依据"的键名写法不一，必须都能取到；取不到就返回 None。"""
    assert parse_rationale({"rationale": "可见吊车与T梁"}) == "可见吊车与T梁"
    assert parse_rationale({"reason": "路面积水"}) == "路面积水"
    assert parse_rationale({"判断依据": "桩机就位"}) == "桩机就位"
    assert parse_rationale({"reasoning": ["第一点", "第二点"]}) == "第一点；第二点"
    # 关键：取不到必须返回 None，**不编造理由**
    assert parse_rationale({}) is None
    assert parse_rationale({"rationale": "   "}) is None


def test_prompt_requires_rationale_and_forbids_confidence_numbers():
    for lang in ("zh", "en"):
        prompt = build_prompt({"workpoint_name": "路基填筑"}, lang=lang)
        low = prompt.lower()
        assert "rationale" in low, f"[{lang}] 提示词必须要求判断依据"
        # 明确禁止输出置信度数字（避免模型自报未经校准的概率）
        assert "confidence" in low or "置信度" in prompt
        assert "不要输出置信度" in prompt or "do not output any confidence" in low
        # 无法判断时必须如实说，而不是猜
        assert ("无法判断" in prompt) or ("cannot be determined" in low or "insufficient" in low)
    # 元数据要带进去（用于把画面与分项对应），但不改变"只描述可见内容"的约束
    assert "路基填筑" in build_prompt({"workpoint_name": "路基填筑"}, lang="zh")


def test_prompt_is_single_source_across_providers():
    """提示词必须来自唯一事实源，各 provider 不得再内嵌副本。

    此前 4 家各写一份已漂移成 4 个版本（有的写"6类"却列 7 项）。
    """
    from app.ai.glm_provider import GLM4VProvider
    from app.ai.jiaorong_provider import JiaorongProvider
    from app.ai.openai_provider import OpenAIProvider
    from app.ai.qwen_provider import QwenVLProvider

    import inspect
    for cls, name in ((GLM4VProvider, "glm"), (JiaorongProvider, "jiaorong"),
                      (OpenAIProvider, "openai"), (QwenVLProvider, "qwen")):
        source = inspect.getsource(cls)
        assert "build_prompt(" in source, f"{name} 未使用共享提示词"
        assert "施工日志分析师" not in source, f"{name} 仍内嵌中文提示词副本"
        assert "construction log analyst" not in source.lower() or name == "openai", (
            f"{name} 仍内嵌英文提示词副本"
        )


# ---------------------------------------------------------------- 置信度不编造

def test_confidence_none_is_preserved_and_never_becomes_zero():
    """模型未给置信度 → 解析结果必须是 None，不能变成 0.0（假 0% 比不显示更糟）。"""
    parsed = parse_elements_json(
        '{"process":"T梁架设","completion_status":"完成2片","issues":"无","rationale":"可见吊装"}'
    )
    assert parsed is not None
    assert parsed.confidence is None, "模型未给置信度时必须保持 None，不得填 0.0"


def test_confidence_nullable_column_roundtrip():
    """落库后读回仍应为 NULL（列必须可空，否则会被默认值兜成 0.0）。"""
    asyncio.run(_confidence_nullable_column_roundtrip())


async def _confidence_nullable_column_roundtrip():
    from datetime import datetime, timezone

    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.database import Base
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.recognition import RecognitionResult, RecognitionSource
    from app.models.user import User, UserRole

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    # 单会话内完成（SQLite 内存库按连接隔离，跨会话会看到空库）
    async with Session() as db:
        project = Project(name="AI信任", code="AI-QA")
        user = User(username="ai-qa", password_hash="x", full_name="QA", role=UserRole.technician)
        db.add_all([project, user])
        await db.flush()
        image = SiteImage(
            project_id=project.id, file_path="a.jpg", original_filename="a.jpg",
            uploaded_by=user.id, capture_time=utcnow_naive(),
        )
        db.add(image)
        await db.flush()
        rec = RecognitionResult(
            image_id=image.id, process="T梁架设", completion_status="完成2片",
            confidence=None, rationale="画面可见吊车与T梁", source=RecognitionSource.ai,
            ai_provider="qa", original_elements={},
        )
        db.add(rec)
        await db.flush()
        rec_id = str(rec.id)

        # 最强证据：直接查库看落盘的是 NULL 而不是被默认值兜成的 0.0
        raw = (await db.execute(
            text("SELECT confidence, rationale FROM recognition_results WHERE id = :i"),
            {"i": rec_id.replace("-", "")},
        )).fetchone()
        assert raw is not None, "识别结果应已落库"
        assert raw[0] is None, f"落库置信度应为 NULL，实际为 {raw[0]!r}（被兜底值污染）"
        assert raw[1] == "画面可见吊车与T梁", "判断依据必须持久化"

        # ORM 读回同样是 None（列可空）
        db.expire_all()
        loaded = (await db.execute(
            select(RecognitionResult).where(RecognitionResult.id == rec_id)
        )).scalar_one()
        assert loaded.confidence is None

    await engine.dispose()


# ---------------------------------------------------------------- 引用影像（citation）

def test_draft_records_which_image_each_field_came_from():
    """多图合成草稿时，每个字段要能回答"这句话是哪张图看出来的"。"""
    asyncio.run(_draft_records_which_image_each_field_came_from())


async def _draft_records_which_image_each_field_came_from():
    import uuid as _uuid
    from datetime import datetime, timezone

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.database import Base
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.recognition import RecognitionResult, RecognitionSource
    from app.models.user import User, UserRole
    from app.services.recognition_service import RecognitionService

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="引用", code="CITE-QA")
        user = User(username="cite-qa", password_hash="x", full_name="QA", role=UserRole.technician)
        db.add_all([project, user])
        await db.flush()

        images = []
        for i in range(2):
            img = SiteImage(
                project_id=project.id, file_path=f"{i}.jpg", original_filename=f"{i}.jpg",
                uploaded_by=user.id, capture_time=utcnow_naive(),
            )
            db.add(img)
            images.append(img)
        await db.flush()

        # 图1 只描述工序；图2 只描述机械与问题
        db.add_all([
            RecognitionResult(
                image_id=images[0].id, process="T梁架设", completion_status="完成2片",
                issues="无", confidence=None, rationale="可见吊车与T梁",
                source=RecognitionSource.ai, ai_provider="qa", original_elements={},
            ),
            RecognitionResult(
                image_id=images[1].id, machinery="架桥机×1", issues="支架轻微变形需检查",
                confidence=None, rationale="可见架桥机与变形支架",
                source=RecognitionSource.ai, ai_provider="qa", original_elements={},
            ),
        ])
        await db.flush()
        img1, img2 = str(images[0].id), str(images[1].id)

        draft = await RecognitionService.generate_daily_log_draft([img1, img2], db)

        cites = draft["field_citations"]
        assert cites["process"] == [img1], "工序只能引用图1"
        assert cites["machinery"] == [img2], "机械只能引用图2"
        assert cites["completion"] == [img1]
        assert cites["issues"] == [img2], "问题只出自图2"
        # "无问题"不能算作来源，否则引用虚增
        assert img2 not in cites.get("completion", [])
        assert len(draft["rationales"]) == 2, "两张图的判断依据都要保留"
        assert draft["rationales"][0]["image_id"] == img1

    await engine.dispose()


def test_video_merge_keeps_confidence_honest():
    asyncio.run(_video_merge_keeps_confidence_honest())


async def _video_merge_keeps_confidence_honest():
    """多帧聚合时，任一帧未给出置信度 → 整体应为 None，不得用"部分有值"平均出一个像样的数。

    直接调真实实现 `RecognitionService._merge_elements`（不复制一份来测自己）。
    """
    from app.ai.base_provider import RecognitionElements
    from app.services.recognition_service import RecognitionService

    partial = [RecognitionElements(process="A", confidence=0.9),
               RecognitionElements(process="B", confidence=None)]
    merged = RecognitionService._merge_elements(partial)
    assert merged.confidence is None, "部分帧无置信度时不得平均出数字"
    assert merged.process == "A；B", "字段仍应正常合并"

    full = [RecognitionElements(process="A", confidence=0.8),
            RecognitionElements(process="B", confidence=0.6)]
    assert RecognitionService._merge_elements(full).confidence == 0.7

    # 判断依据要合并保留，让人能看到结论来自哪些帧
    withreason = [
        RecognitionElements(process="A", confidence=0.9, rationale="可见吊装作业"),
        RecognitionElements(process="A", confidence=0.9, rationale="可见T梁就位"),
    ]
    merged3 = RecognitionService._merge_elements(withreason)
    assert "可见吊装作业" in merged3.rationale and "可见T梁就位" in merged3.rationale


# ---------------------------------------------------------------- 占位词归一

def test_unknown_and_no_issue_tokens_are_distinguishable():
    """「无法判断」与「无问题」是两回事，绝不能混用同一套占位词。"""
    # 描述性字段：unknown 归一为「无法判断」
    assert normalize_unknown("unknown") == UNKNOWN_TOKEN
    assert normalize_unknown("无法判断") == UNKNOWN_TOKEN
    # 关键：issues 的 "none" 意为"无问题"，不能被当成"无法判断"
    assert "none" not in unknown_tokens(), "none 不得列入无法判断占位词"
    assert "none" not in unknown_tokens()
    assert is_no_issue("none") and is_no_issue("无") and is_no_issue(None)
    assert not is_no_issue("支架变形")
    assert normalize_issue("none") == "无"
    assert normalize_issue("None") == "无"
    assert normalize_issue("无问题") == "无"
    assert normalize_issue("支架变形") == "支架变形"


def test_english_model_none_is_not_recorded_as_a_real_issue():
    """英文模型的 "none" 不能被当成一条现场问题。"""
    parsed = parse_elements_json(
        '{"process":"T-beam erection","issues":"none","completion_status":"2 segments done"}'
    )
    assert parsed.issues == "无", "英文 none 必须归一为「无」"
    # 完成状态是英文 unknown 时归一为「无法判断」
    parsed2 = parse_elements_json('{"completion_status":"unknown","issues":"no issues"}')
    assert parsed2.completion_status == UNKNOWN_TOKEN
    assert parsed2.issues == "无"


def test_parse_elements_json_handles_garbage_without_faking_success():
    """解析不出 JSON 必须**明确失败**，不能返回"空结果"冒充识别成功。

    空结果会让现场以为"AI 这次啥也没看出来"，也让评测把格式失败
    算成模型能力不足 —— 静默失败比显式失败危害更大。
    """
    from app.ai.json_guard import RecognitionParseError

    for garbage in ("这不是 JSON", "", "   ", "```json\n\n```"):
        with pytest.raises(RecognitionParseError):
            parse_elements_json(garbage)
    # 合法空对象是可接受的（字段全空 → 由 needs_review 兜）
    assert parse_elements_json("{}") is not None


def test_sanitize_cleans_rationale_too():
    """rationale 也必须过白名单清洗（去控制字符 + 长度上限），防模型注入超长内容。"""
    from app.services.recognition_service import _validate_and_sanitize
    from app.ai.base_provider import RecognitionElements

    el = RecognitionElements(
        process="正常工序",
        rationale="可见内容\x00\x07" + "很长" * 5000,
    )
    cleaned = _validate_and_sanitize(el)
    assert "\x00" not in (cleaned.rationale or "")
    assert len(cleaned.rationale) < 5000
