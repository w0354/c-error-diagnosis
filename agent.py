from __future__ import annotations

import re
import difflib

from compiler_tool import check_c
from runtime_tool import run_c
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
        if attempt.get("mode") == "original":
            mode = "原题"
        elif str(attempt.get("compiler_status") or "").strip() == "混合小测":
            mode = "混合小测"
        else:
            mode = "同类题"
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


REPAIR_HINTS = {
    "字段缺失": "只补齐缺失或为空的部分，保持 11 段固定顺序，不删改已经通过的内容。",
    "格式污染": "去掉 Markdown 围栏、标题和加粗；同类题答案只说明位置与原因，不粘贴完整代码。",
    "错因类别越界": "错因类别只能从规定的 15 类里选一个，不要使用“语法错误”等表外类别。",
    "知识点不规范": "知识点写成 K01–K15 之一，并用“｜”连接与编号完全一致的知识点名称。",
    "程序不完整": "同类题、同类题正确代码和正确代码都必须是包含 main 的完整 C 程序。",
    "类别一致性失败": "重新核对代码事实和编译器报错，再确定错因类别，并在判断依据中说明代码依据。",
    "编译器不可用": "不要伪造编译结论；保留已有依据并说明编译器不可用。",
    "正确代码编译失败": "只修复【正确代码】中的 GCC 报错，保持完整可编译程序，不要改动学生原始代码。",
    "同类题编译失败": "只修复【同类题正确代码】或同类题代码中的编译问题；确保同类题仍然只保留目标错因，并符合该类别的编译或运行要求。",
    "生成代码编译失败": "只修复质检标记的代码字段中的语法或类型问题；不要改动学生原始代码，也不要破坏同类题有意保留的目标错误。",
    "同类题错误类型不符": "确保同类题只包含目标错因，并满足该类别的编译或运行要求；不符合就重写同类题。",
    "同类题重复": "更换同类题的情景和代码，不能与上一道题相同。",
    "其他校验失败": "只修复上面列出的失败项，保持其余已经通过的内容不变，重新输出完整 11 段。",
}


def classify_attempt_failures(
    problems: list[str],
    code_quality: dict,
) -> list[str]:
    """Classify validation failures without asking the model or changing results."""
    messages = _attempt_issue_messages(problems, code_quality)
    failure_types: list[str] = []

    def add(failure_type: str) -> None:
        if failure_type not in failure_types:
            failure_types.append(failure_type)

    for message in messages:
        lowered = message.lower()
        matched = False
        if "缺少或为空" in message:
            add("字段缺失")
            matched = True
        if (
            "markdown" in lowered
            or "同类题必须只包含规定的 4 段" in message
            or "同类题答案不应粘贴完整代码" in message
        ):
            add("格式污染")
            matched = True
        if "错因类别不在 15 类里" in message:
            add("错因类别越界")
            matched = True
        if (
            "知识点不是 k01" in lowered
            or "知识点名称与编号不匹配" in message
        ):
            add("知识点不规范")
            matched = True
        if "不是完整程序" in message:
            add("程序不完整")
            matched = True
        if "编译器初判与模型类别不一致" in message:
            add("类别一致性失败")
            matched = True
        if "编译器不可用" in message:
            add("编译器不可用")
            matched = True
        if "编译失败" in message or "无法编译" in message:
            if message.startswith("正确代码"):
                add("正确代码编译失败")
            elif "同类题" in message:
                add("同类题编译失败")
            else:
                add("生成代码编译失败")
            matched = True
        if (
            "同类题目标错因核对失败" in message
            or "同类题属于逻辑/运行类错误" in message
        ):
            add("同类题错误类型不符")
            matched = True
        if "新同类题与上一道题代码相同" in message:
            add("同类题重复")
            matched = True
        if not matched:
            add("其他校验失败")

    if messages and not failure_types:
        failure_types.append("其他校验失败")
    return failure_types


