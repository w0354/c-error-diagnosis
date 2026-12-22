from __future__ import annotations

import re

from compiler_tool import check_c
from compiler_classifier import classify_compiler_errors
from diagnose import diagnose, diagnose_practice, verify_practice_category
from practice_templates import (
    seed_from_text,
    select_template,
    templates_for_category,
    to_practice_sections,
)
from supabase_store import SupabaseError, list_records, list_recent_redo_attempts
from validator import CATS, FIELDS, SPECIAL_CATS, check, parse


RUNTIME_CATEGORIES = {
    "逻辑错误",
    "输入输出格式",
    "数组下标越界",
    "循环边界",
    "变量未初始化",
    "整数除法与除零",
}
PRACTICE_FIELDS = ["同类题情景", "同类题代码", "同类题答案", "同类题正确代码"]
COMPILE_SIGNATURE_CATEGORIES = {
    "漏分号",
    "括号不配对",
    "预处理指令错误",
    "变量未声明",
    "类型不匹配",
    "指针问题",
    "函数返回值与参数",
}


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


def _compile_generated_code(parsed: dict) -> dict:
    category = _base_category(parsed.get("错因类别", ""))
    if category in SPECIAL_CATS:
        return {
            "ok": True,
            "retryable": False,
            "issues": [],
            "checks": {},
        }

    checks = {}
    issues = []
    fields = ["正确代码", "同类题正确代码", "同类题代码"]
    for field in fields:
        result = check_c(parsed.get(field, ""))
        checks[field] = {
            "status": result.get("status"),
            "available": bool(result.get("available")),
            "errors": result.get("errors") or [],
            "warnings": result.get("warnings") or [],
        }
        if not result.get("available"):
            issues.append(f"{field}无法检查：编译器不可用")

    for field in ("正确代码", "同类题正确代码"):
        result = checks[field]
        if result["available"] and result["status"] != "通过":
            issues.append(f"{field}编译失败")

    practice = checks["同类题代码"]
    if (
        category in RUNTIME_CATEGORIES
        and practice["available"]
        and practice["status"] != "通过"
    ):
        issues.append("同类题属于逻辑/运行类错误，但同类题代码无法编译")

    return {
        "ok": not issues,
        "retryable": any(item["available"] for item in checks.values()),
        "issues": issues,
        "checks": checks,
    }


def _compile_practice(parsed: dict, category: str) -> dict:
    checks = {}
    issues = []
    for field in ("同类题代码", "同类题正确代码"):
        result = check_c(parsed.get(field, ""))
        checks[field] = {
            "status": result.get("status"),
            "available": bool(result.get("available")),
            "errors": result.get("errors") or [],
            "warnings": result.get("warnings") or [],
        }
        if not result.get("available"):
            issues.append(f"{field}无法检查：编译器不可用")

    correct = checks["同类题正确代码"]
    if correct["available"] and correct["status"] != "通过":
        issues.append("同类题正确代码编译失败")

    practice = checks["同类题代码"]
    if (
        category in RUNTIME_CATEGORIES
        and practice["available"]
        and practice["status"] != "通过"
    ):
        issues.append("同类题属于逻辑/运行类错误，但同类题代码无法编译")

    return {
        "ok": not issues,
        "retryable": any(item["available"] for item in checks.values()),
        "issues": issues,
        "checks": checks,
    }


def _validate_practice_response(
    response: str,
    parsed: dict,
    previous_practice: dict,
) -> list[str]:
    issues = []
    names = re.findall(r"【(.*?)】", response)
    if names != PRACTICE_FIELDS:
        issues.append("同类题必须只包含规定的 4 段，且顺序正确")
    for field in PRACTICE_FIELDS:
        if not str(parsed.get(field) or "").strip():
            issues.append(f"缺少或为空：{field}")
    if "```" in response:
        issues.append("同类题不能使用 Markdown 代码围栏")
    for field in ("同类题代码", "同类题正确代码"):
        if "main" not in str(parsed.get(field) or ""):
            issues.append(f"{field}不是完整程序")
    answer = str(parsed.get("同类题答案") or "")
    if "#include" in answer or re.search(r"\bmain\s*\(", answer):
        issues.append("同类题答案不应粘贴完整代码")
    previous_code = re.sub(
        r"\s+", "", str(previous_practice.get("同类题代码") or "")
    )
    new_code = re.sub(r"\s+", "", str(parsed.get("同类题代码") or ""))
    if previous_code and new_code == previous_code:
        issues.append("新同类题与上一道题代码相同")
    return issues


def _merge_practice_sections(raw_text: str, practice: dict) -> str:
    merged = parse(raw_text)
    for field in PRACTICE_FIELDS:
        merged[field] = str(practice.get(field) or "").strip()
    return "\n\n".join(
        f"【{field}】\n{merged.get(field, '').strip()}"
        for field in FIELDS
    )


