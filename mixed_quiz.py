from __future__ import annotations

import difflib
import hashlib
import re
from collections import Counter
from typing import Any

from practice_templates import (
    PracticeTemplate,
    template_by_id,
    templates_for_category,
)
from validator import CATS, KNOWLEDGE


QUIZ_SIZE = 6
TYPE_LABELS = {
    "choice": "选择题",
    "true_false": "判断题",
    "find_error": "找错题",
    "fill_blank": "填空题",
}
CATEGORY_DISTRACTORS = {
    "漏分号": ["括号不配对", "变量未声明", "拼写错误"],
    "括号不配对": ["漏分号", "预处理指令错误", "变量未声明"],
    "预处理指令错误": ["拼写错误", "漏分号", "变量未声明"],
    "拼写错误": ["变量未声明", "类型不匹配", "函数返回值与参数"],
    "变量未声明": ["拼写错误", "类型不匹配", "函数返回值与参数"],
    "类型不匹配": ["变量未声明", "函数返回值与参数", "指针问题"],
    "输入输出格式": ["类型不匹配", "字符串处理", "指针问题"],
    "数组下标越界": ["循环边界", "指针问题", "类型不匹配"],
    "循环边界": ["数组下标越界", "逻辑错误", "整数除法与除零"],
    "指针问题": ["数组下标越界", "字符串处理", "类型不匹配"],
    "函数返回值与参数": ["指针问题", "类型不匹配", "变量未声明"],
    "字符串处理": ["指针问题", "输入输出格式", "数组下标越界"],
    "变量未初始化": ["逻辑错误", "指针问题", "循环边界"],
    "逻辑错误": ["循环边界", "整数除法与除零", "数组下标越界"],
    "整数除法与除零": ["逻辑错误", "类型不匹配", "输入输出格式"],
}


def _stable_order(values: list[str], seed: str) -> list[str]:
    return sorted(
        values,
        key=lambda value: hashlib.sha256(
            f"{seed}|{value}".encode("utf-8")
        ).hexdigest(),
    )


def _category_options(category: str, seed: str) -> tuple[list[str], int]:
    distractors = [
        item for item in CATEGORY_DISTRACTORS.get(category, []) if item != category
    ]
    for other in sorted(CATS):
        if len(distractors) >= 3:
            break
        if other != category and other not in distractors:
            distractors.append(other)
    options = _stable_order([category] + distractors[:3], seed)
    return options, options.index(category)


def _numbered_code(code: str) -> str:
    lines = str(code or "").splitlines()
    width = max(2, len(str(len(lines))))
    return "\n".join(
        f"{index:>{width}} | {line}"
        for index, line in enumerate(lines, start=1)
    )


def _error_line(template: PracticeTemplate) -> int | None:
    match = re.search(r"第\s*(\d+)\s*行", template.answer)
    if not match:
        return None
    line_no = int(match.group(1))
    total = len(template.wrong_code.splitlines())
    return line_no if 1 <= line_no <= total else None


def _line_options(
    line_no: int,
    total_lines: int,
    seed: str,
) -> tuple[list[str], int]:
    candidates: list[int] = []
    for candidate in [
        line_no - 1,
        line_no + 1,
        line_no - 2,
        line_no + 2,
        1,
        total_lines,
        line_no - 3,
        line_no + 3,
    ]:
        if (
            1 <= candidate <= total_lines
            and candidate != line_no
            and candidate not in candidates
        ):
            candidates.append(candidate)
        if len(candidates) >= 3:
            break
    options = _stable_order(
        [f"第 {line_no} 行"] + [f"第 {line} 行" for line in candidates[:3]],
        seed,
    )
    correct_text = f"第 {line_no} 行"
    return options, options.index(correct_text)


def _anchor_fields(anchor: dict[str, Any]) -> dict[str, Any]:
    raw_knowledge = str(anchor.get("knowledge") or "").strip()
    knowledge_code = raw_knowledge[:3]
    knowledge = (
        f"{knowledge_code}｜{KNOWLEDGE[knowledge_code]}"
        if knowledge_code in KNOWLEDGE
        else raw_knowledge
    )
    return {
        "anchor_uuid": anchor["uuid"],
        "anchor_display_id": anchor["display_id"],
        "anchor_category": anchor["category"],
        "knowledge": knowledge,
        "knowledge_name": KNOWLEDGE.get(knowledge_code, ""),
        "selection_reason": anchor.get("selection_reason", ""),
        "source_preview": "受控模板库（GCC 验证）· 系统自动组题",
    }


