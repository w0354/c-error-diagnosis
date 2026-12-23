from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from knowledge_mastery import KNOWLEDGE_NAMES, select_targeted_review
from mixed_quiz import build_mixed_quiz
from validator import CATS, KNOWLEDGE


SCHEMA_VERSION = 4
MAX_PLAN_DAYS = 7
DAY_TASK_CAPACITY = 2
OBJECTIVE_PASS_RATIO = 0.8
OBJECTIVE_QUIZ_SIZE = 5
PLAN_ADJUSTMENT_LIMIT = 12
MODE_LABELS = {
    "strengthen": "专项加强",
    "balanced": "专项与测验交替",
    "consolidate": "小测巩固",
}
KNOWLEDGE_KEYWORDS = {
    "K01": ["程序结构", "预处理", "头文件"],
    "K02": ["变量定义", "变量声明", "命名规则"],
    "K03": ["数据类型", "类型转换"],
    "K04": ["运算符", "表达式", "整数除法", "除零"],
    "K05": ["输入输出", "scanf", "printf", "格式符"],
    "K06": ["选择结构", "分支", "switch"],
    "K07": ["循环", "for", "while"],
    "K08": ["数组", "下标"],
    "K09": ["字符串", "字符数组"],
    "K10": ["函数", "参数传递", "返回值"],
    "K11": ["变量未初始化", "未初始化", "初始化", "作用域"],
    "K12": ["指针基础", "指针"],
    "K13": ["指针与数组", "指针遍历", "指针"],
    "K14": ["结构体", "共用体", "链表", "枚举"],
    "K15": ["文件操作", "文件", "fopen"],
}
KNOWLEDGE_CARDS = {
    "K01": [
        "`#include`、`#define` 是预处理指令，通常写在程序开头。",
        "`main` 是程序入口；函数体的花括号必须成对。",
        "写完语句检查分号，避免把中文符号混进代码。",
    ],
    "K02": [
        "变量先声明再使用，名字由字母、数字和下划线组成，不能以数字开头。",
        "同一作用域内不要重复定义变量，变量名不要和函数名冲突。",
        "检查变量作用域：局部变量只在大括号内部有效。",
    ],
    "K03": [
        "`int`、`float`、`double`、`char` 的表示范围和输入输出格式不同。",
        "赋值给范围更小的类型可能截断；必要时使用强制类型转换。",
        "`%d` 对应整数，`%f` 对应浮点数，`%c` 对应字符。",
    ],
    "K04": [
        "算术、关系、逻辑运算符都有优先级和结合性，复杂表达式要加括号。",
        "区分赋值 `=` 和判断相等 `==`。",
        "两个整数相除结果仍是整数；除数不能为 0。",
    ],
    "K05": [
        "`scanf` 读取普通变量时通常需要取地址符 `&`，字符数组名除外。",
        "`scanf` 和 `printf` 的格式符必须与变量类型匹配。",
        "检查参数个数、逗号和输入输出顺序。",
    ],
    "K06": [
        "`if` 的条件应是比较或逻辑表达式，不是赋值。",
        "检查 `if/else` 分支和花括号覆盖范围。",
        "`switch` 中注意 `break` 和 `default`。",
    ],
    "K07": [
        "循环要有初值、判断条件和更新语句三部分。",
        "检查 `<` 与 `<=` 是否导致少循环一次或多循环一次。",
        "循环变量要在进入循环前定义并初始化，避免死循环。",
    ],
    "K08": [
        "长度为 n 的数组下标范围是 0 到 n-1。",
        "检查循环条件是否访问了 `a[n]` 等越界位置。",
        "数组定义后长度固定，不能整体赋值。",
    ],
    "K09": [
        "字符数组保存字符串时需要以 `\\0` 结束。",
        "比较字符串内容用 `strcmp`，不能用 `==` 比较两个字符数组。",
        "使用 `strlen/strcpy/strcat` 前确认空间足够并包含 `<string.h>`。",
    ],
    "K10": [
        "函数先定义或声明再调用，实参的个数和类型要与形参匹配。",
        "返回类型不是 `void` 时，每条执行路径都要有 `return`。",
        "区分值传递和地址传递，函数名不能和普通变量同名。",
    ],
    "K11": [
        "局部变量未初始化时值是不确定的，参与运算前必须先赋初值。",
        "累加器在循环前初始化为 0，计数器按需要初始化。",
        "检查变量的作用域，离开大括号后不能再使用局部变量。",
    ],
    "K12": [
        "指针必须先指向有效内存或对象，再使用 `*p` 解引用。",
        "区分 `p`（地址）、`*p`（内容）和 `&x`（取地址）。",
        "不要解引用野指针、空指针或未初始化的指针。",
    ],
    "K13": [
        "数组名通常表示首元素地址，指针可以用 `p[i]` 或 `*(p+i)` 访问。",
        "指针移动不能超出数组范围。",
        "遍历字符串时到达 `\\0` 就要停止。",
    ],
    "K14": [
        "结构体成员用 `.` 访问，结构体指针用 `->` 访问。",
        "结构体定义要完整；使用指针前要让它指向有效对象。",
        "链表连接前先保存后继指针，避免丢失链表。",
    ],
    "K15": [
        "`fopen` 可能失败，打开后必须检查返回值是否为 `NULL`。",
        "`fopen` 与 `fclose` 成对出现，读写模式要与操作匹配。",
        "`fscanf/fprintf` 的格式符和参数类型要正确。",
    ],
}
CHINESE_DAYS = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_days(text: str) -> int | None:
    match = re.search(r"(\d+)\s*(?:天|日)", text)
    if match:
        return max(1, min(MAX_PLAN_DAYS, int(match.group(1))))
    match = re.search(r"([一二两三四五六七])\s*(?:天|日)", text)
    if match:
        return CHINESE_DAYS[match.group(1)]
    return None