def _verify_practice_target(
    practice: dict,
    category: str,
    knowledge: str,
    original_diagnosis: str,
) -> dict:
    if category in COMPILE_SIGNATURE_CATEGORIES:
        compiler = check_c(str(practice.get("同类题代码") or ""))
        if not compiler.get("available"):
            return {
                "ok": False,
                "issue": "无法核对同类题错因：编译器不可用",
                "reason": "编译器不可用",
            }
        suggestion = classify_compiler_errors(compiler.get("errors") or [])
        matched_categories = {
            item["category"] for item in suggestion.get("matched") or []
        }
        if (
            not compiler.get("success")
            and matched_categories == {category}
        ):
            return {
                "ok": True,
                "issue": "",
                "reason": f"编译器初筛与目标错因一致：{category}",
            }
        detected = "、".join(sorted(matched_categories)) or "未识别"
        return {
            "ok": False,
            "issue": (
                f"同类题目标错因核对失败：要求“{category}”，"
                f"编译器初筛为“{detected}”"
            ),
            "reason": f"编译器初筛为“{detected}”",
        }

    verification_text = verify_practice_category(
        category,
        knowledge,
        practice,
        original_diagnosis,
    )
    verified = parse(verification_text)
    verdict = str(verified.get("符合目标错因") or "").strip()
    reason = str(verified.get("原因") or "").strip()
    if verdict == "是":
        return {"ok": True, "issue": "", "reason": reason}
    return {
        "ok": False,
        "issue": (
            f"同类题目标错因核对失败：核验结论为“{verdict or '未识别'}”"
            + (f"，{reason}" if reason else "")
        ),
        "reason": reason,
    }


def regenerate_practice_sections(
    raw_text: str,
    code: str,
    compiler_error: str,
    problem: str = "",
    max_attempts: int = 3,
    allow_template: bool = True,
    excluded_template_ids: set[str] | None = None,
) -> dict:
    """Regenerate only the four same-type-question sections."""
    if max_attempts < 1 or max_attempts > 5:
        raise ValueError("max_attempts must be between 1 and 5")
    current = parse(raw_text)
    category = _base_category(current.get("错因类别", ""))
    if category not in CATS:
        return {
            "valid": False,
            "raw_text": raw_text,
            "parsed": current,
            "attempts": 0,
            "issues": ["当前诊断不是普通错因，不能更换同类题"],
            "code_quality": {"ok": False, "issues": [], "checks": {}},
        }

    previous = {field: current.get(field, "") for field in PRACTICE_FIELDS}
    template = (
        select_template(
            category,
            previous_code=previous.get("同类题代码", ""),
            seed=seed_from_text(
                raw_text + str(previous.get("同类题代码") or "")
            ),
            excluded_ids=excluded_template_ids,
        )
        if allow_template
        else None
    )
    if template is not None:
        sections = to_practice_sections(template)
        merged = _merge_practice_sections(raw_text, sections)
        merged_valid, merged_problems = check(merged)
        quality = _compile_practice(sections, category)
        if merged_valid and quality["ok"]:
            return {
                "valid": True,
                "raw_text": merged,
                "parsed": parse(merged),
                "attempts": 1,
                "issues": [],
                "attempt_log": [
                    {
                        "attempt": 1,
                        "issues": [],
                        "code_quality_ok": True,
                        "source": "template",
                        "template_id": template.id,
                    }
                ],
                "code_quality": quality,
                "practice_source": "template",
                "template_id": template.id,
            }

    previous_text = "\n\n".join(
        f"【{field}】\n{str(previous[field]).strip()}"
        for field in PRACTICE_FIELDS
    )
    repair_context = ""
    attempt_log = []
    last_issues = []
    last_quality = {"ok": False, "retryable": True, "issues": [], "checks": {}}
    category_verification = {"ok": False, "issue": "", "reason": ""}
    for attempt in range(1, max_attempts + 1):
        response = diagnose_practice(
            code,
            compiler_error,
            problem,
            raw_text,
            previous_text,
            repair_context=repair_context,
        )
        practice = parse(response)
        issues = _validate_practice_response(response, practice, previous)
        quality = _compile_practice(practice, category)
        issues = issues + list(quality["issues"])
        category_verification = {"ok": False, "issue": "", "reason": ""}
        if not issues:
            category_verification = _verify_practice_target(
                practice,
                category,
                str(current.get("知识点") or ""),
                raw_text,
            )
            if not category_verification["ok"]:
                issues.append(category_verification["issue"])
        last_issues = issues
        last_quality = quality
        attempt_log.append(
            {
                "attempt": attempt,
                "issues": list(issues),
                "code_quality_ok": quality["ok"],
                "target_verification_ok": category_verification["ok"],
                "target_verification_reason": category_verification["reason"],
            }
        )
        if not issues:
            merged = _merge_practice_sections(raw_text, practice)
            merged_valid, merged_problems = check(merged)
            if merged_valid:
                return {
                    "valid": True,
                    "raw_text": merged,
                    "parsed": parse(merged),
                    "attempts": attempt,
                    "issues": [],
                    "attempt_log": attempt_log,
                    "code_quality": quality,
                    "practice_source": "model",
                    "template_id": "",
                }
            last_issues = merged_problems
        if not quality.get("retryable", True):
            break
        repair_context = (
            "\n".join(
                f"{number}. {issue}"
                for number, issue in enumerate(last_issues, start=1)
            )
            + "\n\n上一次同类题回答如下：\n"
            + response[:14000]
        )
    return {
        "valid": False,
        "raw_text": raw_text,
        "parsed": current,
        "attempts": len(attempt_log),
        "issues": last_issues,
        "attempt_log": attempt_log,
        "code_quality": last_quality,
        "practice_source": "model",
        "template_id": "",
    }