def _question_source(template: PracticeTemplate) -> str:
    return f"受控模板库 {template.id}（GCC 验证）"


def _choice_question(
    template: PracticeTemplate,
    anchor: dict[str, Any],
) -> dict[str, Any]:
    scenario = str(template.scenario or "").strip()
    options, answer_index = _category_options(
        template.category,
        f"{template.id}|choice",
    )
    return {
        "type": "choice",
        "type_label": TYPE_LABELS["choice"],
        "variant": "category",
        "scenario": scenario,
        "prompt": (
            f"题目要求：{scenario}\n\n"
            "下面这段 C 代码的主要错因类别是？"
        ),
        "code": template.wrong_code,
        "options": options,
        "answer_text": template.category,
        "answer_index": answer_index,
        "acceptable_answers": [template.category],
        "explanation": template.answer,
        "template_id": template.id,
        "source": _question_source(template),
        **_anchor_fields(anchor),
    }


def _true_false_question(
    template: PracticeTemplate,
    anchor: dict[str, Any],
    claimed_category: str,
) -> dict[str, Any]:
    scenario = str(template.scenario or "").strip()
    is_true = claimed_category == template.category
    answer_text = "正确" if is_true else "错误"
    explanation = template.answer
    if not is_true:
        explanation = (
            f"该说法错误：实际错因是「{template.category}」，"
            f"不是「{claimed_category}」。{template.answer}"
        )
    return {
        "type": "true_false",
        "type_label": TYPE_LABELS["true_false"],
        "variant": "true" if is_true else "false",
        "scenario": scenario,
        "claimed_category": claimed_category,
        "prompt": (
            f"题目要求：{scenario}\n\n"
            f"判断：下面这段代码的主要错因是「{claimed_category}」。"
        ),
        "code": template.wrong_code,
        "options": ["正确", "错误"],
        "answer_text": answer_text,
        "answer_index": 0 if is_true else 1,
        "acceptable_answers": [answer_text],
        "explanation": explanation,
        "template_id": template.id,
        "source": _question_source(template),
        **_anchor_fields(anchor),
    }


def _find_error_question(
    template: PracticeTemplate,
    anchor: dict[str, Any],
) -> dict[str, Any] | None:
    scenario = str(template.scenario or "").strip()
    line_no = _error_line(template)
    if line_no is None:
        return None
    total_lines = len(template.wrong_code.splitlines())
    if total_lines < 3:
        return None
    options, answer_index = _line_options(
        line_no,
        total_lines,
        f"{template.id}|find",
    )
    answer_text = f"第 {line_no} 行"
    return {
        "type": "find_error",
        "type_label": TYPE_LABELS["find_error"],
        "variant": "line",
        "scenario": scenario,
        "prompt": (
            f"题目要求：{scenario}\n\n"
            "下面这段代码已经标出行号，请找出主要错误出现在第几行。"
        ),
        "code": _numbered_code(template.wrong_code),
        "options": options,
        "answer_text": answer_text,
        "answer_index": answer_index,
        "acceptable_answers": [answer_text],
        "explanation": template.answer,
        "template_id": template.id,
        "source": _question_source(template),
        **_anchor_fields(anchor),
    }


def _fill_blank_question(
    template: PracticeTemplate,
    anchor: dict[str, Any],
) -> dict[str, Any] | None:
    scenario = str(template.scenario or "").strip()
    wrong = template.wrong_code
    correct = template.correct_code
    matcher = difflib.SequenceMatcher(None, wrong, correct, autojunk=False)
    operations = [
        operation
        for operation in matcher.get_opcodes()
        if operation[0] != "equal"
        and (
            wrong[operation[1] : operation[2]].strip()
            or correct[operation[3] : operation[4]].strip()
        )
    ]
    if len(operations) != 1:
        return None
    tag, i1, i2, j1, j2 = operations[0]
    if tag not in {"insert", "replace"}:
        return None
    fragment = correct[j1:j2]
    answer_text = fragment.strip()
    if (
        not answer_text
        or "\n" in fragment
        or "\r" in fragment
        or len(answer_text) > 24
    ):
        return None
    spacer = " " if fragment.endswith((" ", "\t")) and i1 == i2 else ""
    display_code = wrong[:i1] + "____" + spacer + wrong[i2:]
    return {
        "type": "fill_blank",
        "type_label": TYPE_LABELS["fill_blank"],
        "variant": "diff",
        "scenario": scenario,
        "prompt": (
            f"题目要求：{scenario}\n\n"
            "下面程序有一处错误，横线代替了缺少或写错的代码片段。"
            "请只填横线处应写的片段，不要重写整段程序。"
        ),
        "code": display_code,
        "options": [],
        "answer_text": answer_text,
        "answer_index": None,
        "acceptable_answers": [answer_text],
        "explanation": template.answer,
        "template_id": template.id,
        "source": _question_source(template),
        **_anchor_fields(anchor),
    }