def _parse_target_codes(text: str) -> list[str]:
    codes: set[str] = set()
    for number in re.findall(
        r"(?<![A-Za-z0-9])K(0[1-9]|1[0-5])(?![0-9])",
        text,
        flags=re.IGNORECASE,
    ):
        codes.add("K" + number.zfill(2))
    for code, name in KNOWLEDGE_NAMES.items():
        if name in text or any(
            keyword in text for keyword in KNOWLEDGE_KEYWORDS.get(code, [])
        ):
            codes.add(code)
    return sorted(codes)


def parse_learning_goal(text: str) -> dict[str, Any]:
    raw_text = str(text or "").strip()
    return {
        "days": _parse_days(raw_text),
        "knowledge_codes": _parse_target_codes(raw_text),
        "raw_text": raw_text,
    }


def knowledge_label(value: Any) -> str:
    code = str(value or "").strip()[:3]
    if code in KNOWLEDGE_NAMES:
        return f"{code}｜{KNOWLEDGE_NAMES[code]}"
    return str(value or "").strip()


def _knowledge_labels(codes: list[str]) -> list[str]:
    return [knowledge_label(code) for code in codes]


def knowledge_card(code: str) -> dict[str, Any]:
    normalized = str(code or "").strip().upper()
    return {
        "code": normalized,
        "name": KNOWLEDGE_NAMES.get(normalized, ""),
        "bullets": list(KNOWLEDGE_CARDS.get(normalized, [])),
    }