def _repair_context(
    raw_text: str,
    problems: list[str],
    code_quality: dict,
) -> str:
    feedback = [f"{number}. {problem}" for number, problem in enumerate(problems, 1)]
    next_number = len(feedback) + 1
    for field, result in code_quality.get("checks", {}).items():
        if result.get("status") == "通过":
            continue
        errors = " | ".join(result.get("errors") or [])
        feedback.append(
            f"{next_number}. {field}未通过编译：{errors or result.get('status')}"
        )
        next_number += 1
    return (
        "\n".join(feedback)
        + "\n\n上一次完整回答如下：\n"
        + raw_text[:14000]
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
    max_attempts: int = 3,
) -> dict:
    """Generate one complete answer, repairing intermediate failures internally."""
    if memory_mode not in {"review_only", "legacy_diagnosis"}:
        raise ValueError("memory_mode must be review_only or legacy_diagnosis")
    if max_attempts < 1 or max_attempts > 5:
        raise ValueError("max_attempts must be between 1 and 5")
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
    compiler_category = compiler["suggestion"].get("category")
    repair_context = ""
    attempt_log = []
    raw_text = ""
    parsed = {}
    problems = []
    agreement = None
    code_quality = {
        "ok": False,
        "retryable": True,
        "issues": ["尚未执行代码质检"],
        "checks": {},
    }
    valid = False
    attempts_used = 0
    selected_template = None
    for attempt in range(1, max_attempts + 1):
        selected_template = None
        attempts_used = attempt
        raw_text = diagnose(
            code,
            combined_error,
            problem=problem,
            history=memory_text if memory_mode == "legacy_diagnosis" else "",
            repair_context=repair_context,
        )
        format_valid, problems = check(raw_text)
        parsed = parse(raw_text)
        model_category = _base_category(parsed.get("错因类别", ""))
        agreement = None
        if compiler_category and compiler_category in CATS:
            agreement = model_category == compiler_category
            if not agreement:
                problems = list(problems)
                problems.append(
                    f"编译器初判与模型类别不一致：编译器为“{compiler_category}”，"
                    f"模型为“{model_category or '未识别'}”"
                )
                format_valid = False

        if (
            format_valid
            and model_category in CATS
            and templates_for_category(model_category)
        ):
            selected_template = select_template(
                model_category,
                seed=seed_from_text(code),
            )
            if selected_template is not None:
                raw_text = _merge_practice_sections(
                    raw_text,
                    to_practice_sections(selected_template),
                )
                parsed = parse(raw_text)
                format_valid, problems = check(raw_text)

        code_quality = _compile_generated_code(parsed)
        valid = format_valid and code_quality["ok"]
        attempt_log.append(
            {
                "attempt": attempt,
                "format_valid": format_valid,
                "code_quality_ok": code_quality["ok"],
                "problems": list(problems),
                "code_quality_issues": list(code_quality["issues"]),
                "practice_source": (
                    "template" if selected_template is not None else "model"
                ),
                "template_id": (
                    selected_template.id if selected_template is not None else ""
                ),
            }
        )
        if valid or not code_quality.get("retryable", True):
            break
        repair_context = _repair_context(raw_text, problems, code_quality)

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
        "attempts": attempts_used,
        "attempt_log": attempt_log,
        "code_quality": code_quality,
        "practice_source": (
            "template" if selected_template is not None else "model"
        ),
        "template_id": (
            selected_template.id if selected_template is not None else ""
        ),
        "memory_review_hint": _memory_review_hint(
            memory_text, parsed, memory_count
        ),
    }
