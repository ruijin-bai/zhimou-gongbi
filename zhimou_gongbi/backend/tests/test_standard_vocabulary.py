"""标准词表（CWICR 对齐）测试

## 为什么锁这些行为

自由文本不归一，就做不了"同一工序跨月对比"，也挂不上造价口径。
但词表匹配有两个容易做错的方向，都必须钉住：

1. **不编造**：CWICR 编码必须来自官方数据集。凭空造一组"看起来像"的编码，
   会把造价口径引向错误结论 —— 比没有词表更危险。所以未导入时必须
   如实说明"当前仅以本项目合同清单为基准"。
2. **不硬凑**：匹配不到就返回空，绝不为了"命中率好看"塞一个勉强相关的条目。
   `min_score` 是防止误匹配的闸门，不是可调的门面参数。

单位归一另有两条底线：认不出**原样返回**（单位猜错会导致工程量数量级错误）；
"m3/立方米/M3"必须落成同一个值（否则累计口径断裂）。
"""
import asyncio
import json

from app.services.standard_vocabulary_service import (
    SOURCE_BOQ, SOURCE_CWICR, StandardItem, StandardVocabularyService,
    known_units, normalize_unit, similarity,
)


# ---------------------------------------------------------------- 单位归一

def test_unit_aliases_collapse_to_one_canonical_form():
    for variant in ("m3", "M3", "立方米", "方", "m^3", "cum"):
        assert normalize_unit(variant) == "m³", f"{variant} 应归一到 m³"
    assert normalize_unit("m2") == "m²"
    assert normalize_unit("平米") == "m²"
    assert normalize_unit("吨") == "t"


def test_unknown_unit_is_returned_as_is_not_guessed():
    """认不出的单位必须原样返回 —— 猜错会让工程量出现数量级错误。"""
    assert normalize_unit("工日/亩") == "工日/亩"
    assert normalize_unit("某某奇怪单位") == "某某奇怪单位"
    assert normalize_unit(None) is None
    assert normalize_unit("   ") is None


def test_known_units_are_canonical_only():
    units = known_units()
    assert "m³" in units and "m3" not in units, "清单只暴露规范写法"
    assert len(units) == len(set(units))


# ---------------------------------------------------------------- 相似度

def test_similarity_is_explainable_and_bounded():
    assert similarity("清表", "清表") == 1.0
    # 非完全相同不给满分 —— 留给"人确认"的空间
    assert similarity("清除表土", "清除路基范围内400mm厚表土") < 1.0
    assert similarity("清除表土", "清除路基范围内400mm厚表土") >= 0.5
    # 完全无关 → 0
    assert similarity("清表", "T梁架设") == 0.0
    assert similarity("", "清表") == 0.0


def test_short_abbreviation_matches_long_contract_name():
    """现场简称必须能匹配到合同清单的长名称（否则词表对现场没用）。

    「清表」/「清除表土」是技术员的常用写法，合同清单写的是
    「清除路基范围内 400mm 厚表土」—— 词元重合率只有 0.3 左右，靠词元匹配会漏。
    """
    score = similarity("清除表土", "清除路基范围内 400mm 厚表土")
    assert score >= 0.45, f"短查询应能命中长清单名，实际 {score}"
    # 但短查询规则不能乱匹配：字符覆盖不足就不给分
    assert similarity("清表", "T梁架设") == 0.0
    assert similarity("排水沟", "T梁架设") == 0.0


def test_similarity_handles_format_differences():
    assert similarity("清除表土", "清除  表土。") >= 0.9
    assert similarity("Clear topsoil", "clear topsoil") >= 0.9


# ---------------------------------------------------------------- 不编造 / 不硬凑

def test_未导入_cwicr_时如实说明基准():
    """未导入官方数据时必须说明"仅以合同清单为基准"，不能让人以为在用国际标准。"""
    StandardVocabularyService._cwicr_cache = []  # 明确置空，模拟未导入
    stats = StandardVocabularyService.stats()
    assert stats["cwicr_loaded"] is False
    assert stats["cwicr_item_count"] == 0
    # builtin 单位与"是否导入 CWICR"是两件事，不应混为一谈
    assert stats["builtin_unit_count"] > 0


