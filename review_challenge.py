from __future__ import annotations

import html
from typing import Any

import pandas as pd


CHALLENGE_LIMIT = 3


def build_review_queue(review_dataframe: pd.DataFrame) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for _, row in review_dataframe.iterrows():
        student_code = str(row.get("student_code") or "").strip()
        correct_code = str(row.get("correct_code") or "").strip()
        raw_streak = row.get("连续通过")
        streak = 0 if pd.isna(raw_streak) else int(raw_streak)
        if not student_code or not correct_code:
            continue
        items.append(
            {
                "uuid": str(row.get("数据库ID") or "").strip(),
                "display_id": str(row.get("显示编号") or "").strip(),
                "category": str(row.get("它判的类别") or "").strip(),
                "knowledge": str(row.get("知识点") or "").strip(),
                "problem_text": str(row.get("problem_text") or "").strip(),
                "student_code": student_code,
                "correct_code": correct_code,
                "review_reason": str(row.get("复习原因") or "").strip(),
                "streak": streak,
                "next_review": str(row.get("下次复习") or "").strip(),
            }
        )
        if len(items) >= CHALLENGE_LIMIT:
            break
    return items


def summarize_challenge(state: dict[str, Any]) -> dict[str, int]:
    queue = state.get("queue") or []
    results = state.get("results") or []
    attempts = state.get("attempts") or []
    return {
        "total": len(queue),
        "completed": len(results),
        "first_try_correct": sum(
            1 for item in results if item.get("first_try")
        ),
        "attempts": len(attempts),
    }


def build_challenge_header_html(state: dict[str, Any]) -> str:
    queue = state.get("queue") or []
    results = state.get("results") or []
    index = int(state.get("index") or 0)
    completed = bool(state.get("completed"))
    completed_count = len(results)
    total = len(queue)
    theme = str(state.get("theme") or "blue")
    if theme == "amber":
        outer_border = "rgba(245,158,11,.38)"
        outer_background = (
            "linear-gradient(135deg,"
            "rgba(245,158,11,.20),rgba(249,115,22,.10),rgba(251,191,36,.08))"
        )
        current_background = "rgba(245,158,11,.20)"
        current_border = "#f59e0b"
    else:
        outer_border = "rgba(99,102,241,.28)"
        outer_background = (
            "linear-gradient(135deg,"
            "rgba(37,99,235,.14),rgba(124,58,237,.10),rgba(20,184,166,.10))"
        )
        current_background = "rgba(59,130,246,.16)"
        current_border = "#3b82f6"

    stage_blocks = []
    for position, item in enumerate(queue):
        if position < completed_count:
            background = "rgba(34,197,94,.16)"
            border = "#22c55e"
            icon = "✓"
            status = "已通关"
            opacity = "1"
        elif position == index and not completed:
            background = current_background
            border = current_border
            icon = str(position + 1)
            status = "当前关"
            opacity = "1"
        else:
            background = "rgba(148,163,184,.10)"
            border = "rgba(148,163,184,.35)"
            icon = str(position + 1)
            status = "待完成"
            opacity = ".68"
        display_id = html.escape(str(item.get("display_id") or "未编号"))
        stage_blocks.append(
            '<div style="display:flex;flex-direction:column;align-items:center;'
            f"gap:6px;min-width:0;opacity:{opacity};\">"
            '<div style="display:flex;align-items:center;justify-content:center;'
            "width:40px;height:40px;border-radius:50%;font-weight:800;"
            f"font-family:system-ui,sans-serif;background:{background};"
            f'border:2px solid {border};">{icon}</div>'
            '<span style="font-size:.78rem;font-weight:700;white-space:nowrap;">'
            f"{display_id}</span>"
            '<span style="font-size:.70rem;opacity:.68;white-space:nowrap;">'
            f"{status}</span>"
            "</div>"
        )

    base_title = str(state.get("title") or "今日复习闯关")
    base_subtitle = str(
        state.get("subtitle")
        or "根据重做结果和间隔复习计划，一关一关完成原题重做"
    )
    if completed:
        title = f"{base_title} · 本轮完成"
        subtitle = "本轮通关记录已保存到错题库与重做历史"
        progress_text = f"已完成 {completed_count} / {total}"
    elif total == 0:
        title = base_title
        subtitle = "今天没有到期的可练习题目，明天会根据重做历史继续安排"
        progress_text = "今日无到期题"
    else:
        title = base_title
        subtitle = base_subtitle
        progress_text = f"今日重点 {total} 题"
    return (
        f'<div style="border:1px solid {outer_border};border-radius:18px;'
        f"padding:20px 22px;background:{outer_background};"
        "box-shadow:0 10px 28px rgba(30,64,175,.08);"
        'font-family:system-ui,sans-serif;">'
        '<div style="display:flex;align-items:flex-start;justify-content:'
        'space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px;">'
        "<div>"
        '<div style="font-size:.72rem;letter-spacing:.12em;opacity:.58;'
        'font-weight:800;">TODAY REVIEW CHALLENGE</div>'
        '<div style="font-size:1.45rem;font-weight:800;margin-top:3px;">'
        f"{title}</div>"
        '<div style="font-size:.85rem;opacity:.72;margin-top:4px;">'
        f"{subtitle}</div>"
        "</div>"
        '<div style="padding:6px 12px;border-radius:999px;'
        "background:rgba(255,255,255,.55);"
        "border:1px solid rgba(99,102,241,.18);"
        'font-size:.82rem;font-weight:700;">'
        f"{progress_text}</div>"
        "</div>"
        '<div style="display:grid;'
        f"grid-template-columns:repeat({max(total, 1)},minmax(0,1fr));"
        'gap:10px;align-items:start;">'
        + "".join(stage_blocks)
        + "</div>"
        "</div>"
    )