def summarize_objective_results(
    questions: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate real quiz answers by knowledge point for plan branching."""
    result_map = {
        str(item.get("question_id") or ""): item for item in results or []
    }
    grouped: dict[str, dict[str, int]] = {}
    for question in questions or []:
        code = str(question.get("knowledge") or "").strip()[:3].upper()
        if code not in KNOWLEDGE_NAMES:
            continue
        result = result_map.get(str(question.get("id") or "")) or {}
        bucket = grouped.setdefault(code, {"correct": 0, "total": 0})
        bucket["total"] += 1
        if result.get("correct"):
            bucket["correct"] += 1
    summary: dict[str, dict[str, Any]] = {}
    for code, bucket in grouped.items():
        total = bucket["total"]
        accuracy = round(bucket["correct"] / total, 4) if total else 0.0
        summary[code] = {
            "correct": bucket["correct"],
            "total": total,
            "accuracy": accuracy,
            "passed": accuracy >= OBJECTIVE_PASS_RATIO,
        }
    return summary


def _latest_objective_results(
    plan: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for day_obj in plan.get("days") or []:
        day_number = int(day_obj.get("day") or 0)
        for task in day_obj.get("tasks") or []:
            if task.get("status") != "已完成":
                continue
            objective_results = task.get("objective_results") or {}
            if not isinstance(objective_results, dict):
                continue
            for code, stat in objective_results.items():
                normalized = str(code or "").strip().upper()
                if normalized not in KNOWLEDGE_NAMES or not isinstance(stat, dict):
                    continue
                latest[normalized] = {
                    **stat,
                    "day": day_number,
                    "task_id": task.get("id", ""),
                    "completed_at": task.get("completed_at", ""),
                }
    return latest


def _assign_focus_codes(codes: list[str], days: int) -> list[list[str]]:
    if not codes:
        return [[] for _ in range(days)]
    if len(codes) >= days:
        base, extra = divmod(len(codes), days)
        groups: list[list[str]] = []
        cursor = 0
        for index in range(days):
            size = base + (1 if index < extra else 0)
            groups.append(codes[cursor : cursor + size])
            cursor += size
        return groups
    groups = [[code] for code in codes]
    while len(groups) < days:
        groups.append(list(codes))
    return groups


def _attempts_by_record(
    redo_attempts: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for attempt in redo_attempts or []:
        record_uuid = str(attempt.get("record_uuid") or "").strip()
        if record_uuid:
            grouped[record_uuid].append(attempt)
    for attempts in grouped.values():
        attempts.sort(
            key=lambda item: _parse_datetime(item.get("created_at"))
            or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
    return grouped


def _target_rows(
    schedule: list[dict[str, Any]],
    target_codes: set[str],
) -> list[dict[str, Any]]:
    rows = []
    for row in schedule or []:
        knowledge_code = str(row.get("knowledge") or "").strip()[:3]
        if knowledge_code not in target_codes:
            continue
        if str(row.get("category") or "").strip() not in CATS:
            continue
        if not str(row.get("uuid") or "").strip():
            continue
        rows.append(row)
    return rows


def _wrong_streak(
    rows: list[dict[str, Any]],
    attempts_by_record: dict[str, list[dict[str, Any]]],
) -> int:
    maximum = 0
    for row in rows:
        history = attempts_by_record.get(str(row.get("uuid") or ""), [])
        streak = 0
        for attempt in history:
            verdict = str(attempt.get("verdict") or "").strip()
            if verdict == "正确":
                break
            if verdict:
                streak += 1
        maximum = max(maximum, streak)
    return maximum


def assess_profile(
    target_codes: list[str],
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    redo_attempts: list[dict[str, Any]],
    objective_history: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    mastery_by_code = {
        str(item.get("code") or "").strip(): item
        for item in mastery_summary or []
    }
    target_rows = _target_rows(schedule, set(target_codes))
    attempts_by_record = _attempts_by_record(redo_attempts)
    objective_history = objective_history or {}
    passed_codes = {
        code
        for code, stat in objective_history.items()
        if code in target_codes and stat.get("passed")
    }
    failed_codes = [
        code
        for code in target_codes
        if code in objective_history and not objective_history[code].get("passed")
    ]

    mastery_values = [
        int((mastery_by_code.get(code) or {}).get("mastery_score") or 0)
        for code in target_codes
    ]
    average_mastery = (
        sum(mastery_values) / len(mastery_values)
        if mastery_values
        else 0
    )
    max_wrong_streak = _wrong_streak(target_rows, attempts_by_record)
    latest_wrong = False
    for row in target_rows:
        history = attempts_by_record.get(str(row.get("uuid") or ""), [])
        if not history:
            continue
        latest_verdict = str(history[0].get("verdict") or "").strip()
        if latest_verdict and latest_verdict != "正确":
            latest_wrong = True
            break
    recent_wrong = max_wrong_streak >= 2
    all_objective_passed = bool(target_codes) and all(
        code in passed_codes for code in target_codes
    )

    if recent_wrong or average_mastery < 45 or failed_codes:
        mode = "strengthen"
        label = MODE_LABELS[mode]
        if failed_codes:
            reason = (
                "上次客观题未达标（"
                + "、".join(failed_codes)
                + f"）：次日先安排速查和同类客观题，正确率达到 "
                f"{int(OBJECTIVE_PASS_RATIO * 100)}% 再进入整码或综合小测。"
            )
        elif recent_wrong:
            reason = (
                f"检测到最近连续答错（最长连续 {max_wrong_streak} 次）："
                "优先安排专项复习和到期重做，混合小测后置。"
            )
        else:
            reason = (
                f"目标知识点平均掌握度偏低（{average_mastery:.0f}）："
                "优先安排专项复习和到期重做，混合小测后置。"
            )
    elif all_objective_passed and average_mastery >= 75 and not latest_wrong:
        mode = "consolidate"
        label = MODE_LABELS[mode]
        reason = (
            f"目标知识点客观题已通过且平均掌握度 {average_mastery:.0f}："
            "减少基础复习，增加整码应用和综合小测权重。"
        )
    else:
        mode = "balanced"
        label = MODE_LABELS[mode]
        reason = (
            f"目标知识点平均掌握度 {average_mastery:.0f}："
            "每天先速查和客观题，通过后再加入整码应用或综合小测。"
        )

    def code_priority(code: str) -> tuple[int, int, str]:
        row = mastery_by_code.get(code) or {}
        code_rows = [
            item
            for item in target_rows
            if str(item.get("knowledge") or "").strip()[:3] == code
        ]
        streak = _wrong_streak(code_rows, attempts_by_record)
        return (
            int(row.get("mastery_score") or 0),
            -streak,
            code,
        )

    weak_codes = sorted(target_codes, key=code_priority)
    return {
        "mode": mode,
        "label": label,
        "reason": reason,
        "average_mastery": round(average_mastery, 1),
        "recent_wrong": recent_wrong,
        "latest_wrong": latest_wrong,
        "max_wrong_streak": max_wrong_streak,
        "weak_codes": weak_codes,
        "objective_passed_codes": sorted(passed_codes),
        "objective_failed_codes": sorted(failed_codes),
    }


def _due_rows(
    schedule: list[dict[str, Any]],
    target_codes: set[str],
) -> list[dict[str, Any]]:
    rows = [
        row
        for row in _target_rows(schedule, target_codes)
        if row.get("due_now")
        and str(row.get("student_code") or "").strip()
        and str(row.get("correct_code") or "").strip()
        and str(row.get("display_id") or "").strip()
    ]
    rows.sort(
        key=lambda row: (
            -int(row.get("priority") or 0),
            str(row.get("due_at") or ""),
            str(row.get("display_id") or ""),
        )
    )
    return rows


def _new_task_id(
    plan_id: str,
    day: int,
    candidate: dict[str, Any],
) -> str:
    seed = "|".join(
        [
            str(plan_id),
            str(day),
            str(candidate.get("kind") or ""),
            str(candidate.get("signature") or ""),
            _now_iso(),
        ]
    )
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
    return f"d{day}-{candidate.get('kind', 'task')}-{digest}"


def _materialize_task(
    plan: dict[str, Any],
    day: int,
    candidate: dict[str, Any],
    profile: dict[str, Any],
) -> dict[str, Any]:
    kind = str(candidate.get("kind") or "")
    return {
        "id": _new_task_id(str(plan.get("plan_id") or ""), day, candidate),
        "day": day,
        "kind": kind,
        "kind_label": str(candidate.get("kind_label") or ""),
        "title": str(candidate.get("title") or "学习任务"),
        "description": str(candidate.get("description") or ""),
        "quiz_role": str(candidate.get("quiz_role") or ""),
        "quiz_size": int(candidate.get("quiz_size") or 0),
        "knowledge_codes": list(candidate.get("knowledge_codes") or []),
        "knowledge_labels": _knowledge_labels(
            list(candidate.get("knowledge_codes") or [])
        ),
        "record_uuids": list(candidate.get("record_uuids") or []),
        "record_display_ids": list(candidate.get("record_display_ids") or []),
        "signature": str(candidate.get("signature") or ""),
        "reason": str(candidate.get("reason") or profile.get("reason") or ""),
        "profile_mode": str(profile.get("mode") or ""),
        "status": "待完成",
        "started_at": "",
        "completed_at": "",
        "completed_record_uuids": [],
        "progress": "",
        "result_summary": "",
        "objective_results": {},
    }


def _fill_pending_tasks(
    plan: dict[str, Any],
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    redo_attempts: list[dict[str, Any]],
) -> None:
    target_codes = list(plan.get("target_codes") or [])
    total_days = int(plan.get("days_total") or 1)
    objective_history = _latest_objective_results(plan)
    passed_codes = {
        code
        for code, stat in objective_history.items()
        if stat.get("passed")
    }
    failed_codes = {
        code
        for code, stat in objective_history.items()
        if not stat.get("passed")
    }
    failed_day_by_code = {
        code: int(stat.get("day") or 0)
        for code, stat in objective_history.items()
        if not stat.get("passed")
    }

    profile = assess_profile(
        target_codes,
        schedule,
        mastery_summary,
        redo_attempts,
        objective_history,
    )
    plan["mode"] = profile["mode"]
    plan["mode_label"] = profile["label"]
    plan["profile"] = profile
    plan["adjusted_at"] = _now_iso()

    kept_by_day: dict[int, list[dict[str, Any]]] = {}
    open_slots_by_day: dict[int, int] = {}
    used_due_uuids: set[str] = set()
    for day_obj in plan.get("days") or []:
        day_number = int(day_obj.get("day") or 1)
        kept = [
            task
            for task in (day_obj.get("tasks") or [])
            if task.get("status") in {"已完成", "进行中"}
        ]
        kept_by_day[day_number] = kept
        open_slots_by_day[day_number] = max(
            0,
            DAY_TASK_CAPACITY - len(kept),
        )
        for task in kept:
            if task.get("kind") == "due_review":
                used_due_uuids.update(task.get("record_uuids") or [])

    reinforce_by_day: dict[int, list[str]] = defaultdict(list)
    for code in sorted(
        failed_codes,
        key=lambda item: (failed_day_by_code.get(item, 0), item),
    ):
        next_days = [
            day_number
            for day_number in range(
                failed_day_by_code.get(code, 0) + 1,
                total_days + 1,
            )
            if open_slots_by_day.get(day_number, 0) > 0
        ]
        if next_days:
            reinforce_by_day[next_days[0]].append(code)

    due_rows = _due_rows(schedule, set(target_codes))
    mastery_by_code = {
        str(item.get("code") or "").strip(): item
        for item in mastery_summary or []
    }
    quiz_count_cache: dict[tuple[tuple[str, ...], int], int] = {}

    def quiz_count(codes: list[str], size: int) -> int:
        normalized = tuple(sorted(set(codes)))
        key = (normalized, int(size))
        if key not in quiz_count_cache:
            questions = build_mixed_quiz(
                schedule,
                mastery_summary,
                size=int(size),
                allowed_knowledge_codes=set(normalized),
            )
            quiz_count_cache[key] = len(questions)
        return quiz_count_cache[key]

    def pick_due(
        allowed_codes: list[str],
        day_uuids: set[str],
    ) -> dict[str, Any] | None:
        allowed = set(allowed_codes)
        available = [
            row
            for row in due_rows
            if str(row.get("knowledge") or "").strip()[:3] in allowed
            and str(row.get("uuid") or "").strip() not in used_due_uuids
            and str(row.get("uuid") or "").strip() not in day_uuids
        ]
        group = available[:3]
        if not group:
            return None
        record_uuids = [str(row.get("uuid") or "") for row in group]
        display_ids = [
            str(row.get("display_id") or "").strip() for row in group
        ]
        codes = sorted(
            {
                str(row.get("knowledge") or "").strip()[:3]
                for row in group
                if str(row.get("knowledge") or "").strip()[:3]
            }
        )
        used_due_uuids.update(record_uuids)
        return {
            "kind": "due_review",
            "kind_label": "到期重做",
            "title": "到期错题重做",
            "description": "重做到期记录：" + "、".join(display_ids),
            "knowledge_codes": codes,
            "record_uuids": record_uuids,
            "record_display_ids": display_ids,
            "signature": "due:" + "|".join(sorted(record_uuids)),
            "reason": "到期错题优先：先处理已经到复习日期的记录。",
        }

    def pick_targeted(
        allowed_codes: list[str],
        day_uuids: set[str],
    ) -> dict[str, Any] | None:
        allowed = set(allowed_codes)
        ordered_codes = [
            code
            for code in (profile.get("weak_codes") or allowed_codes)
            if code in allowed
        ]
        for code in ordered_codes:
            rows = [
                row
                for row in select_targeted_review(schedule, code, limit=3)
                if str(row.get("uuid") or "").strip() not in day_uuids
            ]
            if not rows:
                continue
            record_uuids = [str(row.get("uuid") or "") for row in rows]
            display_ids = [
                str(row.get("display_id") or "").strip() for row in rows
            ]
            mastery = mastery_by_code.get(code) or {}
            return {
                "kind": "targeted_review",
                "kind_label": "专项复习",
                "title": f"{knowledge_label(code)} 专项复习",
                "description": "专项重做：" + "、".join(display_ids),
                "knowledge_codes": [code],
                "record_uuids": record_uuids,
                "record_display_ids": display_ids,
                "signature": "targeted:"
                + code
                + ":"
                + "|".join(sorted(record_uuids)),
                "reason": (
                    f"该知识点掌握度 {mastery.get('mastery_score', 0)}"
                    f"（{mastery.get('status', '未练习')}），安排专项巩固。"
                ),
            }
        return None

    def objective_candidate(codes: list[str]) -> dict[str, Any] | None:
        if (
            not codes
            or quiz_count(codes, OBJECTIVE_QUIZ_SIZE)
            < OBJECTIVE_QUIZ_SIZE
        ):
            return None
        labels = "、".join(codes)
        return {
            "kind": "mixed_quiz",
            "kind_label": "客观题热身",
            "quiz_role": "objective",
            "quiz_size": OBJECTIVE_QUIZ_SIZE,
            "title": f"客观题热身（{labels}）",
            "description": (
                f"目标知识点 {labels} · 判断/选择/找错/填空 · 共 "
                f"{OBJECTIVE_QUIZ_SIZE} 题"
            ),
            "knowledge_codes": list(codes),
            "record_uuids": [],
            "record_display_ids": [],
            "signature": "objective:" + ",".join(sorted(codes)),
            "reason": (
                "这个知识点还没有通过客观题检验；先做同类客观题，"
                f"正确率达到 {int(OBJECTIVE_PASS_RATIO * 100)}%"
                f"（即 {int(OBJECTIVE_QUIZ_SIZE * OBJECTIVE_PASS_RATIO)}/"
                f"{OBJECTIVE_QUIZ_SIZE}）后才进入整码或综合小测。"
            ),
        }

    def comprehensive_candidate(codes: list[str]) -> dict[str, Any] | None:
        if not codes or quiz_count(codes, 6) <= 0:
            return None
        labels = "、".join(_knowledge_labels(codes))
        return {
            "kind": "mixed_quiz",
            "kind_label": "综合混合小测",
            "quiz_role": "comprehensive",
            "quiz_size": 6,
            "title": "综合混合小测",
            "description": f"综合检验：{labels}（最多 6 题）",
            "knowledge_codes": list(codes),
            "record_uuids": [],
            "record_display_ids": [],
            "signature": "comprehensive:" + ",".join(sorted(codes)),
            "reason": "这些知识点客观题已通过，用综合小测检验迁移应用。",
        }

    for day_obj in plan.get("days") or []:
        day_number = int(day_obj.get("day") or 1)
        focus_codes = list(day_obj.get("focus_codes") or [])
        reinforce_codes = reinforce_by_day.get(day_number, [])
        day_codes = list(
            dict.fromkeys(focus_codes + reinforce_codes)
        )
        day_obj["reinforce_codes"] = reinforce_codes
        day_obj["knowledge_cards"] = [
            knowledge_card(code) for code in day_codes
        ]

        kept = kept_by_day.get(day_number, [])
        day_tasks = list(kept)
        used_kinds = {str(task.get("kind") or "") for task in kept}
        day_uuids = {
            str(record_uuid).strip()
            for task in kept
            for record_uuid in (task.get("record_uuids") or [])
            if str(record_uuid).strip()
        }
        open_slots = open_slots_by_day.get(day_number, 0)

        def add_task(candidate: dict[str, Any] | None) -> bool:
            nonlocal open_slots
            if candidate is None or open_slots <= 0:
                return False
            task = _materialize_task(plan, day_number, candidate, profile)
            day_tasks.append(task)
            day_uuids.update(task.get("record_uuids") or [])
            used_kinds.add(str(task.get("kind") or ""))
            open_slots -= 1
            return True

        objective_codes = [
            code for code in day_codes if code not in passed_codes
        ]
        day_passed_codes = [
            code for code in day_codes if code in passed_codes
        ]
        apply_codes = list(
            dict.fromkeys(day_passed_codes + sorted(passed_codes))
        )
        due_codes = list(
            dict.fromkeys(day_codes + sorted(passed_codes))
        )

        if open_slots > 0 and "due_review" not in used_kinds:
            add_task(pick_due(due_codes, day_uuids))

        if (
            open_slots > 0
            and "mixed_quiz" not in used_kinds
            and objective_codes
        ):
            add_task(objective_candidate(objective_codes))

        if (
            open_slots > 0
            and "targeted_review" not in used_kinds
            and apply_codes
        ):
            add_task(pick_targeted(apply_codes, day_uuids))

        if (
            open_slots > 0
            and "mixed_quiz" not in used_kinds
            and not objective_codes
            and apply_codes
        ):
            add_task(comprehensive_candidate(apply_codes))

        if (
            open_slots > 0
            and "mixed_quiz" not in used_kinds
            and objective_codes
        ):
            # 客观题任务因题量不足没生成时，不默认加模型新题；
            # 已经通过的其它知识点仍可做综合小测。
            if apply_codes and "targeted_review" not in used_kinds:
                add_task(comprehensive_candidate(apply_codes))

        day_obj["tasks"] = day_tasks


def build_study_plan(
    days: int,
    target_codes: list[str],
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    redo_attempts: list[dict[str, Any]],
) -> dict[str, Any]:
    days = max(1, min(MAX_PLAN_DAYS, int(days or 1)))
    normalized_codes = [
        code
        for code in dict.fromkeys(
            str(item or "").strip().upper() for item in target_codes
        )
        if code in KNOWLEDGE
    ]
    focus_groups = _assign_focus_codes(normalized_codes, days)
    created_at = _now_iso()
    plan_id = "plan-" + hashlib.sha1(
        f"{created_at}|{days}|{','.join(normalized_codes)}".encode("utf-8")
    ).hexdigest()[:8]
    plan: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "plan_id": plan_id,
        "days_total": days,
        "target_codes": normalized_codes,
        "target_labels": _knowledge_labels(normalized_codes),
        "created_at": created_at,
        "adjusted_at": created_at,
        "mode": "",
        "mode_label": "",
        "profile": {},
        "adjustments": [],
        "days": [
            {
                "day": index + 1,
                "focus_codes": focus_codes,
                "focus_labels": _knowledge_labels(focus_codes),
                "reinforce_codes": [],
                "knowledge_cards": [],
                "tasks": [],
            }
            for index, focus_codes in enumerate(focus_groups)
        ],
    }
    _fill_pending_tasks(
        plan,
        schedule,
        mastery_summary,
        redo_attempts,
    )
    return plan


def sync_study_plan(
    plan: dict[str, Any],
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    redo_attempts: list[dict[str, Any]],
) -> dict[str, Any]:
    if not plan:
        return plan
    newly_completed = False
    for day_obj in plan.get("days") or []:
        for task in day_obj.get("tasks") or []:
            if task.get("status") != "进行中":
                continue
            started_at = _parse_datetime(task.get("started_at"))
            target_uuids = {
                str(item).strip()
                for item in (task.get("record_uuids") or [])
                if str(item).strip()
            }
            if started_at is None or not target_uuids:
                continue

            matching_attempts = []
            for attempt in redo_attempts or []:
                record_uuid = str(attempt.get("record_uuid") or "").strip()
                if record_uuid not in target_uuids:
                    continue
                created_at = _parse_datetime(attempt.get("created_at"))
                if created_at is not None and created_at >= started_at:
                    matching_attempts.append(attempt)

            completed_uuids = sorted(
                {
                    str(attempt.get("record_uuid") or "").strip()
                    for attempt in matching_attempts
                }
                - {""}
            )
            task["completed_record_uuids"] = completed_uuids
            if not completed_uuids:
                task["status"] = "待完成"
                task["started_at"] = ""
                task["progress"] = ""
                continue

            if len(completed_uuids) < len(target_uuids):
                task["progress"] = (
                    f"已完成 {len(completed_uuids)}/{len(target_uuids)} 条，"
                    "继续完成剩余记录后会更新计划。"
                )
                continue

            latest_by_uuid: dict[str, dict[str, Any]] = {}
            for attempt in sorted(
                matching_attempts,
                key=lambda item: _parse_datetime(item.get("created_at"))
                or datetime.min.replace(tzinfo=timezone.utc),
            ):
                latest_by_uuid[
                    str(attempt.get("record_uuid") or "").strip()
                ] = attempt
            objective_results = task.get("objective_results") or {}
            if objective_results:
                total_questions = sum(
                    int(stat.get("total") or 0)
                    for stat in objective_results.values()
                    if isinstance(stat, dict)
                )
                correct_questions = sum(
                    int(stat.get("correct") or 0)
                    for stat in objective_results.values()
                    if isinstance(stat, dict)
                )
                accuracy = (
                    round(100 * correct_questions / total_questions)
                    if total_questions
                    else 0
                )
                task["result_summary"] = (
                    f"真实客观题结果：{correct_questions}/{total_questions} 正确"
                    f"（{accuracy}%）。"
                )
            else:
                correct_count = sum(
                    1
                    for attempt in latest_by_uuid.values()
                    if str(attempt.get("verdict") or "").strip() == "正确"
                )
                task["result_summary"] = (
                    f"真实重做结果：{correct_count}/{len(target_uuids)} 条判定正确。"
                )
            task["status"] = "已完成"
            task["completed_at"] = _now_iso()
            task["progress"] = (
                f"已完成 {len(target_uuids)}/{len(target_uuids)} 条"
            )
            newly_completed = True

    if newly_completed:
        previous_mode = str(plan.get("mode") or "")
        previous_label = str(
            plan.get("mode_label") or MODE_LABELS.get(previous_mode, "")
        )
        _fill_pending_tasks(
            plan,
            schedule,
            mastery_summary,
            redo_attempts,
        )
        new_mode = str(plan.get("mode") or "")
        new_label = str(plan.get("mode_label") or "")
        if previous_mode and previous_mode != new_mode:
            message = (
                f"根据真实结果，策略由「{previous_label}」调整为"
                f"「{new_label}」。"
            )
        else:
            message = "已根据最新客观题、重做结果和掌握度重排后续未完成任务。"
        adjustments = list(plan.get("adjustments") or [])
        adjustments.append(
            {
                "at": _now_iso(),
                "message": message,
                "profile_reason": str(
                    (plan.get("profile") or {}).get("reason") or ""
                ),
            }
        )
        plan["adjustments"] = adjustments[-PLAN_ADJUSTMENT_LIMIT:]
    return plan
