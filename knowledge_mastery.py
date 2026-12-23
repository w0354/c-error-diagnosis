from __future__ import annotations

from collections import defaultdict
from typing import Any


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
DAILY_REVIEW_LIMIT = 3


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
        attempts = sum(
            int(row.get("attempt_count") or row.get("streak") or 0)
            for row in rows
        )
        correct = sum(
            int(row.get("correct_count") or row.get("streak") or 0)
            for row in rows
        )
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
                str(row.get("last_verdict") or "")
                not in {"正确", "未重做", "历史已重做"}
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