def _normalized_code(value: object) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def validate_quiz_question(question: dict[str, Any]) -> list[str]:
    """Return deterministic quality problems found in one generated question."""
    issues: list[str] = []
    template = template_by_id(str(question.get("template_id") or ""))
    if template is None:
        return ["模板不存在"]

    scenario = str(question.get("scenario") or "").strip()
    prompt = str(question.get("prompt") or "")
    if not scenario:
        issues.append("缺少题目情景")
    elif scenario not in prompt:
        issues.append("题面未包含题目情景")

    if str(question.get("anchor_category") or "").strip() != template.category:
        issues.append("关联错因与模板不一致")

    question_type = str(question.get("type") or "")
    options = [str(option) for option in (question.get("options") or [])]
    answer = str(question.get("answer_text") or "").strip()
    if question_type in {"choice", "true_false", "find_error"}:
        if len(options) < 2:
            issues.append("选项不足")
        if len(set(options)) != len(options):
            issues.append("选项存在重复")
        if answer not in options:
            issues.append("正确答案不在选项内")
        answer_index = question.get("answer_index")
        if answer_index is not None:
            try:
                index_value = int(answer_index)
            except (TypeError, ValueError):
                issues.append("答案索引无效")
            else:
                if (
                    index_value < 0
                    or index_value >= len(options)
                    or options[index_value] != answer
                ):
                    issues.append("答案索引与选项不一致")

    if question_type == "choice":
        if answer != template.category:
            issues.append("选择题答案与模板错因不一致")
    elif question_type == "true_false":
        claimed = str(question.get("claimed_category") or "").strip()
        if not claimed:
            issues.append("判断题缺少待判断类别")
        else:
            expected = "正确" if claimed == template.category else "错误"
            if answer != expected:
                issues.append("判断题答案与模板事实不一致")
    elif question_type == "find_error":
        line_no = _error_line(template)
        if line_no is None:
            issues.append("找不到可验证的出错行")
        elif answer != f"第 {line_no} 行":
            issues.append("找错题答案与模板行号不一致")
        if _numbered_code(template.wrong_code) != str(question.get("code") or ""):
            issues.append("找错题代码与模板不一致")
    elif question_type == "fill_blank":
        display_code = str(question.get("code") or "")
        if not answer:
            issues.append("填空题缺少答案")
        elif "____" not in display_code:
            issues.append("填空题缺少横线")
        else:
            reconstructed = display_code.replace("____", answer, 1)
            if _normalized_code(reconstructed) != _normalized_code(
                template.correct_code
            ):
                issues.append("填空答案无法还原正确代码")
    else:
        issues.append("未知题型")

    if not str(question.get("explanation") or "").strip():
        issues.append("缺少解析")
    return issues