def _attempt_issue_messages(
    problems: list[str],
    code_quality: dict,
) -> list[str]:
    messages = [
        str(problem).strip()
        for problem in (problems or [])
        if str(problem).strip()
    ]
    messages.extend(
        str(issue).strip()
        for issue in (code_quality.get("issues") or [])
        if str(issue).strip()
    )
    return list(dict.fromkeys(messages))


def repair_strategy_for_failures(failure_types: list[str]) -> list[str]:
    return [
        REPAIR_HINTS.get(failure_type, REPAIR_HINTS["其他校验失败"])
        for failure_type in failure_types
    ]


def _repair_context(
    raw_text: str,
    problems: list[str],
    code_quality: dict,
    repair_strategy: list[str] | None = None,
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
    context_parts = ["\n".join(feedback)]
    if repair_strategy:
        context_parts.append(
            "针对性修正约束：\n"
            + "\n".join(f"- {hint}" for hint in repair_strategy)
        )
    context_parts.append("上一次完整回答如下：\n" + raw_text[:14000])
    return "\n\n".join(context_parts)


def _attempt_snapshot(parsed: dict) -> dict[str, str]:
    return {
        field: str(parsed.get(field) or "").strip()
        for field in FIELDS
    }


def _line_diff_summary(previous: str, current: str) -> str:
    matcher = difflib.SequenceMatcher(
        None,
        previous.splitlines(),
        current.splitlines(),
    )
    removed = 0
    added = 0
    changed_blocks = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        changed_blocks += 1
        removed += i2 - i1
        added += j2 - j1
    if not changed_blocks:
        if previous != current:
            return "仅空白/格式变化"
        return ""
    parts = []
    if removed:
        parts.append(f"-{removed} 行")
    if added:
        parts.append(f"+{added} 行")
    return "、".join(parts) or f"修改 {changed_blocks} 处"


def _summarize_attempt_changes(
    previous_snapshot: dict[str, str],
    current_snapshot: dict[str, str],
    previous_failure_types: list[str],
    current_failure_types: list[str],
    previous_issue_count: int,
    current_issue_count: int,
) -> list[str]:
    changes: list[str] = []
    for field in ("错因类别", "知识点"):
        previous_value = previous_snapshot.get(field, "")
        current_value = current_snapshot.get(field, "")
        if previous_value != current_value:
            changes.append(
                f"{field}：{previous_value or '缺失'} → {current_value or '缺失'}"
            )

    non_meta_fields = [
        field for field in FIELDS if field not in {"错因类别", "知识点"}
    ]
    added_fields = [
        field
        for field in non_meta_fields
        if not previous_snapshot.get(field, "")
        and current_snapshot.get(field, "")
    ]
    removed_fields = [
        field
        for field in non_meta_fields
        if previous_snapshot.get(field, "")
        and not current_snapshot.get(field, "")
    ]
    if added_fields:
        changes.append("补全字段：" + "、".join(added_fields))
    if removed_fields:
        changes.append("移除字段：" + "、".join(removed_fields))

    code_fields = ("正确代码", "同类题代码", "同类题正确代码")
    for field in code_fields:
        previous_value = previous_snapshot.get(field, "")
        current_value = current_snapshot.get(field, "")
        if previous_value and current_value and previous_value != current_value:
            summary = _line_diff_summary(previous_value, current_value)
            changes.append(f"{field}：{summary or '已修改'}")

    text_fields = [
        field
        for field in non_meta_fields
        if field not in code_fields
        and field not in added_fields
        and field not in removed_fields
    ]
    changed_text_fields = [
        field
        for field in text_fields
        if previous_snapshot.get(field, "") != current_snapshot.get(field, "")
    ]
    if changed_text_fields:
        changes.append("改写字段：" + "、".join(changed_text_fields))

    if previous_failure_types != current_failure_types:
        previous_text = "、".join(previous_failure_types) or "无"
        current_text = "、".join(current_failure_types) or "无"
        changes.append(f"失败类型：{previous_text} → {current_text}")
    if previous_issue_count != current_issue_count:
        changes.append(
            f"校验问题数：{previous_issue_count} → {current_issue_count}"
        )
    if not changes and previous_snapshot == current_snapshot:
        changes.append("本轮输出未检测到内容变化")
    return changes


def _verify_generated_runtime(
    parsed: dict,
    selected_template,
    model_category: str,
) -> dict:
    """Run generated correct programs after the existing GCC quality gate."""
    if _base_category(model_category) in SPECIAL_CATS:
        return {
            "applicable": False,
            "reason": "该结果不生成普通代码，未执行运行级验证。",
            "items": [],
        }
    template_input = (
        str(selected_template.input_text or "")
        if selected_template is not None
        else ""
    )
    template_expected = (
        str(selected_template.expected_correct_output or "").strip()
        if selected_template is not None
        else ""
    )
    items = []
    plans = [
        ("正确代码", "原题正确代码", None, None),
        (
            "同类题正确代码",
            "同类题正确代码",
            template_input,
            template_expected if template_expected else None,
        ),
    ]
    for field, label, input_text, expected_output in plans:
        code = str(parsed.get(field) or "").strip()
        if not code:
            continue
        try:
            runtime_result = run_c(
                code,
                input_text=input_text or "",
                expected_output=expected_output,
            )
        except Exception as exc:
            runtime_result = {
                "available": False,
                "compile": {"status": "运行验证异常"},
                "run": {"status": "未运行"},
                "output_check": {
                    "applicable": expected_output is not None,
                    "status": "运行验证异常",
                    "matched": None,
                },
                "error": str(exc),
            }
        items.append(
            {
                "field": field,
                "label": label,
                "input_text": input_text or "",
                "expected_output": expected_output,
                "result": runtime_result,
            }
        )
    return {
        "applicable": bool(items),
        "reason": (
            "只对有已知输入和预期输出的同类题模板做输出比对；"
            "原题没有预期输出时只做稳定性检查。"
        ),
        "items": items,
    }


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
    previous_snapshot: dict[str, str] | None = None
    previous_failure_types: list[str] = []
    previous_issue_count = 0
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
        failure_types = classify_attempt_failures(problems, code_quality)
        repair_strategy = (
            [] if valid else repair_strategy_for_failures(failure_types)
        )
        snapshot = _attempt_snapshot(parsed)
        current_issue_count = len(
            _attempt_issue_messages(problems, code_quality)
        )
        changes_from_previous = (
            _summarize_attempt_changes(
                previous_snapshot,
                snapshot,
                previous_failure_types,
                failure_types,
                previous_issue_count,
                current_issue_count,
            )
            if previous_snapshot is not None
            else []
        )
        attempt_log.append(
            {
                "attempt": attempt,
                "format_valid": format_valid,
                "code_quality_ok": code_quality["ok"],
                "problems": list(problems),
                "code_quality_issues": list(code_quality["issues"]),
                "failure_types": failure_types,
                "repair_strategy": repair_strategy,
                "changes_from_previous": changes_from_previous,
                "practice_source": (
                    "template" if selected_template is not None else "model"
                ),
                "template_id": (
                    selected_template.id if selected_template is not None else ""
                ),
            }
        )
        previous_snapshot = snapshot
        previous_failure_types = failure_types
        previous_issue_count = current_issue_count
        if valid or not code_quality.get("retryable", True):
            break
        repair_context = _repair_context(
            raw_text,
            problems,
            code_quality,
            repair_strategy,
        )

    runtime_verification = (
        _verify_generated_runtime(
            parsed,
            selected_template,
            str(parsed.get("错因类别") or ""),
        )
        if valid
        else {
            "applicable": False,
            "reason": "诊断未通过，未执行运行级验证。",
            "items": [],
        }
    )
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
        "runtime_verification": runtime_verification,
    }
