"""规则引擎降级 Provider — 基于元数据 + 预置施工要素模板生成结果"""
import logging
import random
from typing import Any, Dict, List

from app.ai.base_provider import AIRecognitionProvider, RecognitionElements

logger = logging.getLogger(__name__)

# 预置施工要素模板（按工序类型分类）
CONSTRUCTION_TEMPLATES: Dict[str, Dict[str, List[str]]] = {
    "路基工程": {
        "process": ["路基填筑碾压", "路基开挖", "软基处理", "边坡防护施工", "排水沟施工"],
        "personnel": ["填筑组8人", "开挖组10人", "测量组3人", "压实组5人", "防护组6人"],
        "machinery": ["压路机×2,挖掘机×1,推土机×1", "挖掘机×2,自卸车×3", "平地机×1,压路机×1"],
        "materials": ["碎石土 800m³", "级配碎石 500m³", "水泥搅拌桩 C25"],
        "completion_status": ["填筑至第3层，压实度达标", "开挖完成80%", "软基处理完成", "边坡防护完成50%"],
        "issues": ["无", "局部含水量偏高，已调整碾压工艺", "边坡需加强排水"],
    },
    "路面工程": {
        "process": ["水稳基层铺筑", "沥青面层摊铺", "路缘石安装", "透层施工", "面层压实"],
        "personnel": ["摊铺组12人", "压实组6人", "测量组3人", "辅助工5人"],
        "machinery": ["摊铺机×1,压路机×2,自卸车×4", "平地机×1,洒布车×1"],
        "materials": ["水稳混合料 1200t", "沥青混合料 800t", "透层油 2000L"],
        "completion_status": ["基层铺筑完成K15+200~K15+500", "面层摊铺完成50%", "路缘石安装完成300m"],
        "issues": ["无", "局部温度偏低，已调整摊铺速度", "需注意接缝处理"],
    },
    "桥涵工程": {
        "process": ["桩基施工", "墩柱浇筑", "盖梁施工", "预制梁安装", "桥面铺装"],
        "personnel": ["桩基组8人", "钢筋组10人", "混凝土组6人", "吊装组5人"],
        "machinery": ["旋挖钻×1,吊车×1,混凝土泵车×1", "挖掘机×1,自卸车×2"],
        "materials": ["混凝土 C30 150m³", "钢筋 HRB400 20t", "模板 200m²"],
        "completion_status": ["桩基完成3根", "墩柱浇筑完成2根", "盖梁施工中", "预制梁安装完成5片"],
        "issues": ["无", "桩基施工遇孤石，已调整钻进参数", "混凝土供应需提前协调"],
    },
    "隧道工程": {
        "process": ["隧道开挖", "初期支护", "二次衬砌", "防水层施工", "仰拱填充"],
        "personnel": ["开挖组8人", "支护组6人", "衬砌组10人", "测量组3人"],
        "machinery": ["凿岩台车×1,装载机×1,出渣车×3", "湿喷机×1,衬砌台车×1"],
        "materials": ["炸药 500kg", "喷射混凝土 C25 80m³", "防水板 300m²", "二次衬砌混凝土 C30 120m³"],
        "completion_status": ["上台阶开挖进尺25m", "初期支护完成20m", "二次衬砌完成15m"],
        "issues": ["无", "围岩级别变化，已调整支护参数", "需加强通风"],
    },
}

DEFAULT_TEMPLATE = {
    "process": ["现场施工", "测量放样", "材料进场", "质量检查", "安全巡查"],
    "personnel": ["施工组8人", "技术组3人", "安全员1人"],
    "machinery": ["挖掘机×1,自卸车×2", "压路机×1,装载机×1"],
    "materials": ["砂石料 500m³", "水泥 30t"],
    "completion_status": ["按计划进行中", "完成今日施工任务", "进度正常"],
    "issues": ["无", "天气影响，已调整施工安排"],
}


class RuleEngineProvider(AIRecognitionProvider):
    """规则引擎实现

    基于影像元数据（工点/部位/采集方式）+ 预置施工要素模板，
    生成结构化识别结果。

    仅在 DEMO 模式下启用（factory 传入 demo=True）。置信度使用明显偏低且诚实的
    固定值（0.5），source 标注为 "demo"，绝不伪装成真实 AI 输出的高置信度。
    """

    def __init__(self, demo: bool = False):
        self._demo = demo
        self._provider_name = "rule_engine"

    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """基于元数据 + 模板生成识别结果"""
        logger.info("规则引擎识别(demo=%s): image=%s, metadata=%s", self._demo, image_path, metadata.get("workpoint_name"))

        # 根据工点/部位名称匹配模板
        workpoint_name = metadata.get("workpoint_name", "")
        part_name = metadata.get("part_name", "")
        search_key = f"{workpoint_name}{part_name}"

        template = DEFAULT_TEMPLATE
        matched_category = None
        for category, tmpl in CONSTRUCTION_TEMPLATES.items():
            if category in search_key or any(
                kw in search_key for kw in self._get_keywords(category)
            ):
                template = tmpl
                matched_category = category
                break

        # 从模板中随机选择要素（模拟识别结果）
        rng = random.Random(hash(image_path) % 2**32)

        # DEMO 模式：诚实标注来源为 "demo"，置信度使用明显偏低的固定值（绝不伪装真实 AI）
        source = "demo" if self._demo else "rule_engine"
        confidence = 0.5 if self._demo else 0.6

        elements = RecognitionElements(
            construction_part=part_name or workpoint_name or "未标注施工部位",
            process=rng.choice(template["process"]),
            personnel=rng.choice(template["personnel"]),
            machinery=rng.choice(template["machinery"]),
            materials=rng.choice(template["materials"]),
            completion_status=rng.choice(template["completion_status"]),
            issues=rng.choice(template["issues"]),
            confidence=confidence,
            source=source,
            ai_provider=self.get_provider_name(),
            is_demo=self._demo,
            needs_review=self._demo,  # DEMO 结果需人工复核，不应直接采信
            original_elements={
                "matched_category": matched_category,
                "metadata": metadata,
                "engine": "rule_based_v1",
                "is_demo": self._demo,
            },
        )

        logger.info("规则引擎识别完成: source=%s, confidence=%s, is_demo=%s", elements.source, elements.confidence, elements.is_demo)
        return elements

    def _get_keywords(self, category: str) -> List[str]:
        """获取分类关键词"""
        keywords_map = {
            "路基工程": ["路基", "填方", "挖方", "边坡", "排水"],
            "路面工程": ["路面", "沥青", "水稳", "基层", "面层"],
            "桥涵工程": ["桥", "涵", "桩基", "墩柱", "盖梁", "预制梁"],
            "隧道工程": ["隧道", "开挖", "支护", "衬砌"],
        }
        return keywords_map.get(category, [])

    def get_provider_name(self) -> str:
        return self._provider_name

    def is_available(self) -> bool:
        """规则引擎始终可用"""
        return True