def _candidates_for_anchor(anchor: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for template in templates_for_category(anchor["category"]):
        candidates.append(_choice_question(template, anchor))
        candidates.append(
            _true_false_question(template, anchor, template.category)
        )
        options, _ = _category_options(
            template.category,
            f"{template.id}|tf_false",
        )
        claimed = next(
            (option for option in options if option != template.category),
            sorted(CATS)[0],
        )
        candidates.append(_true_false_question(template, anchor, claimed))
        find_question = _find_error_question(template, anchor)
        if find_question is not None:
            candidates.append(find_question)
        fill_question = _fill_blank_question(template, anchor)
        if fill_question is not None:
            candidates.append(fill_question)
    return candidates


def _rank_anchors(
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    allowed_knowledge_codes: set[str] | None = None,
) -> list[dict[str, Any]]:
    category_frequencies = Counter(
        str(row.get("category") or "").strip()
        for row in schedule
        if str(row.get("category") or "").strip()
    )
    mastery_by_code = {
        str(item.get("code") or "").strip(): item
        for item in mastery_summary
    }
    anchors: list[dict[str, Any]] = []
    for row in schedule:
        uuid = str(row.get("uuid") or "").strip()
        display_id = str(row.get("display_id") or "").strip()
        category = str(row.get("category") or "").strip()
        knowledge = str(row.get("knowledge") or "").strip()
        knowledge_code = knowledge[:3]
        if (
            not uuid
            or not display_id
            or category not in CATS
            or knowledge_code not in KNOWLEDGE
            or not templates_for_category(category)
        ):
            continue
        if (
            allowed_knowledge_codes
            and knowledge_code not in allowed_knowledge_codes
        ):
            continue
        mastery = mastery_by_code.get(knowledge_code) or {}
        mastery_score = int(mastery.get("mastery_score") or 0)
        frequency = int(category_frequencies.get(category, 0))
        due_now = bool(row.get("due_now"))
        overdue_days = int(row.get("overdue_days") or 0)
        last_verdict = str(row.get("last_verdict") or "").strip()
        priority_score = (
            (120 if due_now else 0)
            + min(frequency, 8) * 6
            + int((100 - mastery_score) * 0.35)
            + min(overdue_days, 7) * 5
            + (
                15
                if last_verdict not in {"", "正确", "未重做", "历史已重做"}
                else 0
            )
        )
        reason_parts = []
        if due_now:
            reason_parts.append("当前到期")
        if overdue_days:
            reason_parts.append(f"逾期 {overdue_days} 天")
        reason_parts.append(f"该错因历史 {frequency} 条")
        reason_parts.append(f"{knowledge_code} 掌握度 {mastery_score}")
        anchors.append(
            {
                "uuid": uuid,
                "display_id": display_id,
                "category": category,
                "knowledge": knowledge,
                "mastery_score": mastery_score,
                "frequency": frequency,
                "_score": priority_score,
                "selection_reason": " · ".join(reason_parts),
            }
        )
    anchors.sort(
        key=lambda item: (
            -item["_score"],
            -item["frequency"],
            item["mastery_score"],
            item["display_id"],
        )
    )
    unique_categories: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    seen_categories: set[str] = set()
    for anchor in anchors:
        if anchor["category"] not in seen_categories:
            seen_categories.add(anchor["category"])
            unique_categories.append(anchor)
        else:
            remaining.append(anchor)
    return unique_categories + remaining


def _question_key(question: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(question.get("template_id") or ""),
        str(question.get("type") or ""),
        str(question.get("variant") or ""),
    )


def build_mixed_quiz(
    schedule: list[dict[str, Any]],
    mastery_summary: list[dict[str, Any]],
    *,
    size: int = QUIZ_SIZE,
    allowed_knowledge_codes: set[str] | None = None,
) -> list[dict[str, Any]]:
    size = max(1, min(int(size), QUIZ_SIZE + 4))
    anchors = _rank_anchors(
        schedule,
        mastery_summary,
        allowed_knowledge_codes,
    )
    if not anchors:
        return []
    candidates_by_anchor = {
        anchor["uuid"]: [
            question
            for question in _candidates_for_anchor(anchor)
            if not validate_quiz_question(question)
        ]
        for anchor in anchors
    }
    selected: list[dict[str, Any]] = []
    selected_keys: set[tuple[str, str, str]] = set()
    used_templates: set[str] = set()
    anchor_counts: Counter[str] = Counter()

    def choose(
        slot_type: str,
        prefer_answer: str | None = None,
    ) -> bool:
        preference_passes = (
            [prefer_answer, None] if prefer_answer else [None]
        )
        for preferred in preference_passes:
            for unique_template, anchor_cap in (
                (True, True),
                (True, False),
                (False, True),
                (False, False),
            ):
                for anchor in anchors:
                    anchor_uuid = anchor["uuid"]
                    if anchor_cap and anchor_counts[anchor_uuid] >= 2:
                        continue
                    for question in candidates_by_anchor[anchor_uuid]:
                        if question["type"] != slot_type:
                            continue
                        question_key = _question_key(question)
                        if question_key in selected_keys:
                            continue
                        if (
                            unique_template
                            and question["template_id"] in used_templates
                        ):
                            continue
                        if (
                            preferred
                            and slot_type == "true_false"
                            and question["answer_text"] != preferred
                        ):
                            continue
                        selected.append(question)
                        selected_keys.add(question_key)
                        used_templates.add(question["template_id"])
                        anchor_counts[anchor_uuid] += 1
                        return True
        return False

    plan: list[tuple[str, str | None]] = [
        ("find_error", None),
        ("choice", None),
        ("true_false", "正确"),
        ("fill_blank", None),
        ("true_false", "错误"),
        ("find_error", None),
    ]
    for slot_type, preferred in plan:
        if len(selected) >= size:
            break
        if not choose(slot_type, preferred) and preferred:
            choose(slot_type)

    if len(selected) < size:
        for anchor in anchors:
            if len(selected) >= size:
                break
            for question in candidates_by_anchor[anchor["uuid"]]:
                if len(selected) >= size:
                    break
                if _question_key(question) in selected_keys:
                    continue
                if question["template_id"] in used_templates:
                    continue
                if anchor_counts[anchor["uuid"]] >= 2:
                    continue
                selected.append(question)
                selected_keys.add(_question_key(question))
                used_templates.add(question["template_id"])
                anchor_counts[anchor["uuid"]] += 1

    if len(selected) < size:
        for anchor in anchors:
            if len(selected) >= size:
                break
            for question in candidates_by_anchor[anchor["uuid"]]:
                if len(selected) >= size:
                    break
                question_key = _question_key(question)
                if question_key in selected_keys:
                    continue
                selected.append(question)
                selected_keys.add(question_key)
                anchor_counts[anchor["uuid"]] += 1

    selected = [
        question
        for question in selected
        if not validate_quiz_question(question)
    ]
    for index, question in enumerate(selected[:size], start=1):
        question["id"] = f"q{index}"
    return selected[:size]


def _normalize_answer(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def grade_mixed_quiz(
    questions: list[dict[str, Any]],
    responses: dict[str, str],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for question in questions:
        question_id = str(question.get("id") or "")
        user_answer = str(responses.get(question_id) or "").strip()
        if question.get("type") == "fill_blank":
            accepted = {
                _normalize_answer(item)
                for item in (
                    question.get("acceptable_answers")
                    or [question.get("answer_text")]
                )
            }
            correct = bool(user_answer) and _normalize_answer(user_answer) in accepted
        else:
            correct = bool(user_answer) and user_answer == str(
                question.get("answer_text") or ""
            ).strip()
        results.append(
            {
                "question_id": question_id,
                "correct": correct,
                "answered": bool(user_answer),
                "user_answer": user_answer,
                "correct_answer": str(question.get("answer_text") or "").strip(),
            }
        )
    return results


def build_quiz_anchor_summaries(
    questions: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    result_map = {
        str(result.get("question_id") or ""): result
        for result in results
    }
    groups: dict[str, dict[str, Any]] = {}
    for index, question in enumerate(questions, start=1):
        anchor_uuid = str(question.get("anchor_uuid") or "")
        if not anchor_uuid:
            continue
        group = groups.setdefault(
            anchor_uuid,
            {
                "anchor_uuid": anchor_uuid,
                "anchor_display_id": str(
                    question.get("anchor_display_id") or ""
                ),
                "category": str(question.get("anchor_category") or ""),
                "knowledge": str(question.get("knowledge") or ""),
                "knowledge_name": str(question.get("knowledge_name") or ""),
                "selection_reason": str(question.get("selection_reason") or ""),
                "total": 0,
                "correct": 0,
                "items": [],
            },
        )
        result = result_map.get(str(question.get("id") or "")) or {}
        is_correct = bool(result.get("correct"))
        group["total"] += 1
        group["correct"] += 1 if is_correct else 0
        group["items"].append((index, question, result, is_correct))

    summaries: list[dict[str, Any]] = []
    for group in groups.values():
        total = int(group["total"])
        correct = int(group["correct"])
        verdict = "正确" if total > 0 and correct == total else "错误"
        wrong_numbers = [
            f"第 {index} 题"
            for index, _question, _result, is_correct in group["items"]
            if not is_correct
        ]
        answer_summary = "；".join(
            f"第 {index} 题："
            f"{str(result.get('user_answer') or '').strip() or '未作答'}"
            for index, _question, result, _is_correct in group["items"]
        )
        if verdict == "正确":
            reason = f"混合小测 {correct}/{total} 正确；已回写本次掌握度与复习排期。"
            suggestion = "保持当前节奏，下次复习会按连续通过结果顺延。"
        else:
            wrong_text = "、".join(wrong_numbers) or "存在未作答题目"
            reason = f"混合小测 {correct}/{total} 正确；错题：{wrong_text}。"
            suggestion = "已回到到期复习队列，并计入对应知识点的薄弱项。"
        summaries.append(
            {
                **group,
                "verdict": verdict,
                "reason": reason,
                "suggestion": suggestion,
                "answer_summary": "[混合小测] " + answer_summary,
            }
        )
    return summaries
