from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends

from ..dependencies import get_current_user
from ..storage import storage

router = APIRouter(prefix="/reports", tags=["reports"])


def _build_report(user_id: int, report_date: date) -> dict:
    subscriptions = [s for s in storage.list_subscriptions(user_id) if s["enabled"]]
    source_map = {source["id"]: source for source in storage.list_sources(include_disabled=True)}
    selected_sources = [source_map[s["source_id"]] for s in subscriptions if s["source_id"] in source_map]
    title = f"Daily Automation 日报 - {report_date.isoformat()}"
    lines = [
        f"# {title}",
        "",
        "## 中文摘要",
        "",
        "当前后端已启用多用户日报管线。AI 中文摘要服务将在抓取缓存接入后替换此占位摘要。",
        "",
        "## 已订阅信息源",
        "",
    ]
    if not selected_sources:
        lines.append("- 暂无订阅信息源。")
    else:
        for source in selected_sources:
            lines.append(f"- {source['name']} ({source['type']}, {source['category'] or 'uncategorized'})")
    summary = {
        "language": "zh",
        "ai_summary_enabled": True,
        "source_count": len(selected_sources),
        "pipeline": "cached_crawl_to_user_report",
    }
    return storage.upsert_report(user_id, report_date, title, "\n".join(lines), summary)


@router.get("/today")
def today_report(current_user: dict = Depends(get_current_user)) -> dict:
    today = date.today()
    report = storage.get_report(current_user["id"], today)
    if report is None:
        report = _build_report(current_user["id"], today)
    return report


@router.get("/{report_date}")
def get_report(report_date: date, current_user: dict = Depends(get_current_user)) -> dict:
    report = storage.get_report(current_user["id"], report_date)
    if report is None:
        report = _build_report(current_user["id"], report_date)
    return report


@router.post("/generate")
def generate_report(report_date: date | None = None, current_user: dict = Depends(get_current_user)) -> dict:
    return _build_report(current_user["id"], report_date or date.today())