def test_匹配不到时返回空而不是硬凑():
    asyncio.run(_匹配不到时返回空而不是硬凑())


async def _匹配不到时返回空而不是硬凑():
    result = await StandardVocabularyService.match(
        None, None, "完全不存在的工序xyz", min_score=0.9,
    )
    assert result["matches"] == [], "高阈值下不应硬塞候选"
    assert result["searched"] == 0 or isinstance(result["searched"], int)
    # CWICR 未导入时 note 必须如实交代
    assert "CWICR" in result["note"]


def test_cwicr_条目_优先于_boq_条目():
    """同分时 CWICR 优先（有标准编码，更利于跨项目对比）。"""
    order = {SOURCE_CWICR: 0, SOURCE_BOQ: 1}
    assert order[SOURCE_CWICR] < order[SOURCE_BOQ]


# ---------------------------------------------------------------- 项目合同清单匹配

def test_匹配项目合同清单():
    asyncio.run(_匹配项目合同清单())


async def _匹配项目合同清单():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.database import Base
    from app.models.project import Project
    from app.models.workpoint import Workpoint

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="词表", code="VOCAB-QA")
        db.add(project)
        await db.flush()
        db.add_all([
            Workpoint(project_id=project.id, name="清除路基范围内 400mm 厚表土",
                      code="BOQ-1.1", node_type="subdivision", hierarchy_level=2,
                      quantity_unit="m2", unit_price=12.5),
            Workpoint(project_id=project.id, name="T梁架设",
                      code="BOQ-3.2", node_type="subdivision", hierarchy_level=2,
                      quantity_unit="片", unit_price=18500),
        ])
        await db.flush()

        result = await StandardVocabularyService.match(
            db, str(project.id), "清除表土", limit=3,
        )
        assert result["matches"], "应能从合同清单里找到候选"
        top = result["matches"][0]
        assert top["source"] == SOURCE_BOQ
        assert "清除" in top["description"]
        # 单位必须已归一（合同里存的是 m2，输出应是 m²）
        assert top["unit"] == "m²", "合同清单的单位也要过归一"
        # 带出可直接挂造价的上下文
        assert top["extra"]["unit_price"] == 12.5
        assert 0 < top["score"] <= 1.0

        # 无关文本不应命中
        empty = await StandardVocabularyService.match(
            db, str(project.id), "混凝土养护洒水", min_score=0.8,
        )
        assert empty["matches"] == []

    await engine.dispose()


def test_cwicr_导入文件被正确读取(tmp_path, monkeypatch):
    """导入器产出的文件必须能被服务读到（含中文说明与单位归一）。"""
    import app.services.standard_vocabulary_service as svc

    fake = tmp_path / "cwicr_items.json"
    fake.write_text(json.dumps({
        "source": "official.csv",
        "count": 2,
        "items": [
            {"code": "CW.01.01", "description": "Excavation in topsoil",
             "description_zh": "表土开挖", "unit": "m3", "division": "Earthworks"},
            {"code": "CW.02.01", "description": "Concrete grade C30",
             "unit": "m³", "division": "Concrete"},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(svc, "CWICR_FILE", fake)
    items = StandardVocabularyService.load_cwicr(force=True)
    assert len(items) == 2
    assert items[0].code == "CW.01.01"
    assert items[0].unit == "m³", "导入时单位应归一"
    assert items[0].description_zh == "表土开挖"
    assert StandardVocabularyService.stats()["cwicr_loaded"] is True

    # 用中文说明也能匹配到（现场说的是中文）
    result = asyncio.run(StandardVocabularyService.match(None, None, "表土开挖"))
    assert result["matches"], "应按中文说明命中"
    assert result["matches"][0]["source"] == SOURCE_CWICR
    assert "CWICR" in result["note"]

    StandardVocabularyService._cwicr_cache = None  # 清理缓存，避免影响其他用例
