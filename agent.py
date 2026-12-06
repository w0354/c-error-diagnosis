from __future__ import annotations

from compiler_tool import check_c
from compiler_classifier import classify_compiler_errors
from diagnose import diagnose
from supabase_store import SupabaseError, list_records, list_recent_redo_attempts
from validator import CATS, check, parse


def _history_summary(records: list[dict], limit: int = 5) -> tuple[str, int]:
    if not records:
        return "", 0
    recent = records[-limit:]
    category_counts: dict[str, int] = {}
    knowledge_points: list[str] = []
    for record in recent:
        category = str(record.get("ai_category") or "").strip()
        if category:
            base = category.split("（", 1)[0].strip()
            if base in CATS:
                category_counts[base] = category_counts.get(base, 0) + 1
        knowledge = str(record.get("knowledge") or "").strip()
        if knowledge and knowledge not in knowledge_points:
            knowledge_points.append(knowledge)
    if not category_counts and not knowledge_points:
        return "", 0
    parts = []
    if category_counts:
        top = sorted(category_counts.items(), key=lambda item: item[1], reverse=True)[:3]
        parts.append("最近错因：" + "、".join(f"{name}×{count}" for name, count in top))
    if knowledge_points:
        parts.append("最近知识点：" + "、".join(knowledge_points[-3:]))
    return "；".join(parts), len(recent)


def _redo_summary(attempts: list[dict], limit: int = 5) -> tuple[str, int]:
    if not attempts:
        return "", 0
    lines = []
    for attempt in attempts[:limit]:
        mode = "原题" if attempt.get("mode") == "original" else "同类题"
        verdict = str(attempt.get("verdict") or "未判定")
        lines.append(f"{mode}：{verdict}")
    return "最近重做：" + "；".join(lines), len(lines)


def _compiler_context(result: dict) -> str:
    if not result.get("available"):
        return "编译器工具不可用；请以用户提供的报错和代码本身为准。"
    if result.get("success"):
        return "本项目编译器语法检查通过；不能据此认定满足题目要求。"
    errors = result.get("errors") or []
    detail = "\n".join(str(item) for item in errors[:8])
    suggestion = result.get("suggested_category")
    suggestion_text = (
        f"\n编译器规则初判（仅供参考）：{suggestion}"
        if suggestion
        else ""
    )
    return (
        "本项目编译器检查失败："
        + (detail or result.get("stderr", "存在编译错误"))
        + suggestion_text
    )


def _base_category(value: str) -> str:
    return str(value).split("（", 1)[0].split("(", 1)[0].strip()


def _memory_review_hint(memory_text: str, parsed: dict, memory_count: int) -> str:
    if not memory_text or not memory_count:
        return ""
    category = _base_category(parsed.get("错因类别", ""))
    knowledge = str(parsed.get("知识点") or "").split("｜", 1)[0].strip()
    focus = "、".join(item for item in (category, knowledge) if item)
    focus_text = f"本次先核对：{focus}。" if focus else "本次诊断结果仍需自行核对。"
    return (
        "历史摘要只用于安排复习，不参与本次错因判断。"
        + focus_text
        + memory_text
    )


def diagnose_with_agent(
    code: str,
    compiler_error: str,
    problem: str = "",
    owner_code: str = "owner",
    history_records: list[dict] | None = None,
    redo_attempts: list[dict] | None = None,
    use_memory: bool = True,
    memory_mode: str = "review_only",
) -> dict:
    """Run tool -> diagnosis -> validation -> history review-hint pipeline."""
    if memory_mode not in {"review_only", "legacy_diagnosis"}:
        raise ValueError("memory_mode must be review_only or legacy_diagnosis")
    compiler = check_c(code)
    compiler["suggestion"] = classify_compiler_errors(
        compiler.get("errors") or []
    )
    compiler["suggested_category"] = compiler["suggestion"].get("category")
    memory_text = ""
    memory_count = 0
    memory_status = "已关闭"
    if use_memory:
        try:
            records = (
                history_records
                if history_records is not None
                else list_records(owner_code=owner_code, timeout=8)
            )
            memory_text, memory_count = _history_summary(records)
            redo_text = ""
            redo_count = 0
            if redo_attempts is None:
                try:
                    redo_attempts = list_recent_redo_attempts(owner_code, limit=5)
                except SupabaseError:
                    redo_attempts = []
            redo_text, redo_count = _redo_summary(redo_attempts)
            if redo_text:
                memory_text = (
                    (memory_text + "；" if memory_text else "") + redo_text
                )
            memory_count += redo_count
            memory_status = (
                f"已读取 {memory_count} 条"
                if memory_count
                else "没有历史记录"
            )
        except SupabaseError:
            memory_status = "不可用"

    combined_error = compiler_error.strip()
    compiler_note = _compiler_context(compiler)
    combined_error = (combined_error + "\n\n" + compiler_note).strip()
    raw_text = diagnose(
        code,
        combined_error,
        problem=problem,
        history=memory_text if memory_mode == "legacy_diagnosis" else "",
    )
    valid, problems = check(raw_text)
    parsed = parse(raw_text)
    model_category = _base_category(parsed.get("错因类别", ""))
    compiler_category = compiler["suggestion"].get("category")
    agreement = None
    if compiler_category and compiler_category in CATS:
        agreement = model_category == compiler_category
        if not agreement:
            problems = list(problems)
            problems.append(
                f"编译器初判与模型类别不一致：编译器为“{compiler_category}”，"
                f"模型为“{model_category or '未识别'}”"
            )
            valid = False
    return {
        "raw_text": raw_text,
        "valid": valid,
        "problems": problems,
        "parsed": parsed,
        "compiler": compiler,
        "compiler_category": compiler["suggestion"].get("category"),
        "category_agreement": agreement,
        "memory_count": memory_count,
        "memory_status": memory_status,
        "memory_text": memory_text,
        "memory_mode": memory_mode,
        "memory_review_hint": _memory_review_hint(
            memory_text, parsed, memory_count
        ),
    }
