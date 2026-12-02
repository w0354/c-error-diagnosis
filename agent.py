from __future__ import annotations

from compiler_tool import check_c
from compiler_classifier import classify_compiler_errors
from diagnose import diagnose
from supabase_store import SupabaseError, list_records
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


def diagnose_with_agent(
    code: str,
    compiler_error: str,
    problem: str = "",
    owner_code: str = "owner",
    history_records: list[dict] | None = None,
) -> dict:
    """Run the diagnosis agent's tool -> memory -> model -> validation pipeline."""
    compiler = check_c(code)
    compiler["suggestion"] = classify_compiler_errors(
        compiler.get("errors") or []
    )
    compiler["suggested_category"] = compiler["suggestion"].get("category")
    memory_text = ""
    memory_count = 0
    memory_status = "未读取"
    try:
        records = (
            history_records
            if history_records is not None
            else list_records(owner_code=owner_code, timeout=8)
        )
        memory_text, memory_count = _history_summary(records)
        memory_status = f"已读取 {memory_count} 条"
    except SupabaseError:
        memory_status = "不可用"

    combined_error = compiler_error.strip()
    compiler_note = _compiler_context(compiler)
    combined_error = (combined_error + "\n\n" + compiler_note).strip()
    raw_text = diagnose(
        code,
        combined_error,
        problem=problem,
        history=memory_text,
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
    }
