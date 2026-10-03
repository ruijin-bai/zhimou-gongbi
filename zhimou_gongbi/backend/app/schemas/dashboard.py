"""看板数据 Schema"""
from typing import List, Optional
from pydantic import BaseModel


class KpiData(BaseModel):
    """KPI 汇总数据"""
    today_submission_rate: float = 0.0       # 今日日报提交率
    today_log_count: int = 0                 # 今日日报条数（提交率 0 时的区分依据）
    active_workpoints: int = 0               # 在建分项数（近30天有施工记录）
    total_workpoints: int = 0                # 活跃分项总数（BOQ清单口径）
    today_personnel: int = 0                 # 当日人员投入
    pending_issues: int = 0                  # 待处理问题数
    pending_review_count: int = 0            # 待复核日报数（**全量积压口径**，不限日期）
    total_images: int = 0                    # 影像总数
    total_daily_logs: int = 0                # 日报总数


class HeatmapItem(BaseModel):
    """热力图数据项"""
    workpoint_name: str
    date: str
    status: str  # submitted / pending / missing


class SubmissionHeatmapData(BaseModel):
    """提交热力图数据"""
    items: List[HeatmapItem]
    workpoints: List[str]
    dates: List[str]


class TrendItem(BaseModel):
    """趋势数据项"""
    date: str
    progress: float
    workpoint_name: str


class ProgressTrendData(BaseModel):
    """进度趋势数据"""
    items: List[TrendItem]


class InputSummaryItem(BaseModel):
    """投入汇总数据项"""
    workpoint_name: str
    personnel: int
    machinery: int


class InputSummaryData(BaseModel):
    """投入汇总数据"""
    items: List[InputSummaryItem]


class IssueItem(BaseModel):
    """问题数据项"""
    category: str
    count: int


class IssuesDistributionData(BaseModel):
    """问题分布数据"""
    items: List[IssueItem]


class WorkpointSummaryItem(BaseModel):
    """分项汇总数据项"""
    workpoint_id: str
    workpoint_name: str
    today_log_status: str
    total_logs: int
    submitted_count: int
    pending_count: int


class WorkpointSummaryData(BaseModel):
    """分项日报汇总数据"""
    items: List[WorkpointSummaryItem]
