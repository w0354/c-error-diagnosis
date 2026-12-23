from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any


REVIEW_INTERVALS = (1, 3, 7, 14, 30)
DAILY_REVIEW_LIMIT = 3
KNOWLEDGE_NAMES = {
    "K01": "程序结构与预处理",
    "K02": "变量定义与声明",
    "K03": "数据类型与转换",
    "K04": "运算符与表达式",
    "K05": "输入输出",
    "K06": "选择结构",
    "K07": "循环结构",
    "K08": "一维/二维数组",
    "K09": "字符数组与字符串",
    "K10": "函数与参数传递",
    "K11": "变量初始化与作用域",
    "K12": "指针基础",
    "K13": "指针与数组、字符串",
    "K14": "结构体、共用体、链表、枚举",
    "K15": "文件操作",
}


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.strptime(text[:10], "%Y-%m-%d").replace(
                    hour=12,
                    tzinfo=timezone.utc,
                )
            except ValueError:
                return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_completed_status(value: Any) -> bool:
    text = str(value or "").strip()
    return bool(text) and text not in {"未重做", "None", "nan", "NaN"}


def build_review_schedule(
    records: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = _parse_datetime(now) or datetime.now(timezone.utc)
    attempts_by_record: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for attempt in attempts:
        record_uuid = str(attempt.get("record_uuid") or "").strip()
        if record_uuid:
            attempts_by_record[record_uuid].append(attempt)

    category_frequencies: dict[str, int] = defaultdict(int)
    for record in records:
        category = str(record.get("category") or "").strip()
        if category:
            category_frequencies[category] += 1

    schedule: list[dict[str, Any]] = []
    for record in records:
        uuid = str(record.get("uuid") or "").strip()
        history = sorted(
            attempts_by_record.get(uuid, []),
            key=lambda item: _parse_datetime(item.get("created_at"))
            or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
        history = [item for item in history if _parse_datetime(item.get("created_at"))]
        latest = history[0] if history else None
        latest_verdict = str(latest.get("verdict") or "").strip() if latest else ""

        streak = 0
        for attempt in history:
            if str(attempt.get("verdict") or "").strip() == "正确":
                streak += 1
            else:
                break

        last_time = _parse_datetime(latest.get("created_at")) if latest else None
        fallback_completed = not history and _is_completed_status(
            record.get("redo_status")
        )
        if fallback_completed:
            last_time = _parse_datetime(record.get("date_label"))
            streak = 1

        if not history and not fallback_completed:
            due_now = True
            reason = "从未重做"
            interval_days = 0
            due_at = now
            base_priority = 72
        elif latest_verdict and latest_verdict != "正确":
            due_now = True
            reason = f"上次重做{latest_verdict}"
            interval_days = 0
            due_at = now
            base_priority = 98 if latest_verdict == "错误" else 86
        else:
            if not history and fallback_completed:
                reason_prefix = "历史已重做"
            else:
                reason_prefix = f"连续通过{streak}次"
            interval_days = REVIEW_INTERVALS[
                min(max(streak - 1, 0), len(REVIEW_INTERVALS) - 1)
            ]
            last_time = last_time or now
            due_at = last_time + timedelta(days=interval_days)
            due_now = now >= due_at
            base_priority = 62
            if due_now:
                reason = f"{reason_prefix}，间隔到期"
            else:
                remaining = max(1, (due_at - now).days + 1)
                reason = f"{reason_prefix}，{remaining}天后到期"

        overdue_days = max(0, (now - due_at).days) if due_now else 0
        frequency_bonus = min(category_frequencies[str(record.get("category") or "").strip()], 8) * 3
        streak_bonus = max(0, 4 - min(streak, 4)) * 2
        overdue_bonus = min(overdue_days, 7) * 2
        priority = base_priority + frequency_bonus + streak_bonus + overdue_bonus

        schedule.append(
            {
                **record,
                "last_verdict": latest_verdict
                or ("历史已重做" if fallback_completed else "未重做"),
                "streak": streak,
                "interval_days": interval_days,
                "last_attempt_at": last_time.isoformat() if last_time else "",
                "due_at": due_at.isoformat() if due_at else "",
                "due_now": due_now,
                "overdue_days": overdue_days,
                "priority": priority,
                "review_reason": reason,
                "was_attempted": bool(history) or fallback_completed,
                "attempt_count": len(history) + (1 if fallback_completed else 0),
                "correct_count": sum(
                    1
                    for attempt in history
                    if str(attempt.get("verdict") or "").strip() == "正确"
                )
                + (1 if fallback_completed else 0),
            }
        )
    return schedule


def select_daily_review(
    schedule: list[dict[str, Any]],
    *,
    limit: int = DAILY_REVIEW_LIMIT,
    eligible_only: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    due = [
        row
        for row in schedule
        if row.get("due_now") and row.get("category")
        and (
            not eligible_only
            or (
                str(row.get("student_code") or "").strip()
                and str(row.get("correct_code") or "").strip()
            )
        )
    ]
    due.sort(
        key=lambda row: (
            -int(row.get("priority") or 0),
            str(row.get("due_at") or ""),
            str(row.get("display_id") or ""),
        )
    )

    selected: list[dict[str, Any]] = []
    used_categories: set[str] = set()
    for row in due:
        if len(selected) >= limit:
            break
        category = str(row.get("category") or "")
        if category in used_categories:
            continue
        selected.append(row)
        used_categories.add(category)

    for row in due:
        if len(selected) >= limit:
            break
        if row not in selected:
            selected.append(row)

    return selected, max(0, len(due) - len(selected))


def build_mastery_summary(schedule: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in schedule:
        knowledge = str(row.get("knowledge") or "").strip()
        code = knowledge[:3]
        if code in KNOWLEDGE_NAMES:
            grouped[code].append(row)

    summaries: list[dict[str, Any]] = []
    for code, name in sorted(KNOWLEDGE_NAMES.items()):
        rows = grouped.get(code, [])
        attempts = sum(int(row.get("attempt_count") or 0) for row in rows)
        correct = sum(int(row.get("correct_count") or 0) for row in rows)
        max_streak = max((int(row.get("streak") or 0) for row in rows), default=0)
        due_count = sum(
            1
            for row in rows
            if row.get("due_now")
            and str(row.get("student_code") or "").strip()
            and str(row.get("correct_code") or "").strip()
        )
        eligible_count = sum(
            1
            for row in rows
            if str(row.get("student_code") or "").strip()
            and str(row.get("correct_code") or "").strip()
        )

        if attempts == 0:
            score = 0
            status = "未练习"
        else:
            correct_rate = correct / attempts
            score = round(
                100
                * (
                    0.55 * min(max_streak, 4) / 4
                    + 0.45 * correct_rate
                )
            )
            if any(
                str(row.get("last_verdict") or "") not in {"正确", "未重做", "历史已重做"}
                for row in rows
            ):
                score -= 10
            score = max(0, min(100, score - min(10, due_count * 2)))
            if score >= 75 and max_streak >= 3:
                status = "已掌握"
            elif score >= 45 or max_streak >= 2:
                status = "巩固中"
            else:
                status = "待加强"

        summaries.append(
            {
                "code": code,
                "name": name,
                "record_count": len(rows),
                "attempt_count": attempts,
                "correct_count": correct,
                "max_streak": max_streak,
                "due_count": due_count,
                "eligible_count": eligible_count,
                "mastery_score": score,
                "status": status,
            }
        )
    return summaries


def select_targeted_review(
    schedule: list[dict[str, Any]],
    knowledge_code: str,
    *,
    limit: int = DAILY_REVIEW_LIMIT,
) -> list[dict[str, Any]]:
    code = str(knowledge_code or "").strip()[:3]
    eligible = [
        row
        for row in schedule
        if str(row.get("knowledge") or "").strip().startswith(code)
        and row.get("category")
        and str(row.get("student_code") or "").strip()
        and str(row.get("correct_code") or "").strip()
    ]
    eligible.sort(
        key=lambda row: (
            -int(row.get("priority") or 0),
            int(row.get("streak") or 0),
            0 if row.get("due_now") else 1,
            str(row.get("display_id") or ""),
        )
    )
    return eligible[: max(0, limit)]
