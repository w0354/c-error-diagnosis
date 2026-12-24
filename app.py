from __future__ import annotations

import hashlib
import html
import importlib
import re
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
_MODULE_DIGEST_STATE = "_c_diagnosis_module_digests"
_LOCAL_MODULE_ORDER = (
    "compiler_tool",
    "runtime_tool",
    "compiler_classifier",
    "validator",
    "supabase_store",
    "diagnose",
    "practice_templates",
    "mixed_quiz",
    "redo_review",
    "knowledge_mastery",
    "review_scheduler",
    "review_challenge",
    "study_planner",
    "plan_report",
    "code_diff",
    "learning_sheet",
    "record_search",
    "agent",
)


def _refresh_local_modules() -> None:
    """Refresh changed local modules before importing them in this run."""
    lock = getattr(sys, "_c_diagnosis_module_reload_lock", None)
    if lock is None:
        lock = threading.RLock()
        setattr(sys, "_c_diagnosis_module_reload_lock", lock)
    with lock:
        digests = getattr(sys, _MODULE_DIGEST_STATE, {})
        current_digests = {
            module_name: hashlib.sha256(
                (HERE / f"{module_name}.py").read_bytes()
            ).hexdigest()
            for module_name in _LOCAL_MODULE_ORDER
        }
        changed = any(
            digests.get(module_name) != digest
            for module_name, digest in current_digests.items()
        )
        if changed:
            importlib.invalidate_caches()
            for module_name in _LOCAL_MODULE_ORDER:
                module = sys.modules.get(module_name)
                if module is None:
                    importlib.import_module(module_name)
                else:
                    importlib.reload(module)
        digests.update(current_digests)
        setattr(sys, _MODULE_DIGEST_STATE, digests)


_refresh_local_modules()

from agent import diagnose_with_agent, regenerate_practice_sections
from code_diff import render_code_comparison
from diagnose import DiagnosisError, api_key_configured
from learning_sheet import build_learning_sheet
from plan_report import build_plan_report
from mixed_quiz import (
    build_mixed_quiz,
    build_quiz_anchor_summaries,
    grade_mixed_quiz,
)
from practice_templates import (
    TEMPLATES,
    template_by_id,
    templates_for_category,
    validate_template,
)
from record_search import filter_records_by_query
from redo_review import review_redo
from knowledge_mastery import (
    KNOWLEDGE_NAMES,
    build_mastery_summary,
    select_targeted_review,
)
from study_planner import (
    OBJECTIVE_PASS_RATIO,
    OBJECTIVE_QUIZ_SIZE,
    SCHEMA_VERSION,
    build_study_plan,
    parse_learning_goal,
    summarize_objective_results,
    sync_study_plan,
)
from review_challenge import (
    build_challenge_header_html,
    build_review_queue,
    summarize_challenge,
)
from runtime_tool import run_runtime_demo_sample, runtime_summary_lines
from review_scheduler import build_review_schedule, select_daily_review
from supabase_store import (
    SupabaseError,
    find_record,
    insert_record,
    insert_redo_attempt,
    list_records,
    list_redo_attempts,
    list_recent_redo_attempts,
    update_redo,
)
from validator import CATS, SPECIAL_CATS, check
from validator import parse as parse_sections


CSV_PATH = HERE / "records_v3.csv"
CODES_DIR = HERE / "codes"
ROW_FIELDS = [
    "日期",
    "章节",
    "代码片段",
    "报错信息",
    "我判的类别",
    "它判的类别",
    "对不对",
    "知识点",
    "重做结果",
    "来源",
]
DB_TEXT_FIELDS = [
    "problem_text",
    "student_code",
    "practice_scenario",
    "practice_code",
    "practice_answer",
    "practice_correct_code",
    "correct_code",
    "explanation",
    "raw_response",
]
CHAPTER = {
    "K01": "第1章",
    "K02": "第3章",
    "K03": "第3章",
    "K04": "第3章",
    "K05": "第3章",
    "K06": "第4章",
    "K07": "第5章",
    "K08": "第6章",
    "K09": "第6章",
    "K10": "第7章",
    "K11": "第7章",
    "K12": "第8章",
    "K13": "第8章",
    "K14": "第9章",
    "K15": "第10章",
}
CATEGORY_ALIASES = {
    "逻辑错误（整数除法）": "整数除法与除零",
    "逻辑错误(整数除法)": "整数除法与除零",
    "数据下标越界": "数组下标越界",
    "输入输出格式问题": "输入输出格式",
}


@st.cache_data(ttl=10, show_spinner=False)
def fetch_records(owner_code: str = "owner") -> list[dict]:
    return list_records(owner_code=owner_code, timeout=8)


@st.cache_data(ttl=10, show_spinner=False)
def fetch_redo_attempts(owner_code: str = "owner") -> list[dict]:
    return list_recent_redo_attempts(owner_code, limit=1000)


@st.cache_data(ttl=300, show_spinner=False)
def cached_template_validation(template_id: str) -> dict:
    template = template_by_id(template_id)
    if template is None:
        return {"ok": False, "issues": ["模板不存在"]}
    return validate_template(template)


@st.cache_data(ttl=300, show_spinner=False)
def cached_runtime_demo_sample() -> dict:
    return run_runtime_demo_sample()


def load_rows(owner_code: str = "owner") -> pd.DataFrame:
    try:
        rows = fetch_records(owner_code)
        st.session_state["supabase_error"] = ""
    except SupabaseError as exc:
        st.session_state["supabase_error"] = str(exc)
        return pd.DataFrame(columns=ROW_FIELDS + DB_TEXT_FIELDS + ["数据库ID", "显示编号"])

    data = []
    for row in rows:
        view_row = {
            "数据库ID": str(row.get("id", "")),
            "日期": str(row.get("date_label") or ""),
            "章节": str(row.get("chapter") or ""),
            "代码片段": str(row.get("display_id") or ""),
            "显示编号": str(row.get("display_id") or ""),
            "报错信息": str(row.get("compiler_error") or ""),
            "我判的类别": str(row.get("my_category") or ""),
            "它判的类别": str(row.get("ai_category") or ""),
            "对不对": "",
            "知识点": str(row.get("knowledge") or ""),
            "重做结果": str(row.get("redo_status") or "未重做"),
            "来源": str(row.get("source") or ""),
        }
        for field in DB_TEXT_FIELDS:
            view_row[field] = str(row.get(field) or "")
        data.append(view_row)
    return pd.DataFrame(
        data,
        columns=ROW_FIELDS + DB_TEXT_FIELDS + ["数据库ID", "显示编号"],
    )


def normalize_category(value: object) -> str:
    value = str(value).strip()
    value = CATEGORY_ALIASES.get(value, value)
    for category in CATS:
        if value == category or value.startswith(category + "（") or value.startswith(category + "("):
            return category
    return value


def normalize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["它判的类别"] = df["它判的类别"].map(normalize_category)
    df["重做结果"] = (
        df["重做结果"]
        .fillna("未重做")
        .astype(str)
        .str.strip()
        .replace({"": "未重做", "None": "未重做", "nan": "未重做", "NaN": "未重做"})
    )
    if "显示编号" not in df.columns:
        display_ids = []
        for index, raw_id in zip(df.index, df["代码片段"]):
            code_id = str(raw_id).strip()
            looks_like_image = bool(code_id) and Path(code_id).suffix.lower() in {
                ".png",
                ".jpg",
                ".jpeg",
            }
            display_ids.append(code_id if looks_like_image else f"H{int(index) + 1:03d}")
        df["显示编号"] = display_ids
    return df


def clean_code(text: str) -> str:
    lines = str(text).splitlines()
    out = []
    started = False
    for line in lines:
        stripped = line.strip()
        if not started:
            if stripped.startswith("#"):
                started = True
                out.append(line)
            continue
        if re.match(r"^题\s*\d", stripped):
            continue
        out.append(line)
    return "\n".join(out).strip()


def parse_result(text: str) -> dict:
    sections = parse_sections(text)
    return {
        "原文核对": sections.get("原文核对", ""),
        "错因类别": sections.get("错因类别", ""),
        "判断依据": sections.get("判断依据", ""),
        "知识点": sections.get("知识点", ""),
        "复习方向": sections.get("复习方向", ""),
        "同类题情景": sections.get("同类题情景", ""),
        "同类题代码": sections.get("同类题代码", ""),
        "同类题答案": sections.get("同类题答案", ""),
        "同类题正确代码": sections.get("同类题正确代码", ""),
        "正确代码": sections.get("正确代码", ""),
        "逐行说明": sections.get("逐行说明", ""),
    }


def save_record(
    code_id: str,
    source: str,
    chapter: str,
    my_category: str,
    redo: str,
    code: str,
    compiler_error: str,
    problem: str,
    result: dict,
    raw_response: str,
    owner_code: str = "owner",
) -> None:
    insert_record(
        {
            "display_id": code_id,
            "date_label": date.today().strftime("%Y-%m-%d"),
            "chapter": chapter,
            "source": source,
            "compiler_error": compiler_error.strip() or "无",
            "my_category": my_category,
            "ai_category": result["错因类别"],
            "knowledge": result["知识点"],
            "redo_status": redo,
            "problem_text": problem.strip(),
            "student_code": clean_code(code),
            "practice_scenario": result["同类题情景"],
            "practice_code": clean_code(result["同类题代码"]),
            "practice_answer": result["同类题答案"],
            "practice_correct_code": clean_code(result["同类题正确代码"]),
            "correct_code": clean_code(result["正确代码"]),
            "explanation": result["逐行说明"],
            "raw_response": raw_response,
        },
        owner_code=owner_code,
    )


def mark_done(record_uuid: str, owner_code: str = "owner") -> int:
    if not record_uuid:
        return 0
    return update_redo(record_uuid, owner_code=owner_code)


def history_summary(df: pd.DataFrame) -> str:
    top3 = df.loc[df["它判的类别"].isin(CATS), "它判的类别"].value_counts().head(3)
    recent = df["知识点"].dropna().astype(str).tail(3).tolist()
    return (
        "这是我最近的错误统计："
        + "、".join(f"{name}（{count}次）" for name, count in top3.items())
        + "。最近练过的知识点："
        + "、".join(recent)
        + "。请结合这些诊断下面的代码。"
    )


def quality_status(record_id: str) -> dict | None:
    path = HERE / "runtime_audit.csv"
    if not path.exists():
        return None
    audit = pd.read_csv(path, encoding="utf-8-sig")
    if "记录" not in audit.columns:
        return None
    matches = audit[audit["记录"].astype(str) == str(record_id)]
    if matches.empty:
        return None
    row = matches.iloc[0]
    problems = str(row.get("问题") or "").strip()
    reproduced = str(row.get("同类题错误复现") or "").strip()
    output_match = str(row.get("原题输出匹配") or "").strip()
    if problems:
        status = "待修复"
    elif output_match == "False":
        status = "原题输出不匹配"
    elif reproduced == "是":
        status = "通过（错误已复现）"
    else:
        status = "通过（编译错误符合预期）"
    return {
        "status": status,
        "problems": problems,
        "output_match": output_match,
        "reproduced": reproduced,
        "compile": str(row.get("同类题编译") or ""),
    }


def render_submitted_comparison(
    submitted_code: str,
    correct_code: str,
    *,
    show_full_code: bool = True,
) -> None:
    st.markdown("#### 我的提交与正确代码对照")
    options = {
        "left_label": "我的提交",
        "right_label": "正确代码",
        "title": "重做代码对照",
        "subtitle": "左侧是本次提交，右侧是正确代码",
        "identical_message": "本次提交与正确代码完全一致，没有剩余差异。",
    }
    try:
        render_code_comparison(submitted_code, correct_code, **options)
    except TypeError as exc:
        if "unexpected keyword" not in str(exc):
            raise
        render_code_comparison(submitted_code, correct_code)
    if show_full_code:
        st.markdown("**完整正确代码**")
        st.code(correct_code or "无", language="c")


def render_redo_verifier(record, record_uuid: str, owner_code: str) -> None:
    practice_code = str(record.get("practice_code", "")).strip()
    correct_code = str(record.get("practice_correct_code", "")).strip()
    answer_text = str(record.get("practice_answer", "")).strip()
    display_id = str(record.get("显示编号", "")).strip()
    if not practice_code:
        return

    st.markdown("#### 同类题重做（助手新出的题）")
    st.caption(
        "这里提交的是上方同类题的答案，不是你原来的错题；"
        "系统只做编译检查和语义复核，不执行代码，也不会自动改写原题重做状态。"
    )
    with st.form(f"redo_form_{record_uuid}"):
        redo_code = st.text_area(
            "我的同类题重做代码",
            key=f"redo_code_{record_uuid}",
            height=240,
            placeholder="输入你修改后的完整 C 程序。",
        )
        submitted = st.form_submit_button("提交同类题重做")

    if submitted:
        try:
            result = review_redo(
                same_type_code=practice_code,
                redo_code=redo_code,
                correct_code=correct_code,
                answer_text=answer_text,
            )
            result["submitted_code"] = redo_code.strip()
            st.session_state[f"redo_review_{record_uuid}"] = result
            try:
                insert_redo_attempt(
                    record_uuid=record_uuid,
                    owner_code=owner_code,
                    mode="practice",
                    submitted_code=redo_code,
                    compiler_status=result["compiler"].get("status", ""),
                    verdict=result["verdict"],
                    reason=result.get("reason", ""),
                    suggestion=result.get("suggestion", ""),
                )
                fetch_redo_attempts.clear()
            except SupabaseError:
                st.warning("复核完成，但重做历史表尚未创建，本次结果未持久化。")
            if result["verdict"] == "正确":
                st.success("同类题重做正确。")
        except DiagnosisError as exc:
            st.error(str(exc))

    saved = st.session_state.get(f"redo_review_{record_uuid}")
    if saved:
        st.info(
            f"同类题重做结论：{saved['verdict']}　"
            f"编译器：{saved['compiler'].get('status', '未知')}"
        )
        if saved.get("reason"):
            st.write("**原因：** " + saved["reason"])
        if saved.get("suggestion"):
            st.write("**下一步：** " + saved["suggestion"])
        compiler_errors = (saved.get("compiler") or {}).get("errors") or []
        if compiler_errors:
            st.markdown("**编译器错误：**")
            st.code("\n".join(str(item) for item in compiler_errors[:8]), language="text")
        with st.expander("查看同类题答案（提交后）"):
            st.write(answer_text or "无")
        submitted_code = str(saved.get("submitted_code") or "").strip()
        if submitted_code and correct_code:
            render_submitted_comparison(submitted_code, correct_code)
        else:
            with st.expander("查看同类题正确代码（提交后）"):
                st.code(correct_code or "无", language="c")


def render_original_redo(record, record_uuid: str, owner_code: str) -> None:
    original_code = str(record.get("student_code", "")).strip()
    correct_code = str(record.get("correct_code", "")).strip()
    problem_text = str(record.get("problem_text", "")).strip()
    if not original_code or not correct_code:
        return

    st.markdown("#### 原题重做（你原来错的题）")
    st.caption(
        "这里提交的是原题的修改版，不是助手新出的同类题；"
        "提交前不显示参考代码，只有原题重做通过才会更新原题重做状态。"
    )
    with st.form(f"original_redo_form_{record_uuid}"):
        redo_code = st.text_area(
            "我的原题重做代码",
            key=f"original_redo_code_{record_uuid}",
            height=240,
            placeholder="输入你修改后的完整 C 程序。",
        )
        submitted = st.form_submit_button("提交原题重做")

    if submitted:
        try:
            result = review_redo(
                same_type_code=original_code,
                redo_code=redo_code,
                correct_code=correct_code,
                problem_text=problem_text,
                mode="original",
            )
            result["submitted_code"] = redo_code.strip()
            st.session_state[f"original_redo_review_{record_uuid}"] = result
            try:
                insert_redo_attempt(
                    record_uuid=record_uuid,
                    owner_code=owner_code,
                    mode="original",
                    submitted_code=redo_code,
                    compiler_status=result["compiler"].get("status", ""),
                    verdict=result["verdict"],
                    reason=result.get("reason", ""),
                    suggestion=result.get("suggestion", ""),
                )
                fetch_redo_attempts.clear()
            except SupabaseError:
                st.warning("复核完成，但重做历史表尚未创建，本次结果未持久化。")
            if result["verdict"] == "正确":
                update_redo(record_uuid, owner_code=owner_code)
                fetch_records.clear()
                st.success("原题重做正确，已将原题标记为已重做。")
        except DiagnosisError as exc:
            st.error(str(exc))

    saved = st.session_state.get(f"original_redo_review_{record_uuid}")
    if saved:
        st.info(
            f"原题重做结论：{saved['verdict']}　"
            f"编译器：{saved['compiler'].get('status', '未知')}"
        )
        if saved.get("reason"):
            st.write("**原因：** " + saved["reason"])
        if saved.get("suggestion"):
            st.write("**下一步：** " + saved["suggestion"])
        compiler_errors = (saved.get("compiler") or {}).get("errors") or []
        if compiler_errors:
            st.markdown("**编译器错误：**")
            st.code("\n".join(str(item) for item in compiler_errors[:8]), language="text")
        submitted_code = str(saved.get("submitted_code") or "").strip()
        if submitted_code and correct_code:
            render_submitted_comparison(submitted_code, correct_code)
        else:
            with st.expander("查看原题正确代码（提交后）"):
                st.code(correct_code, language="c")


def render_redo_history(record_uuid: str, owner_code: str, record) -> None:
    try:
        attempts = list_redo_attempts(record_uuid, owner_code, limit=5)
    except SupabaseError:
        st.caption("历史重做记录表尚未创建，当前重做结果仍可查看。")
        return
    if not attempts:
        return
    with st.expander("历史重做记录"):
        for attempt in attempts:
            raw_mode = str(attempt.get("mode") or "").strip()
            quiz_attempt = (
                str(attempt.get("compiler_status") or "").strip() == "混合小测"
            )
            if raw_mode == "original":
                mode = "原题"
            elif quiz_attempt:
                mode = "混合小测"
            else:
                mode = "同类题"
            correct_code = str(
                record.get(
                    "correct_code"
                    if raw_mode == "original"
                    else "practice_correct_code",
                    "",
                )
            ).strip()
            st.markdown(
                f"**{mode}｜{attempt.get('verdict', '未知')}** "
                f"（{attempt.get('created_at', '')}）"
            )
            if attempt.get("reason"):
                st.caption(attempt["reason"])
            if attempt.get("submitted_code"):
                if quiz_attempt:
                    st.caption("本次作答：" + str(attempt["submitted_code"]))
                elif correct_code:
                    render_submitted_comparison(
                        attempt["submitted_code"],
                        correct_code,
                        show_full_code=False,
                    )
                else:
                    st.markdown("**本次提交代码**")
                    st.code(attempt["submitted_code"], language="c")


def schedule_rows_to_review_dataframe(rows: list[dict]) -> pd.DataFrame:
    review_records = []
    for row in rows:
        overdue_days = int(row.get("overdue_days") or 0)
        review_records.append(
            {
                "数据库ID": row.get("uuid", ""),
                "显示编号": row.get("display_id", ""),
                "它判的类别": row.get("category", ""),
                "知识点": row.get("knowledge", ""),
                "problem_text": row.get("problem_text", ""),
                "student_code": row.get("student_code", ""),
                "correct_code": row.get("correct_code", ""),
                "复习原因": row.get("review_reason", ""),
                "连续通过": int(row.get("streak") or 0),
                "下次复习": f"已逾期 {overdue_days} 天"
                if overdue_days > 0
                else "今天",
            }
        )
    return pd.DataFrame(
        review_records,
        columns=[
            "数据库ID",
            "显示编号",
            "它判的类别",
            "知识点",
            "problem_text",
            "student_code",
            "correct_code",
            "复习原因",
            "连续通过",
            "下次复习",
        ],
    )


def compatible_select_daily_review(
    schedule: list[dict],
    limit: int = 3,
) -> tuple[list[dict], int]:
    try:
        return select_daily_review(
            schedule,
            limit=limit,
            eligible_only=True,
        )
    except TypeError as exc:
        if "unexpected keyword" not in str(exc):
            raise
        eligible = [
            row
            for row in schedule
            if row.get("due_now")
            and row.get("category")
            and str(row.get("student_code") or "").strip()
            and str(row.get("correct_code") or "").strip()
        ]
        return select_daily_review(eligible, limit=limit)


def render_targeted_review_section(schedule: list[dict], owner_code: str) -> None:
    mastery = build_mastery_summary(schedule)
    selectable = [item for item in mastery if item["eligible_count"] > 0]
    with st.container(border=True):
        st.html(
            '<div style="border:1px solid rgba(245,158,11,.38);border-radius:18px;'
            "padding:20px 22px;background:linear-gradient(135deg,"
            "rgba(245,158,11,.20),rgba(249,115,22,.10),rgba(251,191,36,.08));"
            'font-family:system-ui,sans-serif;">'
            '<div style="font-size:.72rem;letter-spacing:.12em;opacity:.62;'
            'font-weight:800;">WEAK KNOWLEDGE TRAINING</div>'
            '<div style="font-size:1.35rem;font-weight:800;margin-top:3px;">'
            "薄弱知识点专项复习</div>"
            '<div style="font-size:.84rem;opacity:.72;margin-top:4px;">'
            "由错题、重做和连续通过数据计算掌握度，主动加练薄弱知识点</div>"
            "</div>"
        )
        if not selectable:
            st.info("当前没有代码完整的错题可用于专项复习。")
            return

        weakest = sorted(
            selectable,
            key=lambda item: (
                item["mastery_score"],
                -item["due_count"],
                -item["record_count"],
                item["code"],
            ),
        )[0]
        option_codes = [item["code"] for item in selectable]
        names = {item["code"]: item["name"] for item in selectable}
        selected_code = st.selectbox(
            "选择专项知识点",
            option_codes,
            index=option_codes.index(weakest["code"]),
            format_func=lambda code: f"{code}｜{names[code]}",
            key=f"targeted_knowledge_{owner_code}",
        )
        selected = next(item for item in selectable if item["code"] == selected_code)
        st.html(
            '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));'
            'gap:8px;margin:10px 0 12px;font-family:system-ui,sans-serif;">'
            '<div style="padding:10px;border-radius:10px;background:rgba(245,158,11,.10);">'
            '<div style="font-size:.72rem;opacity:.64;">掌握度</div>'
            f'<div style="font-size:1.15rem;font-weight:800;">{selected["mastery_score"]}</div></div>'
            '<div style="padding:10px;border-radius:10px;background:rgba(245,158,11,.10);">'
            '<div style="font-size:.72rem;opacity:.64;">掌握状态</div>'
            f'<div style="font-size:1rem;font-weight:800;">{html.escape(selected["status"])}</div></div>'
            '<div style="padding:10px;border-radius:10px;background:rgba(245,158,11,.10);">'
            '<div style="font-size:.72rem;opacity:.64;">可练 / 到期</div>'
            f'<div style="font-size:1rem;font-weight:800;">{selected["eligible_count"]} / {selected["due_count"]}</div></div>'
            "</div>"
        )
        st.caption(
            f"共 {selected['record_count']} 条错题，累计重做 {selected['attempt_count']} 次，"
            f"最高连续通过 {selected['max_streak']} 次。"
        )
        if st.button(
            "开始专项复习",
            key=f"start_targeted_review_{owner_code}",
            type="primary",
            use_container_width=True,
        ):
            target_rows = select_targeted_review(
                schedule,
                selected_code,
                limit=3,
            )
            target_dataframe = schedule_rows_to_review_dataframe(target_rows)
            target_queue = build_review_queue(target_dataframe)
            if not target_queue:
                st.info("这个知识点目前没有可练习的代码完整错题。")
            else:
                state_key = f"targeted_review_{owner_code}"
                knowledge_name = names[selected_code]
                st.session_state[state_key] = {
                    "queue": target_queue,
                    "index": 0,
                    "results": [],
                    "attempts": [],
                    "current_attempts": 0,
                    "last_feedback": None,
                    "persistence_warning": "",
                    "completed": False,
                    "just_passed": "",
                    "title": f"{selected_code}｜{knowledge_name} 专项复习",
                    "subtitle": "根据掌握度与历史错误优先级安排的专项训练",
                    "restart_label": "重新选择专项题",
                    "theme": "amber",
                }
                st.rerun()


def render_mastery_details_expander(schedule: list[dict]) -> None:
    mastery = build_mastery_summary(schedule)
    with st.expander("查看 K01–K15 掌握度明细"):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "知识点": f"{item['code']}｜{item['name']}",
                        "错题数": item["record_count"],
                        "重做次数": item["attempt_count"],
                        "最高连续通过": item["max_streak"],
                        "到期可练": item["due_count"],
                        "掌握度": item["mastery_score"],
                        "状态": item["status"],
                    }
                    for item in mastery
                ]
            ),
            width="stretch",
            hide_index=True,
        )


def render_review_challenge(
    review_dataframe,
    owner_code: str,
    *,
    state_key_name: str | None = None,
    challenge_title: str = "今日复习闯关",
    challenge_subtitle: str = "根据重做结果和间隔复习计划，一关一关完成原题重做",
    start_label: str = "开始今日复习闯关",
    restart_label: str = "重新选择今日复习题",
    challenge_theme: str = "blue",
) -> None:
    state_key = state_key_name or f"review_challenge_{owner_code}"
    namespace = "daily" if state_key_name is None else state_key_name
    state = st.session_state.get(state_key)
    if state is None:
        with st.container(border=True):
            eligible = build_review_queue(review_dataframe)
            st.html(
                build_challenge_header_html(
                    {
                        "queue": eligible,
                        "results": [],
                        "index": 0,
                        "completed": False,
                        "title": challenge_title,
                        "subtitle": challenge_subtitle,
                        "theme": challenge_theme,
                    }
                )
            )
            if not eligible:
                st.info(
                    "今天没有到期的可练习题目。缺少原题或正确代码的记录"
                    "不会进入闯关，明天会根据重做历史继续安排。"
                )
                return
            preview_items = []
            for item in eligible:
                preview_items.append(
                    '<div style="display:flex;align-items:center;gap:8px;'
                    "flex-wrap:wrap;padding:7px 10px;margin-top:6px;"
                    "border-radius:9px;background:rgba(255,255,255,.42);"
                    'font-family:system-ui,sans-serif;font-size:.82rem;">'
                    '<span style="font-weight:800;">'
                    f"{html.escape(str(item.get('display_id') or ''))}</span>"
                    '<span style="opacity:.68;">'
                    f"{html.escape(str(item.get('category') or ''))}</span>"
                    '<span style="opacity:.72;">推荐原因：'
                    f"{html.escape(str(item.get('review_reason') or '今日到期'))}"
                    f" · 连续通过 {int(item.get('streak') or 0)} 次</span>"
                    "</div>"
                )
            st.html(
                '<div style="margin:2px 0 12px;">'
                + "".join(preview_items)
                + "</div>"
            )
            if state_key_name is None:
                st.caption(
                    "推荐依据：按到期状态、上次结果、连续通过、错因历史频次和逾期天数排序；"
                    "每天最多 3 题，优先覆盖不同错因。"
                )
            if st.button(
                start_label,
                key=f"start_{namespace}_{owner_code}",
                type="primary",
                use_container_width=True,
            ):
                st.session_state[state_key] = {
                    "queue": eligible,
                    "index": 0,
                    "results": [],
                    "attempts": [],
                    "current_attempts": 0,
                    "last_feedback": None,
                    "persistence_warning": "",
                    "completed": False,
                    "just_passed": "",
                    "title": challenge_title,
                    "subtitle": challenge_subtitle,
                    "restart_label": restart_label,
                    "theme": challenge_theme,
                }
                st.rerun()
        return

    queue = state.get("queue") or []
    if not queue:
        del st.session_state[state_key]
        st.rerun()
    st.html(build_challenge_header_html(state))

    if state.get("completed"):
        summary = summarize_challenge(state)
        st.success(f"本轮{state.get('title') or challenge_title}完成。")
        summary1, summary2, summary3 = st.columns(3)
        summary1.metric("完成题目", f"{summary['completed']}/{summary['total']}")
        summary2.metric("首轮通过", f"{summary['first_try_correct']}/{summary['completed']}")
        summary3.metric("总提交次数", summary["attempts"])
        for result in state.get("results") or []:
            label = (
                f"{result['display_id']}：首次提交通过"
                if result.get("first_try")
                else f"{result['display_id']}：第 {result.get('attempts', 1)} 次提交通过"
            )
            st.write("- " + label)
        action1, action2 = st.columns(2)
        if action1.button(
            str(state.get("restart_label") or restart_label),
            key=f"restart_{namespace}_{owner_code}",
        ):
            del st.session_state[state_key]
            st.rerun()
        if action2.button("结束本轮", key=f"close_{namespace}_{owner_code}"):
            del st.session_state[state_key]
            st.rerun()
        return

    if state.get("just_passed"):
        st.success(
            f"上一关 {state['just_passed']} 已通过，自动进入下一关。"
        )

    index = int(state.get("index") or 0)
    item = queue[index]
    total = len(queue)
    st.progress(
        index / total,
        text=f"第 {index + 1} / {total} 题",
    )
    st.html(
        '<div style="display:flex;align-items:center;justify-content:'
        'space-between;gap:12px;flex-wrap:wrap;padding:13px 16px;'
        "margin:8px 0 14px;border:1px solid rgba(59,130,246,.28);"
        "border-radius:12px;background:rgba(59,130,246,.06);"
        'font-family:system-ui,sans-serif;">'
        '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">'
        '<span style="padding:4px 10px;border-radius:999px;background:#2563eb;'
        'color:white;font-size:.78rem;font-weight:800;">'
        f"第 {index + 1} 关</span>"
        '<span style="font-size:1rem;font-weight:800;">'
        f"{item['display_id']}</span>"
        '<span style="font-size:.82rem;opacity:.68;">'
        f"{item['category']} · {item['knowledge']}</span>"
        '<span style="font-size:.76rem;opacity:.72;">'
        f"推荐原因：{html.escape(str(item.get('review_reason') or '今日到期'))}"
        f" · 连续通过 {int(item.get('streak') or 0)} 次</span>"
        "</div>"
        '<span style="font-size:.78rem;opacity:.62;">'
        f"本轮共 {total} 关</span>"
        "</div>"
    )
    if item.get("problem_text"):
        st.markdown("**题目要求**")
        st.write(item["problem_text"])
    st.markdown("**原题代码**")
    st.code(item["student_code"], language="c")

    feedback = state.get("last_feedback")
    if feedback:
        verdict = str(feedback.get("verdict") or "未知")
        if verdict == "错误":
            st.error(f"本关暂未通过 · {verdict}")
        else:
            st.warning(f"本关暂未通过 · {verdict}")
        if feedback.get("reason"):
            st.markdown("**原因：** " + str(feedback["reason"]))
        if feedback.get("suggestion"):
            st.markdown("**下一步：** " + str(feedback["suggestion"]))
        compiler_errors = (feedback.get("compiler") or {}).get("errors") or []
        if compiler_errors:
            st.markdown("**编译器错误：**")
            st.code("\n".join(str(item) for item in compiler_errors[:8]), language="text")
    if state.get("persistence_warning"):
        st.warning("重做复核完成，但历史记录写入失败：" + state["persistence_warning"])

    attempt_number = int(state.get("current_attempts") or 0)
    safe_uuid = str(item.get("uuid") or "record")
    form_key = (
        f"{namespace}_form_{owner_code}_{safe_uuid}_{index}_{attempt_number}"
    )
    code_key = (
        f"{namespace}_code_{owner_code}_{safe_uuid}_{index}_{attempt_number}"
    )
    with st.form(form_key):
        redo_code = st.text_area(
            "写下你的通关代码",
            key=code_key,
            height=260,
            placeholder="输入修复后的完整 C 程序，提交后由编译器与复核流程判断是否通关。",
        )
        submitted = st.form_submit_button(
            "提交通关代码",
            type="primary",
        )

    if st.button("退出本轮", key=f"exit_{namespace}_{owner_code}"):
        del st.session_state[state_key]
        st.rerun()

    if submitted:
        if not str(redo_code or "").strip():
            st.error("请先输入修改后的代码。")
        else:
            try:
                with st.spinner("正在编译并复核通关代码，请稍候……"):
                    try:
                        result = review_redo(
                            same_type_code=item["student_code"],
                            redo_code=redo_code,
                            correct_code=item["correct_code"],
                            problem_text=item.get("problem_text", ""),
                            mode="original",
                        )
                    except DiagnosisError as exc:
                        state["current_attempts"] = attempt_number + 1
                        state["last_feedback"] = {
                            "verdict": "不能确定",
                            "reason": "复核服务暂时不可用：" + str(exc),
                            "suggestion": "请检查网络后再次点击“提交通关代码”。",
                            "compiler": {"errors": []},
                        }
                        state["persistence_warning"] = ""
                        st.session_state[state_key] = state
                        st.rerun()
                was_first_try = attempt_number == 0
                state["attempts"].append(
                    {
                        "display_id": item["display_id"],
                        "verdict": result.get("verdict", ""),
                        "submitted_code": redo_code,
                    }
                )
                state["current_attempts"] = attempt_number + 1
                persistence_warning = ""
                try:
                    insert_redo_attempt(
                        record_uuid=item["uuid"],
                        owner_code=owner_code,
                        mode="original",
                        submitted_code=redo_code,
                        compiler_status=result["compiler"].get("status", ""),
                        verdict=result["verdict"],
                        reason=result.get("reason", ""),
                        suggestion=result.get("suggestion", ""),
                    )
                    fetch_redo_attempts.clear()
                except SupabaseError as exc:
                    persistence_warning = str(exc)

                if result.get("verdict") == "正确":
                    try:
                        update_redo(
                            item["uuid"],
                            owner_code=owner_code,
                        )
                    except SupabaseError as exc:
                        state["last_feedback"] = result
                        state["persistence_warning"] = str(exc)
                        st.session_state[state_key] = state
                        st.rerun()
                    state["results"].append(
                        {
                            "display_id": item["display_id"],
                            "first_try": was_first_try,
                            "attempts": attempt_number + 1,
                        }
                    )
                    state["index"] = index + 1
                    state["current_attempts"] = 0
                    state["last_feedback"] = None
                    state["persistence_warning"] = ""
                    state["just_passed"] = item["display_id"]
                    if state["index"] >= total:
                        state["completed"] = True
                    st.session_state[state_key] = state
                    fetch_records.clear()
                    fetch_redo_attempts.clear()
                    st.rerun()

                state["last_feedback"] = result
                state["persistence_warning"] = persistence_warning
                st.session_state[state_key] = state
                st.rerun()
            except Exception as exc:
                st.error(
                    "提交处理失败，本次代码没有丢失。请稍后重试。"
                    f"错误信息：{exc}"
                )


def _quiz_next_review_text(row: dict | None) -> str:
    if not row:
        return "下次复习：写入成功后由复习调度更新"
    if row.get("due_now"):
        return "下次复习：今天（已到期）"
    due_at = str(row.get("due_at") or "").strip()
    try:
        due_text = datetime.fromisoformat(
            due_at.replace("Z", "+00:00")
        ).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        due_text = due_at[:10] or "待定"
    interval_days = int(row.get("interval_days") or 0)
    interval_text = f"（间隔 {interval_days} 天）" if interval_days else ""
    return f"下次复习：{due_text}{interval_text}"


def _new_mixed_quiz_state(
    owner_code: str,
    questions: list[dict],
) -> dict:
    seed = (
        f"{owner_code}|{datetime.now().isoformat()}|"
        + "|".join(
            f"{question.get('id')}:{question.get('template_id')}"
            for question in questions
        )
    )
    return {
        "schema_version": 2,
        "quiz_id": hashlib.sha256(seed.encode("utf-8")).hexdigest()[:10],
        "questions": questions,
        "index": 0,
        "answers": {},
        "submitted": False,
        "results": [],
        "anchor_summaries": [],
        "write_warnings": [],
    }


def _record_plan_objective_result(
    quiz_state: dict,
    questions: list[dict],
    results: list[dict],
) -> None:
    context = quiz_state.get("plan_context") or {}
    plan_state_key = str(context.get("state_key") or "").strip()
    task_id = str(context.get("task_id") or "").strip()
    if not plan_state_key or not task_id:
        return
    plan = st.session_state.get(plan_state_key)
    if not plan:
        return
    summary = summarize_objective_results(questions, results)
    for day_obj in plan.get("days") or []:
        for task in day_obj.get("tasks") or []:
            if str(task.get("id") or "") == task_id:
                task["objective_results"] = summary
                st.session_state[plan_state_key] = plan
                return


def render_mixed_quiz_cover(
    schedule: list[dict],
    mastery_summary: list[dict],
    owner_code: str,
) -> None:
    state_key = f"mixed_quiz_{owner_code}"
    with st.container(border=True):
        st.html(
            '<div style="border:1px solid rgba(16,185,129,.36);border-radius:18px;'
            "padding:20px 22px;background:linear-gradient(135deg,"
            "rgba(16,185,129,.17),rgba(5,150,105,.09),rgba(20,184,166,.06));"
            'font-family:system-ui,sans-serif;">'
            '<div style="font-size:.72rem;letter-spacing:.12em;opacity:.62;'
            'font-weight:800;">MIXED QUIZ</div>'
            '<div style="font-size:1.35rem;font-weight:800;margin-top:3px;">'
            "混合组卷小测</div>"
            '<div style="font-size:.84rem;opacity:.74;margin-top:4px;">'
            "判断 · 选择 · 找错 · 填空｜做完立即出分</div>"
            "</div>"
        )
        st.markdown("**题源：受控模板库（GCC 验证）自动组题**")
        st.caption(
            "优先抽到期记录、高频错因和低掌握度知识点；"
            "提交后显示解析，并回写掌握度与下次复习。"
        )
        st.caption(
            "每题带完整题目情景；加入小测前会检查情景非空、选项不重复、"
            "正确答案在选项内、填空答案能还原正确代码，不合格的题不会出现。"
        )
        if st.button(
            "开始混合小测",
            key=f"start_mixed_quiz_{owner_code}",
            type="primary",
            use_container_width=True,
        ):
            questions = build_mixed_quiz(
                schedule,
                mastery_summary,
                size=6,
            )
            if not questions:
                st.info(
                    "当前没有足够的可组题记录：需要记录同时具有"
                    "15 类错因之一和有效的 K01–K15 知识点。"
                )
            else:
                st.session_state[state_key] = _new_mixed_quiz_state(
                    owner_code,
                    questions,
                )
                st.rerun()


def render_mixed_quiz_page(
    schedule: list[dict],
    mastery_summary: list[dict],
    owner_code: str,
) -> None:
    state_key = f"mixed_quiz_{owner_code}"
    state = st.session_state.get(state_key)
    if state and int(state.get("schema_version") or 0) < 2:
        del st.session_state[state_key]
        st.rerun()
    with st.container(border=True):
        st.html(
            '<div style="border:1px solid rgba(16,185,129,.36);border-radius:18px;'
            "padding:20px 22px;background:linear-gradient(135deg,"
            "rgba(16,185,129,.17),rgba(5,150,105,.09),rgba(20,184,166,.06));"
            'font-family:system-ui,sans-serif;">'
            '<div style="font-size:.72rem;letter-spacing:.12em;opacity:.62;'
            'font-weight:800;">MIXED QUIZ</div>'
            '<div style="font-size:1.35rem;font-weight:800;margin-top:3px;">'
            "混合组卷小测</div>"
            '<div style="font-size:.84rem;opacity:.74;margin-top:4px;">'
            "判断题 · 选择题 · 找错题 · 填空题｜提交后立即出分、显示对错与解析</div>"
            "</div>"
        )
        st.caption(
            "抽题优先级：到期记录 → 高频错因 → 低掌握度知识点。"
            "题目由系统从已通过 GCC 验证的受控模板自动生成并标明题源；"
            "每题带完整题目情景并通过答案一致性检查；"
            "作答结果会回写关联记录的掌握度与下次复习排期。"
        )

        if not state:
            return

        questions = state.get("questions") or []
        if not questions:
            del st.session_state[state_key]
            st.rerun()
        quiz_id = str(state.get("quiz_id") or "quiz")
        is_submitted = bool(state.get("submitted"))

        progress_col, exit_col = st.columns([4, 1])
        with progress_col:
            if is_submitted:
                st.caption("本轮已完成，下面显示成绩、解析和复习回写结果。")
            else:
                current_position = max(
                    0,
                    min(int(state.get("index") or 0), len(questions) - 1),
                )
                st.caption(
                    f"答题进度：第 {current_position + 1} / {len(questions)} 题"
                )
        with exit_col:
            if st.button(
                "返回错题库" if is_submitted else "退出小测",
                key=f"exit_mixed_quiz_{quiz_id}",
                use_container_width=True,
            ):
                del st.session_state[state_key]
                st.rerun()

        if not is_submitted:
            current_index = max(
                0,
                min(int(state.get("index") or 0), len(questions) - 1),
            )
            question = questions[current_index]
            question_id = str(question.get("id") or current_index)
            saved_answers = dict(state.get("answers") or {})
            st.progress(
                (current_index + 1) / len(questions),
                text=f"第 {current_index + 1} / {len(questions)} 题",
            )
            with st.container(border=True):
                st.markdown(
                    f"### 第 {current_index + 1} 题 · "
                    f"{question.get('type_label', '')}"
                )
                st.caption(
                    "题源："
                    + str(
                        question.get("source_preview")
                        or "受控模板库（GCC 验证）· 系统自动组题"
                    )
                )
                st.write(question.get("prompt", ""))
                if question.get("code"):
                    st.code(str(question["code"]), language="c")
                saved_answer = str(saved_answers.get(question_id) or "")
                if question.get("type") == "fill_blank":
                    current_answer = st.text_input(
                        "填写横线处的 C 代码片段",
                        value=saved_answer,
                        key=f"quiz_blank_{quiz_id}_{current_index}",
                        placeholder="只填写横线对应的片段，例如 ; 或 )",
                    )
                else:
                    options = list(question.get("options") or [])
                    selected_index = (
                        options.index(saved_answer)
                        if saved_answer in options
                        else None
                    )
                    current_answer = st.radio(
                        "请选择一个答案",
                        options,
                        index=selected_index,
                        key=f"quiz_option_{quiz_id}_{current_index}",
                    )
                is_last_question = current_index == len(questions) - 1
                previous_col, next_col = st.columns([1, 2])
                with previous_col:
                    previous_clicked = st.button(
                        "上一题",
                        key=f"quiz_prev_{quiz_id}_{current_index}",
                        disabled=current_index == 0,
                        use_container_width=True,
                    )
                with next_col:
                    next_clicked = st.button(
                        "提交并批改" if is_last_question else "下一题",
                        key=f"quiz_next_{quiz_id}_{current_index}",
                        type="primary",
                        use_container_width=True,
                    )

            if previous_clicked:
                if str(current_answer or "").strip():
                    saved_answers[question_id] = str(current_answer).strip()
                state["answers"] = saved_answers
                state["index"] = max(0, current_index - 1)
                st.session_state[state_key] = state
                st.rerun()

            if next_clicked:
                if not str(current_answer or "").strip():
                    st.error("请先完成当前题，再继续。")
                else:
                    saved_answers[question_id] = str(current_answer).strip()
                    state["answers"] = saved_answers
                    if not is_last_question:
                        state["index"] = current_index + 1
                        st.session_state[state_key] = state
                        st.rerun()
                    results = grade_mixed_quiz(questions, saved_answers)
                    _record_plan_objective_result(
                        state,
                        questions,
                        results,
                    )
                    anchor_summaries = build_quiz_anchor_summaries(
                        questions,
                        results,
                    )
                    write_warnings: list[str] = []
                    for summary in anchor_summaries:
                        try:
                            insert_redo_attempt(
                                record_uuid=summary["anchor_uuid"],
                                owner_code=owner_code,
                                mode="practice",
                                submitted_code=summary["answer_summary"],
                                compiler_status="混合小测",
                                verdict=summary["verdict"],
                                reason=summary["reason"],
                                suggestion=summary["suggestion"],
                            )
                        except SupabaseError as exc:
                            write_warnings.append(
                                f"{summary['anchor_display_id']}：{exc}"
                            )
                    state["submitted"] = True
                    state["results"] = results
                    state["anchor_summaries"] = anchor_summaries
                    state["write_warnings"] = write_warnings
                    state["index"] = len(questions) - 1
                    st.session_state[state_key] = state
                    fetch_redo_attempts.clear()
                    st.rerun()
            return

        results = state.get("results") or []
        result_map = {
            str(result.get("question_id") or ""): result
            for result in results
        }
        total = len(questions)
        correct_count = sum(
            1 for result in results if result.get("correct")
        )
        wrong_count = max(0, total - correct_count)
        percent = round(100 * correct_count / total) if total else 0
        st.success(
            f"本次得分：{correct_count} / {total}（{percent} 分）"
        )
        score_col1, score_col2, score_col3 = st.columns(3)
        score_col1.metric("答对", correct_count)
        score_col2.metric("答错 / 未作答", wrong_count)
        score_col3.metric("正确率", f"{percent}%")

        anchor_summaries = state.get("anchor_summaries") or []
        write_warnings = state.get("write_warnings") or []
        if write_warnings:
            st.warning(
                "评分已完成，但部分结果未能写入 Supabase："
                + "；".join(str(item) for item in write_warnings)
            )
        elif anchor_summaries:
            st.caption(
                "本次结果已写入练习记录，关联记录的掌握度和下次复习已重新计算；"
                "不会改写原题的重做状态。"
            )

        schedule_by_uuid = {
            str(row.get("uuid") or ""): row for row in schedule
        }
        mastery_by_code = {
            str(item.get("code") or ""): item for item in mastery_summary
        }
        st.markdown("**掌握度与下次复习回写**")
        for summary in anchor_summaries:
            anchor_uuid = str(summary.get("anchor_uuid") or "")
            row = schedule_by_uuid.get(anchor_uuid) or {}
            knowledge = str(summary.get("knowledge") or "")
            mastery = mastery_by_code.get(knowledge[:3]) or {}
            parts = [
                f"{summary.get('anchor_display_id', '')}"
                f"（{knowledge}｜{summary.get('knowledge_name', '')}）",
                f"本组 {summary.get('correct', 0)}/{summary.get('total', 0)} 正确",
            ]
            if mastery:
                parts.append(
                    f"当前掌握度 {mastery.get('mastery_score', '-')}"
                    f"（{mastery.get('status', '')}）"
                )
            parts.append(_quiz_next_review_text(row))
            st.write("- " + "；".join(parts))
            if summary.get("selection_reason"):
                st.caption("抽题依据：" + str(summary["selection_reason"]))

        st.markdown("**逐题结果与解析**")
        for index, question in enumerate(questions, start=1):
            result = result_map.get(str(question.get("id") or "")) or {}
            is_correct = bool(result.get("correct"))
            with st.container(border=True):
                verdict_text = "回答正确" if is_correct else "回答错误"
                st.markdown(
                    f"**第 {index} 题 · {question.get('type_label', '')} · "
                    f"{verdict_text}**"
                )
                st.write("题目：" + str(question.get("prompt") or ""))
                with st.expander("查看本题代码", expanded=not is_correct):
                    st.code(str(question.get("code") or ""), language="c")
                user_answer = (
                    str(result.get("user_answer") or "").strip() or "未作答"
                )
                st.write("你的答案：" + user_answer)
                st.write(
                    "正确答案：" + str(question.get("answer_text") or "")
                )
                st.write("解析：" + str(question.get("explanation") or ""))
                st.caption(
                    f"题源：{question.get('source', '')} · "
                    f"关联记录：{question.get('anchor_display_id', '')}"
                    f"（{question.get('knowledge', '')}｜"
                    f"{question.get('knowledge_name', '')}）"
                )

        action1, action2 = st.columns(2)
        if action1.button(
            "再来一套",
            key=f"restart_mixed_quiz_{quiz_id}",
            use_container_width=True,
        ):
            new_questions = build_mixed_quiz(
                schedule,
                mastery_summary,
                size=6,
            )
            if not new_questions:
                st.info("当前没有足够的记录再组一套题。")
            else:
                st.session_state[state_key] = _new_mixed_quiz_state(
                    owner_code,
                    new_questions,
                )
                st.rerun()
        if action2.button(
            "返回错题库",
            key=f"close_mixed_quiz_{quiz_id}",
            use_container_width=True,
        ):
            del st.session_state[state_key]
            st.rerun()


def _start_study_plan_task(
    plan: dict,
    task: dict,
    schedule: list[dict],
    mastery_summary: list[dict],
    owner_code: str,
) -> None:
    plan_state_key = f"study_plan_{owner_code}"
    kind = str(task.get("kind") or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    if kind == "mixed_quiz":
        quiz_size = int(task.get("quiz_size") or 6)
        questions = build_mixed_quiz(
            schedule,
            mastery_summary,
            size=quiz_size,
            allowed_knowledge_codes=set(task.get("knowledge_codes") or []),
        )
        if not questions:
            st.warning(
                "当前目标知识点下没有足够的可组题记录，暂时无法启动这个任务。"
            )
            return
        anchor_uuids: list[str] = []
        anchor_ids: list[str] = []
        for question in questions:
            anchor_uuid = str(question.get("anchor_uuid") or "").strip()
            if anchor_uuid and anchor_uuid not in anchor_uuids:
                anchor_uuids.append(anchor_uuid)
                anchor_ids.append(
                    str(question.get("anchor_display_id") or "").strip()
                )
        if not anchor_uuids:
            st.warning("本次小测没有找到可回写的关联记录，暂时不能启动。")
            return
        task["record_uuids"] = anchor_uuids
        task["record_display_ids"] = anchor_ids
        task["started_at"] = now_iso
        task["completed_record_uuids"] = []
        task["progress"] = ""
        task["status"] = "进行中"
        st.session_state[plan_state_key] = plan
        quiz_state = _new_mixed_quiz_state(
            owner_code,
            questions,
        )
        quiz_state["plan_context"] = {
            "state_key": plan_state_key,
            "task_id": task.get("id", ""),
            "day": task.get("day"),
        }
        st.session_state[f"mixed_quiz_{owner_code}"] = quiz_state
        st.rerun()
        return

    if kind not in {"due_review", "targeted_review"}:
        st.warning("这个任务类型暂时无法启动。")
        return

    schedule_by_uuid = {
        str(row.get("uuid") or "").strip(): row for row in schedule
    }
    completed_uuids = {
        str(item).strip()
        for item in (task.get("completed_record_uuids") or [])
        if str(item).strip()
    }
    remaining_uuids = [
        str(item).strip()
        for item in (task.get("record_uuids") or [])
        if str(item).strip() and str(item).strip() not in completed_uuids
    ]
    rows = [
        schedule_by_uuid[record_uuid]
        for record_uuid in remaining_uuids
        if record_uuid in schedule_by_uuid
    ]
    if not rows:
        st.warning("这个任务剩余记录缺少可练习的数据，无法继续。")
        return
    review_dataframe = schedule_rows_to_review_dataframe(rows)
    queue = build_review_queue(review_dataframe)
    if not queue:
        st.warning("这个任务剩余记录缺少原题或正确代码，无法启动。")
        return

    if not task.get("started_at"):
        task["started_at"] = now_iso
    task["status"] = "进行中"
    st.session_state[plan_state_key] = plan
    state = {
        "queue": queue,
        "index": 0,
        "results": [],
        "attempts": [],
        "current_attempts": 0,
        "last_feedback": None,
        "persistence_warning": "",
        "completed": False,
        "just_passed": "",
        "title": str(task.get("title") or "学习计划任务"),
        "subtitle": "来自目标学习计划｜" + str(plan.get("mode_label") or ""),
        "restart_label": "返回学习计划",
        "theme": "blue" if kind == "due_review" else "amber",
    }
    active_state_key = (
        f"review_challenge_{owner_code}"
        if kind == "due_review"
        else f"targeted_review_{owner_code}"
    )
    st.session_state[active_state_key] = state
    st.rerun()


def render_study_plan_section(
    schedule: list[dict],
    mastery_summary: list[dict],
    redo_attempts: list[dict],
    owner_code: str,
) -> None:
    state_key = f"study_plan_{owner_code}"
    plan = st.session_state.get(state_key)
    if plan and int(plan.get("schema_version") or 0) < SCHEMA_VERSION:
        del st.session_state[state_key]
        st.rerun()
    if plan:
        plan = sync_study_plan(
            plan,
            schedule,
            mastery_summary,
            redo_attempts,
        )
        st.session_state[state_key] = plan

    with st.container(border=True):
        st.html(
            '<div style="border:1px solid rgba(139,92,246,.36);border-radius:18px;'
            "padding:20px 22px;background:linear-gradient(135deg,"
            "rgba(139,92,246,.16),rgba(59,130,246,.08),rgba(168,85,247,.06));"
            'font-family:system-ui,sans-serif;">'
            '<div style="font-size:.72rem;letter-spacing:.12em;opacity:.62;'
            'font-weight:800;">GOAL-DRIVEN STUDY PLAN</div>'
            '<div style="font-size:1.35rem;font-weight:800;margin-top:3px;">'
            "目标学习计划</div>"
            '<div style="font-size:.84rem;opacity:.74;margin-top:4px;">'
            "输入目标 → 自动排期 → 进入真实复习模块 → 按真实结果动态调整</div>"
            "</div>"
        )

        if not plan:
            st.caption(
                "读取你现在已有的错题、掌握度、到期记录和受控模板库，"
                "生成多天任务。计划保存在当前浏览器会话中，刷新页面会清空；"
                "云端多端同步为后续扩展。学习目标只识别知识点，实际天数以"
                "“计划天数”控件为准。"
            )
            with st.form("study_plan_goal_form"):
                goal_text = st.text_input(
                    "学习目标",
                    placeholder="例如：K12/K13 指针、K11 变量未初始化",
                    key="study_plan_goal_text",
                )
                days_col, select_col = st.columns([1, 2])
                planned_days = days_col.number_input(
                    "计划天数（以此为准）",
                    min_value=1,
                    max_value=7,
                    value=3,
                    step=1,
                    key="study_plan_days",
                )
                knowledge_options = [
                    f"{code}｜{name}"
                    for code, name in KNOWLEDGE_NAMES.items()
                ]
                selected_labels = select_col.multiselect(
                    "目标知识点（可选；不选则从目标文字识别）",
                    options=knowledge_options,
                    key="study_plan_knowledge_select",
                )
                submitted = st.form_submit_button(
                    "生成学习计划",
                    type="primary",
                    use_container_width=True,
                )
            if submitted:
                parsed = parse_learning_goal(goal_text)
                parsed_days = parsed.get("days")
                days = int(planned_days)
                selected_codes = [
                    str(item).strip()[:3] for item in selected_labels
                ]
                target_codes = (
                    selected_codes
                    or list(parsed.get("knowledge_codes") or [])
                )
                if not target_codes:
                    st.error(
                        "没有识别到目标知识点：请写 K01–K15 编号或知识点名称，"
                        "也可以在上方手动选择。"
                    )
                else:
                    plan = build_study_plan(
                        days,
                        target_codes,
                        schedule,
                        mastery_summary,
                        redo_attempts,
                    )
                    plan["day_notice"] = (
                        f"已按计划天数的 {days} 天生成；"
                        f"目标文字里的“{parsed_days} 天”不作为天数。"
                        if parsed_days and int(parsed_days) != days
                        else ""
                    )
                    st.session_state[state_key] = plan
                    st.rerun()
            return

        profile = plan.get("profile") or {}
        days_list = plan.get("days") or []
        all_tasks = [
            task
            for day_obj in days_list
            for task in (day_obj.get("tasks") or [])
        ]
        completed_tasks = sum(
            1 for task in all_tasks if task.get("status") == "已完成"
        )
        summary_col, export_col, reset_col = st.columns([3.4, 1.4, 1])
        with summary_col:
            st.markdown(
                "**目标：** "
                + "、".join(
                    plan.get("target_labels") or plan.get("target_codes") or []
                )
            )
            st.caption(
                f"计划 {plan.get('days_total')} 天　·　"
                f"当前策略：{plan.get('mode_label') or profile.get('label', '')}　·　"
                f"已完成 {completed_tasks}/{len(all_tasks)} 个任务"
            )
        with export_col:
            report_html = build_plan_report(
                plan,
                mastery_summary,
                schedule,
            )
            st.download_button(
                "导出学习报告",
                data=report_html.encode("utf-8"),
                file_name=(
                    f"C语言学习计划报告_"
                    f"{plan.get('plan_id') or 'plan'}.html"
                ),
                mime="text/html",
                key=f"export_study_plan_{plan.get('plan_id')}",
                use_container_width=True,
            )
        with reset_col:
            if st.button(
                "重新制定",
                key=f"reset_study_plan_{plan.get('plan_id')}",
                use_container_width=True,
            ):
                del st.session_state[state_key]
                st.rerun()

        if plan.get("day_notice"):
            st.caption(str(plan["day_notice"]))
        if profile.get("reason"):
            st.caption("策略说明：" + str(profile["reason"]))
        adjustments = plan.get("adjustments") or []
        if adjustments:
            st.caption(
                "最近调整：" + str(adjustments[-1].get("message") or "")
            )
        st.caption(
            "计划保存在当前浏览器会话中，刷新页面会清空；"
            "云端多端同步为后续扩展。"
        )
        st.caption(
            f"过关规则：每日客观题 "
            f"{OBJECTIVE_QUIZ_SIZE} 道，正确率达到 "
            f"{int(OBJECTIVE_PASS_RATIO * 100)}%（即 "
            f"{int(OBJECTIVE_QUIZ_SIZE * OBJECTIVE_PASS_RATIO)}/"
            f"{OBJECTIVE_QUIZ_SIZE}）记为通过；"
            "未通过会在次日安排速查和同类客观题，通过后才加入整码或综合小测。"
        )

        if not days_list:
            st.info("当前计划没有天数。")
            return
        day_by_number = {
            int(day_obj.get("day") or index + 1): day_obj
            for index, day_obj in enumerate(days_list)
        }
        day_numbers = list(day_by_number.keys())

        def day_label(day_number: int) -> str:
            tasks = day_by_number[day_number].get("tasks") or []
            if not tasks:
                return f"Day {day_number} · 无任务"
            done = sum(1 for task in tasks if task.get("status") == "已完成")
            return f"Day {day_number} · {done}/{len(tasks)}"

        default_day = next(
            (
                day_number
                for day_number in day_numbers
                if any(
                    task.get("status") != "已完成"
                    for task in (day_by_number[day_number].get("tasks") or [])
                )
            ),
            day_numbers[-1],
        )
        selected_day = st.segmented_control(
            "选择查看哪一天",
            options=day_numbers,
            selection_mode="single",
            default=default_day,
            format_func=day_label,
            key=f"study_plan_day_{plan.get('plan_id')}",
            label_visibility="collapsed",
            width="stretch",
            wrap=True,
        )
        if selected_day is None:
            selected_day = default_day
        selected_day_obj = day_by_number.get(int(selected_day)) or {}
        tasks = selected_day_obj.get("tasks") or []
        focus_labels = selected_day_obj.get("focus_labels") or []
        day_heading = f"#### Day {selected_day}"
        if focus_labels:
            day_heading += "｜" + "、".join(focus_labels)
        st.markdown(day_heading)
        reinforce_codes = selected_day_obj.get("reinforce_codes") or []
        if reinforce_codes:
            st.caption(
                "次日加固："
                + "、".join(str(code) for code in reinforce_codes)
                + "（上次客观题未通过，今天先速查和同类客观题）"
            )
        for card in selected_day_obj.get("knowledge_cards") or []:
            if not isinstance(card, dict):
                continue
            with st.container(border=True):
                st.markdown(
                    f"**知识点速查｜{card.get('code', '')}｜"
                    f"{card.get('name', '')}**"
                )
                for bullet in card.get("bullets") or []:
                    st.markdown("- " + str(bullet))
        if not tasks:
            st.caption("当前没有可安排的可用任务。")
            return
        for task in tasks:
            status = str(task.get("status") or "待完成")
            status_icon = {
                "已完成": "✅",
                "进行中": "🔄",
                "待完成": "⬜",
            }.get(status, "⬜")
            with st.container(border=True):
                st.markdown(
                    f"{status_icon} **{task.get('title', '')}**　·　{status}"
                )
                if task.get("description"):
                    st.caption(str(task["description"]))
                if task.get("reason"):
                    st.caption("安排原因：" + str(task["reason"]))
                if task.get("progress"):
                    st.caption(str(task["progress"]))
                if task.get("result_summary"):
                    st.caption(str(task["result_summary"]))
                if status != "已完成":
                    button_label = "继续任务" if status == "进行中" else "开始任务"
                    if st.button(
                        button_label,
                        key=(
                            f"study_plan_start_{plan.get('plan_id')}_"
                            f"{task.get('id')}"
                        ),
                        use_container_width=True,
                    ):
                        _start_study_plan_task(
                            plan,
                            task,
                            schedule,
                            mastery_summary,
                            owner_code,
                        )


def render_result(raw_text: str) -> tuple[dict | None, bool, list[str]]:
    if not raw_text.strip():
        return None, False, []
    result = parse_result(raw_text)
    valid, problems = check(raw_text)
    agent_status = st.session_state.get("agent_status")
    if agent_status and not agent_status.get("valid", True):
        valid = False
        for problem in agent_status.get("problems", []):
            if problem not in problems:
                problems.append(problem)

    st.subheader("诊断结果")
    col1, col2, col3 = st.columns(3)

    def summary_card(column, label: str, value: str, emphasized: bool = False) -> None:
        label_text = html.escape(label)
        value_text = html.escape(value or "未识别")
        value_size = "1.02rem" if emphasized else "0.95rem"
        column.markdown(
            f"""
            <div style="
                border: 1px solid rgba(128,128,128,.28);
                border-radius: 10px;
                padding: 12px 14px;
                min-height: 82px;
                background: rgba(128,128,128,.04);
            ">
                <div style="font-size: .78rem; opacity: .72; margin-bottom: 6px;">
                    {label_text}
                </div>
                <div style="
                    font-size: {value_size};
                    line-height: 1.4;
                    font-weight: 600;
                    white-space: normal;
                    overflow-wrap: anywhere;
                ">
                    {value_text}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    raw_category = result["错因类别"].strip()
    display_category = (
        "代码本身未见错误（补充题目后再判断）"
        if raw_category == "需题目"
        else raw_category
    )
    summary_card(col1, "错因类别", display_category, emphasized=True)
    summary_card(col2, "知识点", result["知识点"])
    summary_card(col3, "格式校验", "通过" if valid else "未通过", emphasized=True)

    if raw_category == "需题目":
        st.info(
            "当前代码能够编译，且仅凭代码本身没有发现确定错误。"
            "请把题目要求、样例或预期结果填入上方“题目要求与样例（可留空）”，"
            "然后再次点击“开始诊断”。系统会按题意重新判断，并重新生成正确代码。"
        )

    if valid:
        st.success("11 段格式校验通过。")
    else:
        st.error("这条回答不能入库。")
        for problem in problems:
            st.write("- " + problem)
    st.caption("格式校验通过 ≠ 代码质量通过；保存前还要用 C 编译器验证同类题和正确代码。")

    with st.container(border=True):
        st.markdown("### 判断依据")
        st.write(result["判断依据"])
        st.markdown("### 复习方向")
        st.write(result["复习方向"])

    tabs = st.tabs(["同类题", "正确代码与对照", "逐行说明"])
    with tabs[0]:
        st.markdown("**题目情景**")
        st.write(result["同类题情景"])
        status = st.session_state.get("agent_status") or {}
        if status.get("practice_source") == "template":
            st.success(
                "同类题来源：受控模板库"
                + (f"（{status.get('template_id')}）" if status.get("template_id") else "")
                + "，已通过编译与运行验证。"
            )
        elif status.get("practice_source") == "model":
            st.caption(
                "同类题来源：模型生成，并已通过目标错因核对与代码编译质检。"
            )
        st.markdown("**题目代码**")
        st.code(result["同类题代码"], language="c")
        with st.expander("同类题答案"):
            st.write(result["同类题答案"])
        with st.expander("同类题正确代码"):
            st.code(result["同类题正确代码"], language="c")
        if st.session_state.get("practice_notice"):
            st.info(st.session_state["practice_notice"])
        category = normalize_category(result.get("错因类别", ""))
        if st.button(
            "换一道同类题",
            key="regenerate_practice_button",
            disabled=category not in CATS,
        ):
            status = st.session_state.get("agent_status") or {}
            template_history = list(status.get("template_history") or [])
            if not template_history and status.get("template_id"):
                template_history.append(status["template_id"])
            category_templates = templates_for_category(category)
            available_templates = [
                template
                for template in category_templates
                if template.id not in set(template_history)
            ]
            allow_template = bool(available_templates)
            needs_api = not allow_template
            if (
                needs_api
                and max_calls > 0
                and st.session_state["api_call_count"] >= max_calls
            ):
                st.error("本次会话的诊断次数已经用完。")
            else:
                api_counted = False
                if needs_api:
                    st.session_state["api_call_count"] += 1
                    api_counted = True
                try:
                    with st.spinner("正在更换同类题并检查代码……"):
                        try:
                            regenerated = regenerate_practice_sections(
                                raw_text,
                                st.session_state.get("code_input", ""),
                                st.session_state.get("diagnosis_error", ""),
                                st.session_state.get("problem_input", ""),
                                max_attempts=3,
                                allow_template=allow_template,
                                excluded_template_ids=set(template_history),
                            )
                        except TypeError as exc:
                            if "unexpected keyword argument" not in str(exc):
                                raise
                            regenerated = regenerate_practice_sections(
                                raw_text,
                                st.session_state.get("code_input", ""),
                                st.session_state.get("diagnosis_error", ""),
                                st.session_state.get("problem_input", ""),
                                max_attempts=3,
                            )
                    if regenerated["valid"]:
                        if (
                            regenerated.get("practice_source") == "model"
                            and not api_counted
                        ):
                            st.session_state["api_call_count"] += 1
                        st.session_state["raw_text"] = regenerated["raw_text"]
                        st.session_state["practice_notice"] = (
                            "已更换同类题，并通过格式与代码编译质检。"
                        )
                        status["code_quality_ok"] = bool(
                            regenerated["code_quality"].get("ok")
                        )
                        status["code_quality_issues"] = regenerated[
                            "code_quality"
                        ].get("issues") or []
                        status["practice_source"] = regenerated.get(
                            "practice_source", "model"
                        )
                        status["template_id"] = regenerated.get("template_id", "")
                        if (
                            regenerated.get("practice_source") == "template"
                            and regenerated.get("template_id")
                        ):
                            template_history.append(regenerated["template_id"])
                        status["template_history"] = template_history
                        st.session_state["agent_status"] = status
                        st.rerun()
                    else:
                        st.session_state["practice_notice"] = ""
                        st.warning("本次没有生成出可用的新同类题，已保留原来的题目。")
                except DiagnosisError as exc:
                    st.error(str(exc))
    with tabs[1]:
        render_code_comparison(
            st.session_state.get("code_input", ""),
            result["正确代码"],
        )
        st.markdown("**完整正确代码**")
        st.code(result["正确代码"], language="c")
    with tabs[2]:
        st.write(result["逐行说明"])

    with st.expander("查看原始 11 段回答"):
        st.text_area("原始回答", value=raw_text, height=300, disabled=True)

    return result, valid, problems


def _compiler_error_brief(error_line: object) -> str:
    text = re.sub(r"\s+", " ", str(error_line or "")).strip()
    if not text:
        return ""
    match = re.search(
        r"student_code\.c:(\d+):(?:(\d+):)?\s*(?:fatal\s+)?error:\s*(.+)",
        text,
        re.IGNORECASE,
    )
    if match:
        line_no, column, message = match.groups()
        location = f"第 {line_no} 行"
        if column:
            location += f"第 {column} 列"
        return f"{location}：{message.strip()}"
    return text[:180] + ("…" if len(text) > 180 else "")


def _attempt_entry_summary(entry: dict) -> str:
    problems = [
        str(problem).strip()
        for problem in (entry.get("problems") or [])
        if str(problem).strip()
    ]
    code_issues = [
        str(issue).strip()
        for issue in (entry.get("code_quality_issues") or [])
        if str(issue).strip()
    ]
    messages = list(dict.fromkeys(problems + code_issues))
    if entry.get("format_valid") and entry.get("code_quality_ok"):
        return "格式、类别与生成代码质检全部通过"
    if messages:
        suffix = " 等" if len(messages) > 4 else ""
        return "；".join(messages[:4]) + suffix
    return "未通过，但没有返回具体原因"


def render_agent_status() -> None:
    status = st.session_state.get("agent_status")
    if not status:
        return
    st.caption(
        "智能体执行链路：编译器预检 → 规则初判 → 完整诊断 → "
        "校验与修复 → 生成代码复检 → 受控运行验证 → 保存与复习调度"
    )
    compiler_label = {
        "失败": "发现编译错误",
        "通过": "通过",
        "编译器不可用": "不可用",
        "没有代码": "没有代码",
        "检查超时": "检查超时",
    }.get(status.get("compiler_status"), status.get("compiler_status") or "不可用")
    memory_label = status.get("memory_status") or "未读取"
    if memory_label.startswith("已读取"):
        memory_label = memory_label.replace("已读取", "").strip() + "（只读）"
    cards = st.columns(4)
    card_values = [
        ("编译器预检", compiler_label),
        ("历史复习", memory_label),
        ("模型诊断", status.get("model_status") or "未执行"),
        ("完整校验", "通过" if status.get("valid") else "未通过"),
    ]
    for column, (label, value) in zip(cards, card_values):
        column.markdown(
            f"""
            <div style="
                border: 1px solid rgba(128,128,128,.28);
                border-radius: 10px;
                padding: 10px 12px;
                min-height: 76px;
                background: rgba(128,128,128,.04);
            ">
                <div style="font-size: .78rem; opacity: .72; margin-bottom: 5px;">
                    {html.escape(label)}
                </div>
                <div style="
                    font-size: .9rem;
                    line-height: 1.35;
                    font-weight: 600;
                    white-space: normal;
                    overflow-wrap: anywhere;
                ">
                    {html.escape(str(value))}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.caption(
        "历史摘要在诊断完成后读取，只用于安排复习，不参与本次错因判断；"
        "也不会保存当前代码。"
    )
    if status.get("category_agreement") is False:
        st.warning("编译器初判与模型类别不一致，这条结果需要复核，不能直接保存。")

    line_count = int(status.get("code_lines") or 0)
    problem_lines = int(status.get("problem_lines") or 0)
    error_provided = bool(status.get("error_provided"))
    compiler_errors = status.get("compiler_error_lines") or []
    compiler_warnings = status.get("compiler_warnings") or []
    compiler_category = status.get("compiler_category")
    agreement = status.get("category_agreement")
    rule_matches = status.get("compiler_rule_matches") or []
    model_category = str(status.get("model_category") or "").strip()
    knowledge = str(status.get("knowledge") or "").strip()
    base_model_category = normalize_category(model_category) if model_category else ""
    attempts = int(status.get("attempts") or 1)
    attempt_log = status.get("attempt_log") or []
    code_checks = status.get("code_quality_checks") or {}
    practice_source = status.get("practice_source") or "model"
    template_id = str(status.get("template_id") or "").strip()
    saved_id = str(st.session_state.get("save_notice") or "").strip()

    with st.expander("查看本次智能体执行轨迹（真实步骤）", expanded=True):
        st.markdown("**1｜感知输入**")
        input_parts = [f"收到 C 代码 {line_count} 行" if line_count else "收到 C 代码"]
        input_parts.append(
            "附有编译器报错/运行现象" if error_provided else "未填写编译器报错/运行现象"
        )
        input_parts.append(
            f"附有题目要求 {problem_lines} 行" if problem_lines else "未填写题目要求"
        )
        st.write("；".join(input_parts) + "。")

        st.markdown("**2｜GCC 编译器预检（不调用大模型）**")
        compiler_summary = compiler_label
        if status.get("compiler_status") == "通过":
            compiler_summary += (
                f"（错误 0 条，警告 "
                f"{int(status.get('compiler_warning_count', len(compiler_warnings)) or 0)} 条）"
            )
        elif status.get("compiler_status") == "失败":
            error_count = int(
                status.get("compiler_error_count", len(compiler_errors)) or 0
            )
            warning_count = int(
                status.get("compiler_warning_count", len(compiler_warnings)) or 0
            )
            compiler_summary += (
                f"（错误 {error_count} 条，警告 {warning_count} 条）"
            )
        st.write(f"编译结果：{compiler_summary}。")
        if compiler_errors:
            for error_line in compiler_errors[:3]:
                brief = _compiler_error_brief(error_line)
                if brief:
                    st.caption("GCC：" + brief)
        elif status.get("compiler_error"):
            st.caption("编译器信息：" + str(status["compiler_error"])[:300])

        st.markdown("**3｜规则初判（本地规则，不调用大模型）**")
        if compiler_category:
            patterns = []
            for match in rule_matches:
                for pattern in match.get("patterns") or []:
                    pattern_text = str(pattern).strip()
                    if pattern_text and pattern_text not in patterns:
                        patterns.append(pattern_text)
            rule_line = f"候选类别：{compiler_category}"
            if patterns:
                rule_line += "；编译器命中依据：" + "、".join(patterns[:3])
            st.write(rule_line + "。")
        else:
            st.write(
                "编译器未命中明确规则；本次需要由模型结合代码判断，并接受后续校验。"
            )

        st.markdown("**4｜历史复习提示（只读，不参与本次判因）**")
        st.write(memory_label)
        if status.get("memory_review_hint"):
            st.caption(str(status["memory_review_hint"]))

        st.markdown("**5｜DeepSeek 诊断**")
        st.write(
            f"已生成完整 11 段：错因类别={model_category or '未记录'}；"
            f"知识点={knowledge or '未记录'}。"
        )

        st.markdown("**6｜格式、类别与一致性校验**")
        if status.get("valid"):
            if base_model_category in SPECIAL_CATS:
                st.write(
                    f"格式与类别校验：通过（11 段齐全；特殊状态：{model_category}）。"
                )
            else:
                st.write(
                    "格式与类别校验：通过"
                    "（11 段齐全、错因在 15 类内、知识点在 K01–K15 内）。"
                )
        else:
            st.write("格式与类别校验：未通过。")
            for problem in status.get("problems") or []:
                st.write("- " + str(problem))
        if agreement is True:
            st.write(f"编译器初判与模型类别：一致（{compiler_category}）。")
        elif agreement is False:
            st.write("编译器初判与模型类别：不一致，已阻止直接保存。")
        else:
            st.write("编译器初判与模型类别：编译器没有给出候选类别，未做一致性比对。")

        st.markdown("**7｜生成代码复检与自动修复**")
        st.caption(
            "未通过时会把失败原因和对应修正约束回灌给模型，重新生成后再次复核；"
            "首次诊断规则和校验标准保持不变。"
        )
        if attempt_log:
            for entry in attempt_log[:5]:
                attempt_no = entry.get("attempt") or 1
                passed = bool(entry.get("format_valid")) and bool(
                    entry.get("code_quality_ok")
                )
                detail = _attempt_entry_summary(entry)
                if passed:
                    st.write(f"第 {attempt_no} 次生成：通过（{detail}）。")
                else:
                    st.write(f"第 {attempt_no} 次生成：未通过（{detail}）。")
                    failure_types = [
                        str(item).strip()
                        for item in (entry.get("failure_types") or [])
                        if str(item).strip()
                    ]
                    repair_strategy = [
                        str(item).strip()
                        for item in (entry.get("repair_strategy") or [])
                        if str(item).strip()
                    ]
                    if failure_types:
                        st.caption("失败分类：" + "、".join(failure_types))
                    if repair_strategy:
                        st.caption("本轮修正约束：" + "；".join(repair_strategy))
                changes_from_previous = [
                    str(item).strip()
                    for item in (entry.get("changes_from_previous") or [])
                    if str(item).strip()
                ]
                if changes_from_previous:
                    st.caption(
                        "相对上一轮修复差异：" + "；".join(changes_from_previous)
                    )
        elif attempts > 1:
            st.write(f"模型共生成 {attempts} 次；本次记录没有逐次明细。")
        else:
            passed = bool(status.get("valid")) and bool(status.get("code_quality_ok"))
            st.write(f"第 1 次生成：{'通过' if passed else '未完成全部校验'}。")
        st.write(f"生成代码质检：{'通过' if status.get('code_quality_ok') else '未通过'}。")
        for issue in status.get("code_quality_issues") or []:
            st.write("- " + str(issue))
        if code_checks:
            check_labels = (
                ("正确代码", "原题正确代码编译"),
                ("同类题正确代码", "同类题正确代码编译"),
                ("同类题代码", "同类题代码编译"),
            )
            for field, label in check_labels:
                info = code_checks.get(field) or {}
                if not info:
                    continue
                if info.get("available") is False:
                    field_status = "编译器不可用"
                else:
                    field_status = str(info.get("status") or "未知")
                note = ""
                if (
                    field == "同类题代码"
                    and field_status == "失败"
                    and status.get("code_quality_ok")
                ):
                    note = "（含目标错误的示例代码）"
                warning_count = len(info.get("warnings") or [])
                warning_note = f"，警告 {warning_count} 条" if warning_count else ""
                st.write(f"- {label}：{field_status}{note}{warning_note}")
        elif base_model_category in SPECIAL_CATS:
            st.write("该结果不要求生成正确代码/同类题，未执行生成代码复检。")
        if base_model_category not in SPECIAL_CATS:
            if practice_source == "template":
                source_label = (
                    f"受控模板库（{template_id}）" if template_id else "受控模板库"
                )
                st.write(f"- 同类题来源：{source_label}；模板已通过 GCC 验证。")
            else:
                st.write("- 同类题来源：模型生成；已通过本次代码编译质检。")

        runtime_verification = status.get("runtime_verification") or {}
        st.markdown("**8｜受控运行验证**")
        if runtime_verification.get("applicable"):
            if runtime_verification.get("reason"):
                st.caption(str(runtime_verification["reason"]))
            for item in runtime_verification.get("items") or []:
                runtime_result = item.get("result") or {}
                summary = "；".join(runtime_summary_lines(runtime_result))
                if summary:
                    st.write(f"- {item.get('label', '')}：{summary}")
                expected_output = item.get("expected_output")
                if expected_output is not None:
                    st.caption("预期输出：")
                    st.code(str(expected_output)[:200], language="text")
                stdout = str(
                    (runtime_result.get("run") or {}).get("stdout") or ""
                )
                if stdout:
                    st.caption("实际输出（最多显示前 300 字符）：")
                    st.code(stdout[:300], language="text")
                compile_errors = (
                    (runtime_result.get("compile") or {}).get("errors") or []
                )
                if compile_errors:
                    st.caption(
                        "编译信息：" + " | ".join(
                            str(error) for error in compile_errors[:2]
                        )[:300]
                    )
        else:
            st.write(
                str(
                    runtime_verification.get("reason")
                    or "本次未执行运行级验证。"
                )
            )

        st.markdown("**9｜保存与复习调度**")
        if saved_id:
            st.write(f"保存：已写入 Supabase（记录编号 {saved_id}）。")
            st.write(
                "复习调度：已进入错题库；到期题会按 1 / 3 / 7 / 14 / 30 天的间隔规则"
                "进入今日复习与薄弱知识点专项。"
            )
        else:
            st.write(
                "保存：尚未保存。当前结果只存在于本次会话，未写入错题库，"
                "也没有进入复习调度。"
            )
            st.caption("在下方“保存错题”中确认并保存后，这里会同步显示真实保存状态。")


def render_save_form(result: dict, valid: bool) -> None:
    category = result.get("错因类别", "")
    if not valid or normalize_category(category) not in CATS:
        st.info("只有普通错误且 11 段校验通过后才能保存。")
        return

    st.subheader("保存错题")
    st.caption(
        "页面已自动完成格式校验、类别校验和生成代码编译质检；"
        "使用者无需手工检查。"
    )
    knowledge = result.get("知识点", "")
    automatic_chapter = CHAPTER.get(knowledge[:3], "第3章")
    with st.form("save_diagnosis_record"):
        col1, col2, col3 = st.columns(3)
        code_id = col1.text_input("编号", placeholder="例如 R004")
        source = col2.selectbox(
            "来源",
            ["真实作业", "构造测试", "挑战测试"],
            index=1,
        )
        chapter = col3.text_input("章节", automatic_chapter)
        col4, col5 = st.columns(2)
        my_category = col4.text_input("我判的类别", "没判出")
        redo = col5.text_input("重做结果", "未重做")
        code = st.text_area("原始代码", key="code_input", height=220)
        problem = st.text_area(
            "题目要求与样例",
            key="problem_input",
            height=130,
            placeholder="可选；会与代码、诊断结果一起保存到 Supabase。",
        )
        confirmed = st.checkbox("确认保存这一条")
        submitted = st.form_submit_button("保存记录")

    if submitted:
        st.session_state["save_notice"] = ""
        if not confirmed:
            st.error("请先勾选“确认保存这一条”。")
        elif not code_id.strip():
            st.error("请填写记录编号。")
        else:
            try:
                if find_record(code_id.strip(), owner_code=learner_code):
                    st.error("这个编号已经存在，请换一个编号。")
                else:
                    save_record(
                        code_id=code_id.strip(),
                        source=source,
                        chapter=chapter,
                        my_category=my_category,
                        redo=redo,
                        code=code,
                        compiler_error=st.session_state.get("diagnosis_error", ""),
                        problem=problem,
                        result=result,
                        raw_response=st.session_state.get("raw_text", ""),
                        owner_code=learner_code,
                    )
                    st.session_state["save_notice"] = code_id.strip()
                    fetch_records.clear()
                    st.rerun()
            except SupabaseError as exc:
                st.error(str(exc))

    if st.session_state.get("save_notice"):
        saved_id = st.session_state["save_notice"]
        st.success(
            f"保存成功：{saved_id} 已写入 Supabase。"
            "关闭电脑或重启网页后，仍可在“错题库与复习”中查看这条记录。"
        )


st.set_page_config(layout="wide", page_title="C 语言错因诊断助手", page_icon="🩺")

st.title("🩺 C 语言错因诊断助手")
st.caption("把 AI 回答转换为经过格式校验、可存档、可复习的错题数据。")

st.session_state.setdefault("raw_text", "")
st.session_state.setdefault("api_call_count", 0)
st.session_state.setdefault("code_input", "")
st.session_state.setdefault("problem_input", "")
st.session_state.setdefault("save_notice", "")
st.session_state.setdefault("generation_notice", "")
st.session_state.setdefault("practice_notice", "")
try:
    max_calls = max(0, int(st.secrets.get("MAX_API_CALLS_PER_SESSION", 100)))
except (TypeError, ValueError):
    max_calls = 100

with st.sidebar:
    st.subheader("运行状态")
    learner_code = st.text_input(
        "学习者代号",
        value="owner",
        key="learner_code",
        help="用于区分不同学习者的数据，不是登录密码。现有记录使用 owner。",
    ).strip() or "owner"
    st.caption(f"当前学习者：{learner_code}（数据分组，不是密码）")
    if api_key_configured():
        st.success("DeepSeek API 已连接")
    else:
        st.error("DeepSeek API 未配置")
    st.caption("诊断规则：v6 / 11 段 / 15 类错因 / K01–K15")
    try:
        database_count = len(fetch_records(learner_code))
        st.success(f"Supabase 已连接 · {database_count} 条记录")
    except SupabaseError as exc:
        st.error(f"Supabase 未连接：{exc}")
    if max_calls > 0:
        remaining = max(0, max_calls - st.session_state["api_call_count"])
        st.caption(f"本会话剩余诊断次数：{remaining}")

tab_diagnose, tab_records, tab_templates, tab_quality = st.tabs(
    ["一键诊断", "错题库与复习", "同类题模板库", "项目质量"]
)

with tab_diagnose:
    if st.session_state.get("generation_notice"):
        st.warning(st.session_state["generation_notice"])
    with st.form("diagnosis_form"):
        left, right = st.columns(2)
        code_input = left.text_area(
            "出错的 C 代码",
            key="api_code",
            height=300,
            placeholder="#include <stdio.h>\n\nint main(void) {\n    ...\n}",
        )
        error_input = right.text_area(
            "编译器报错或运行现象",
            key="api_error",
            height=130,
            placeholder="例如：expected ';' before 'return'",
        )
        problem_input = right.text_area(
            "题目要求与样例（可留空）",
            key="api_problem",
            height=130,
            placeholder="代码能编译但结果取决于题意时填写；构造测试通常可以留空。",
        )
        use_memory = right.checkbox(
            "自动生成历史复习提示",
            value=True,
            help=(
                "自动读取当前学习者最近的错题和重做结果，用于诊断后的复习提示；"
                "不会参与本次错因判断，也不需要手工粘贴。"
            ),
        )
        submitted = st.form_submit_button("开始诊断", type="primary")

    if submitted:
        st.session_state["save_notice"] = ""
        st.session_state["generation_notice"] = ""
        st.session_state["practice_notice"] = ""
        if not code_input.strip():
            st.error("请先输入出错的 C 代码。")
        elif max_calls > 0 and st.session_state["api_call_count"] >= max_calls:
            st.error("本次会话的诊断次数已经用完。")
        else:
            try:
                st.session_state["api_call_count"] += 1
                st.session_state["raw_text"] = ""
                st.session_state["agent_status"] = None
                with st.spinner(
                    "正在生成完整诊断并检查生成代码，请稍候……"
                ):
                    history_records = []
                    redo_attempts = []
                    if use_memory:
                        try:
                            history_records = fetch_records(learner_code)
                        except SupabaseError:
                            history_records = []
                        try:
                            redo_attempts = list_recent_redo_attempts(
                                learner_code, limit=5
                            )
                        except SupabaseError:
                            redo_attempts = []
                    agent_result = diagnose_with_agent(
                        code_input,
                        error_input,
                        problem_input,
                        owner_code=learner_code,
                        history_records=history_records,
                        redo_attempts=redo_attempts,
                        use_memory=use_memory,
                        max_attempts=3,
                    )
                st.session_state["code_input"] = code_input
                st.session_state["diagnosis_error"] = error_input
                st.session_state["problem_input"] = problem_input
                if agent_result["valid"]:
                    st.session_state["raw_text"] = agent_result["raw_text"]
                    code_quality = agent_result.get("code_quality") or {}
                    parsed_diag = agent_result.get("parsed") or {}
                    compiler_info = agent_result["compiler"]
                    compiler_suggestion = compiler_info.get("suggestion") or {}
                    attempts_used = int(agent_result.get("attempts", 1) or 1)
                    st.session_state["agent_status"] = {
                        "code_lines": len(code_input.splitlines()),
                        "problem_lines": len(problem_input.splitlines())
                        if problem_input.strip()
                        else 0,
                        "error_provided": bool(error_input.strip()),
                        "compiler_status": compiler_info.get("status"),
                        "compiler_error": " | ".join(
                            compiler_info.get("errors") or []
                        )[:500],
                        "compiler_error_count": len(
                            compiler_info.get("errors") or []
                        ),
                        "compiler_error_lines": list(
                            compiler_info.get("errors") or []
                        )[:5],
                        "compiler_warning_count": len(
                            compiler_info.get("warnings") or []
                        ),
                        "compiler_warnings": list(
                            compiler_info.get("warnings") or []
                        )[:10],
                        "compiler_category": agent_result.get("compiler_category"),
                        "compiler_rule_matches": compiler_suggestion.get("matched")
                        or [],
                        "category_agreement": agent_result.get(
                            "category_agreement"
                        ),
                        "memory_status": agent_result["memory_status"],
                        "memory_review_hint": agent_result.get(
                            "memory_review_hint", ""
                        ),
                        "runtime_verification": agent_result.get(
                            "runtime_verification"
                        )
                        or {},
                        "model_status": (
                            f"已完成（第 {attempts_used} 次通过）"
                            if attempts_used > 1
                            else "已完成"
                        ),
                        "model_category": str(
                            parsed_diag.get("错因类别") or ""
                        ).strip(),
                        "knowledge": str(
                            parsed_diag.get("知识点") or ""
                        ).strip(),
                        "attempts": attempts_used,
                        "attempt_log": list(agent_result.get("attempt_log") or []),
                        "valid": True,
                        "problems": [],
                        "code_quality_ok": bool(code_quality.get("ok")),
                        "code_quality_issues": code_quality.get("issues") or [],
                        "code_quality_checks": code_quality.get("checks") or {},
                        "practice_source": agent_result.get(
                            "practice_source", "model"
                        ),
                        "template_id": agent_result.get("template_id", ""),
                        "template_history": (
                            [agent_result.get("template_id")]
                            if agent_result.get("practice_source") == "template"
                            and agent_result.get("template_id")
                            else []
                        ),
                    }
                else:
                    st.session_state["generation_notice"] = (
                        "本次没有生成出可用的完整诊断。系统已自动尝试修复，"
                        "但没有展示半成品；你的原始代码仍然保留，请稍后重新诊断。"
                    )
                st.rerun()
            except DiagnosisError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"诊断过程出现意外错误：{exc}")

    raw_text = st.session_state["raw_text"]
    render_agent_status()
    parsed_result, is_valid, _ = render_result(raw_text)
    if parsed_result is not None:
        render_save_form(parsed_result, is_valid)

with tab_records:
    dataframe = normalize_dataframe(load_rows(learner_code))
    if st.session_state.get("supabase_error"):
        st.error(st.session_state["supabase_error"])
    st.subheader("当前档案")
    metric1, metric2, metric3, metric4 = st.columns(4)
    metric1.metric("记录总数", len(dataframe))
    metric2.metric("真实作业", int((dataframe["来源"] == "真实作业").sum()))
    metric3.metric("待原题重做", int((dataframe["重做结果"] == "未重做").sum()))
    metric4.metric(
        "覆盖错因",
        dataframe.loc[dataframe["它判的类别"].isin(CATS), "它判的类别"].nunique(),
    )

    try:
        redo_attempts = fetch_redo_attempts(learner_code)
    except SupabaseError:
        redo_attempts = []
    schedule_records = [
        {
            "uuid": str(row.get("数据库ID") or "").strip(),
            "display_id": str(row.get("显示编号") or "").strip(),
            "category": str(row.get("它判的类别") or "").strip(),
            "knowledge": str(row.get("知识点") or "").strip(),
            "redo_status": str(row.get("重做结果") or "").strip(),
            "date_label": str(row.get("日期") or "").strip(),
            "problem_text": str(row.get("problem_text") or "").strip(),
            "student_code": str(row.get("student_code") or "").strip(),
            "correct_code": str(row.get("correct_code") or "").strip(),
        }
        for _, row in dataframe.iterrows()
    ]
    schedule = build_review_schedule(
        schedule_records,
        redo_attempts,
        now=datetime.now(timezone.utc),
    )
    daily_review_rows, backlog_count = compatible_select_daily_review(
        schedule,
        limit=3,
    )
    category_frequencies: dict[str, int] = {}
    for row in schedule:
        category_name = str(row.get("category") or "").strip()
        if category_name:
            category_frequencies[category_name] = (
                category_frequencies.get(category_name, 0) + 1
            )
    mastery_summary = build_mastery_summary(schedule)
    mastery_scores = {
        str(item.get("code") or ""): item.get("mastery_score")
        for item in mastery_summary
    }
    for row in daily_review_rows:
        base_reason = str(row.get("review_reason") or "今日到期").strip()
        reason_parts = [base_reason]
        category_name = str(row.get("category") or "").strip()
        frequency = category_frequencies.get(category_name, 0)
        if frequency:
            reason_parts.append(f"该错因历史 {frequency} 条")
        knowledge_code = str(row.get("knowledge") or "").strip()[:3]
        if knowledge_code in mastery_scores:
            reason_parts.append(
                f"{knowledge_code} 掌握度 {mastery_scores[knowledge_code]}"
            )
        row["review_reason"] = " · ".join(reason_parts)
    review = schedule_rows_to_review_dataframe(daily_review_rows)
    challenge_state_key = f"review_challenge_{learner_code}"
    targeted_state_key = f"targeted_review_{learner_code}"
    quiz_state_key = f"mixed_quiz_{learner_code}"
    if challenge_state_key in st.session_state:
        render_review_challenge(review, learner_code)
    elif targeted_state_key in st.session_state:
        render_review_challenge(
            review,
            learner_code,
            state_key_name=targeted_state_key,
        )
    elif quiz_state_key in st.session_state:
        render_mixed_quiz_page(schedule, mastery_summary, learner_code)
    else:
        daily_card, targeted_card, quiz_card = st.columns(3)
        with daily_card:
            render_review_challenge(review, learner_code)
        with targeted_card:
            render_targeted_review_section(schedule, learner_code)
        with quiz_card:
            render_mixed_quiz_cover(schedule, mastery_summary, learner_code)
        render_study_plan_section(
            schedule,
            mastery_summary,
            redo_attempts,
            learner_code,
        )
        missing_code_rows = [
            row
            for row in schedule
            if row.get("due_now")
            and row.get("category")
            and not (
                str(row.get("student_code") or "").strip()
                and str(row.get("correct_code") or "").strip()
            )
        ]
        total_backlog = backlog_count + len(missing_code_rows)
        if total_backlog > 0:
            st.caption(
                f"待复习池共 {total_backlog} 道到期题："
                f"可练习 {backlog_count} 道，"
                f"缺代码 {len(missing_code_rows)} 道。"
                "今日只优先完成上面的重点题，不会一次性全部堆出来。"
            )
            if missing_code_rows:
                missing_display_rows = []
                for row in missing_code_rows:
                    missing_parts = []
                    if not str(row.get("student_code") or "").strip():
                        missing_parts.append("原题代码")
                    if not str(row.get("correct_code") or "").strip():
                        missing_parts.append("正确代码")
                    missing_display_rows.append(
                        {
                            "显示编号": row.get("display_id", ""),
                            "它判的类别": row.get("category", ""),
                            "知识点": row.get("knowledge", ""),
                            "缺少内容": "、".join(missing_parts),
                        }
                    )
                with st.expander(
                    f"查看缺代码的到期记录（{len(missing_display_rows)} 条）"
                ):
                    st.caption("这些记录仍保留在错题库中，修复代码后可自动进入复习调度。")
                    st.dataframe(
                        pd.DataFrame(missing_display_rows),
                        width="stretch",
                        hide_index=True,
                    )
        render_mastery_details_expander(schedule)

        search_query = st.text_input(
            "搜索错题",
            placeholder="输入编号、代码、报错、类别或知识点",
        )
        category = st.selectbox(
            "按类别筛选",
            ["全部"] + sorted(dataframe.loc[dataframe["它判的类别"].isin(CATS), "它判的类别"].unique()),
        )
        filtered = dataframe if category == "全部" else dataframe[dataframe["它判的类别"] == category]
        only_pending = st.checkbox("只看原题未重做")
        if only_pending:
            filtered = filtered[filtered["重做结果"] == "未重做"]
        filtered = filter_records_by_query(filtered, search_query)

        st.dataframe(
            filtered[["显示编号", "日期", "它判的类别", "知识点", "重做结果", "来源"]],
            width="stretch",
            hide_index=True,
        )

        if filtered.empty:
            st.info("当前筛选条件下没有记录。")
        else:
            def record_label(index: int) -> str:
                row = filtered.loc[index]
                return f"{row.get('显示编号', '无编号')}｜{row.get('它判的类别', '')}"

            selected_index = st.selectbox("查看一条记录", filtered.index, format_func=record_label)
            record = filtered.loc[selected_index]
            display_id = str(record.get("显示编号", "")).strip()
            record_uuid = str(record.get("数据库ID", "")).strip()
            student_code = str(record.get("student_code", "")).strip()
            problem_text = str(record.get("problem_text", "")).strip()
            practice_code = str(record.get("practice_code", "")).strip()
            practice_answer = str(record.get("practice_answer", "")).strip()
            practice_correct_code = str(record.get("practice_correct_code", "")).strip()
            practice_scenario = str(record.get("practice_scenario", "")).strip()
            correct_code = str(record.get("correct_code", "")).strip()
            explanation = str(record.get("explanation", "")).strip()

            with st.container(border=True):
                st.subheader(record_label(selected_index))
                st.caption(f"记录编号：{display_id}")
                safe_file_id = re.sub(
                    r"[^\w\u4e00-\u9fff-]+", "_", display_id
                ).strip("_") or "record"
                st.download_button(
                    "导出学习单（HTML）",
                    data=build_learning_sheet(record),
                    file_name=f"C语言错题学习单_{safe_file_id}.html",
                    mime="text/html",
                    key=f"download_learning_sheet_{record_uuid or selected_index}",
                )
                qa = quality_status(display_id)
                if qa:
                    if qa["status"].startswith("通过"):
                        st.success(f"质量审查：{qa['status']}")
                    else:
                        st.warning(f"质量审查：{qa['status']}")
                    with st.expander("查看质量审查详情"):
                        st.write(f"同类题编译：{qa['compile'] or '未审计'}")
                        st.write(f"同类题错误复现：{qa['reproduced'] or '未验证'}")
                        if qa["problems"]:
                            st.write("问题：" + qa["problems"])
                detail_tab, original_tab, practice_tab = st.tabs(
                    ["记录内容", "原题重做", "同类题练习"]
                )
                with detail_tab:
                    if student_code:
                        st.markdown("**原始代码**")
                        st.code(student_code, language="c")
                    else:
                        st.info("这条历史记录没有保存原始代码文本。")
                    if problem_text:
                        with st.expander("题目要求与样例"):
                            st.write(problem_text)
                    if correct_code:
                        with st.expander("正确代码"):
                            st.code(correct_code, language="c")
                    if explanation:
                        with st.expander("逐行说明"):
                            st.write(explanation)

                with original_tab:
                    st.caption("重做你原来错的题。只有原题重做通过，才更新原题重做状态。")
                    if student_code:
                        st.markdown("**原题代码**")
                        st.code(student_code, language="c")
                    if problem_text:
                        st.markdown("**题目要求**")
                        st.write(problem_text)
                    if student_code and correct_code:
                        render_original_redo(record, record_uuid, learner_code)
                    elif not (student_code and correct_code):
                        st.info("这条历史记录缺少原题代码或正确代码，不能自动验证原题重做。")
                        if st.button("手动标记为已重做"):
                            try:
                                changed = mark_done(record_uuid, owner_code=learner_code)
                                if changed:
                                    st.success("已在 Supabase 中标记为已重做。")
                                    fetch_records.clear()
                                    st.rerun()
                                else:
                                    st.warning("没有找到可更新的记录。")
                            except SupabaseError as exc:
                                st.error(str(exc))

                with practice_tab:
                    if not practice_code:
                        st.info("这条记录没有同类题练习。")
                    else:
                        if practice_scenario:
                            st.markdown("**题目情景**")
                            st.write(practice_scenario)
                        st.markdown("**同类题代码**")
                        st.code(practice_code, language="c")
                        render_redo_verifier(record, record_uuid, learner_code)
                render_redo_history(record_uuid, learner_code, record)

with tab_templates:
    st.subheader("受控同类题模板库")
    st.caption(
        "模板题由固定程序、固定错误注入和已知答案组成；错误复现与正确代码"
        "都由 C 编译器实际验证，不依赖模型自由编写。"
    )
    template_categories = sorted({template.category for template in TEMPLATES})
    template_metric1, template_metric2, template_metric3 = st.columns(3)
    template_metric1.metric("覆盖错因", f"{len(template_categories)} / 15")
    template_metric2.metric("已验证模板", len(TEMPLATES))
    template_metric3.metric("每类模板", "2")

    selected_template_category = st.selectbox(
        "选择错因类别",
        template_categories,
        key="template_category",
    )
    category_templates = templates_for_category(selected_template_category)
    selected_template_id = st.selectbox(
        "选择同类题模板",
        [template.id for template in category_templates],
        format_func=lambda template_id: (
            f"{template_id}｜{template_by_id(template_id).scenario}"
        ),
        key=f"template_select_{selected_template_category}",
    )
    selected_template = template_by_id(selected_template_id)
    if selected_template is not None:
        st.markdown("**题目情景**")
        st.write(selected_template.scenario)
        wrong_column, correct_column = st.columns(2)
        with wrong_column:
            st.markdown("**错误代码**")
            st.code(selected_template.wrong_code, language="c")
        with correct_column:
            st.markdown("**正确代码**")
            st.code(selected_template.correct_code, language="c")
        with st.expander("查看同类题答案"):
            st.write(selected_template.answer)

        if st.button("运行验证此模板", key="validate_template_button"):
            validation = cached_template_validation(selected_template.id)
            if validation["ok"]:
                st.success("模板验证通过：错误可复现，正确代码运行结果符合预期。")
            else:
                st.error("模板验证失败：" + "；".join(validation["issues"]))
            verify_left, verify_right, verify_third = st.columns(3)
            verify_left.metric("错误代码编译", validation.get("wrong_compile") or "未运行")
            verify_right.metric(
                "正确代码编译", validation.get("correct_compile") or "未运行"
            )
            if selected_template.validation_mode == "compile_error":
                verify_third.metric("预期编译错误", selected_template.expected_error)
                st.caption("该模板验证错误代码能稳定产生目标编译错误。")
            else:
                verify_third.metric(
                    "正确代码输出", validation.get("correct_output") or "无"
                )
                st.write(f"错误代码运行：{validation.get('wrong_run') or '未运行'}")
                st.write(f"错误代码输出：{validation.get('wrong_output') or '无'}")
                st.write(f"正确代码输出：{validation.get('correct_output') or '无'}")
                if validation.get("runtime_correct"):
                    st.caption(
                        "正确代码运行级验证："
                        + "；".join(
                            runtime_summary_lines(validation["runtime_correct"])
                        )
                    )
                if validation.get("runtime_wrong"):
                    st.caption(
                        "错误代码运行级验证："
                        + "；".join(
                            runtime_summary_lines(validation["runtime_wrong"])
                        )
                    )

    with st.expander("运行级验证演示样本（输出比对）"):
        output_templates = [
            template
            for template in TEMPLATES
            if template.expected_correct_output
            and template.validation_mode in {"runtime_wrong", "runtime_error"}
        ]
        input_templates = [
            template
            for template in output_templates
            if str(template.input_text or "").strip()
        ]
        st.caption(
            f"模板库有 {len(output_templates)} 个带预期输出的运行类模板，"
            f"其中非空 input_text 的模板有 {len(input_templates)} 个。"
            "LOGIC01 没有 stdin 输入（input_text 为空），但带预期输出 "
            "3，可以验证输出比对；另附一条独立样本验证真实 input_text。"
            "没有预期输出的模板仍只做稳定性检查。"
        )
        if st.button("运行输出比对演示", key="run_runtime_demo_sample_button"):
            logic_validation = cached_template_validation("LOGIC01")
            logic_correct = logic_validation.get("runtime_correct") or {}
            logic_wrong = logic_validation.get("runtime_wrong") or {}
            st.markdown("**样本 1：模板库 LOGIC01（无 stdin 输入，预期输出 3）**")
            if logic_correct:
                st.write(
                    "正确代码："
                    + "；".join(runtime_summary_lines(logic_correct))
                )
                st.caption("正确代码实际输出：")
                st.code(
                    str((logic_correct.get("run") or {}).get("stdout") or ""),
                    language="text",
                )
            if logic_wrong:
                st.write(
                    "错误代码："
                    + "；".join(runtime_summary_lines(logic_wrong))
                )
                st.caption("错误代码实际输出：")
                st.code(
                    str((logic_wrong.get("run") or {}).get("stdout") or ""),
                    language="text",
                )

            demo = cached_runtime_demo_sample()
            sample = demo.get("sample") or {}
            demo_correct = demo.get("correct") or {}
            demo_wrong = demo.get("wrong") or {}
            st.markdown("**样本 2：独立输入输出样本（真实 input_text）**")
            st.write(
                "输入：`"
                + str(sample.get("input_text") or "").strip()
                + "`　预期输出：`"
                + str(sample.get("expected_output") or "")
                + "`"
            )
            if demo_correct:
                st.write(
                    "正确代码："
                    + "；".join(runtime_summary_lines(demo_correct))
                )
                st.caption("正确代码实际输出：")
                st.code(
                    str((demo_correct.get("run") or {}).get("stdout") or ""),
                    language="text",
                )
            if demo_wrong:
                st.write(
                    "错误代码："
                    + "；".join(runtime_summary_lines(demo_wrong))
                )
                st.caption("错误代码实际输出：")
                st.code(
                    str((demo_wrong.get("run") or {}).get("stdout") or ""),
                    language="text",
                )

with tab_quality:
    quality_data = normalize_dataframe(load_rows(learner_code))
    runtime_audit_path = HERE / "runtime_audit.csv"
    if learner_code == "owner" and runtime_audit_path.exists():
        st.subheader("R004–R010 运行质量审查")
        runtime_audit = pd.read_csv(runtime_audit_path, encoding="utf-8-sig")
        issue_count = (
            runtime_audit["问题"]
            .fillna("")
            .astype(str)
            .str.strip()
            .ne("")
            .sum()
        )
        a1, a2, a3 = st.columns(3)
        a1.metric("已审计记录", len(runtime_audit))
        a2.metric("存在质量问题", int(issue_count))
        a3.metric(
            "同类题错误复现",
            int((runtime_audit.get("同类题错误复现") == "是").sum()),
        )
        audit_columns = [
            "记录",
            "原题正确代码运行",
            "同类题编译",
            "同类题错误复现",
            "问题",
        ]
        st.dataframe(
            runtime_audit[
                [column for column in audit_columns if column in runtime_audit.columns]
            ],
            width="stretch",
            hide_index=True,
        )
        report_path = HERE / "reports" / "R004-R010_quality_review.md"
        if report_path.exists():
            st.download_button(
                "下载质量审查报告",
                report_path.read_text(encoding="utf-8"),
                file_name="R004-R010_quality_review.md",
            )
        st.caption("这是 R004–R010 的开发期审计结果，不代表最终产品准确率。")

    benchmark_path = HERE / "agent_benchmark.csv"
    if learner_code == "owner" and benchmark_path.exists():
        st.subheader("智能体固定样本评测")
        benchmark = pd.read_csv(benchmark_path, encoding="utf-8-sig")
        completed = benchmark[benchmark["状态"] == "完成"].copy()
        category_correct = int(
            (completed["模型类别"] == completed["期望类别"]).sum()
        )
        knowledge_correct = int(
            (completed["模型知识点"] == completed["期望知识点"]).sum()
        )
        format_valid = int((completed["格式有效"] == "是").sum())
        b1, b2, b3 = st.columns(3)
        b1.metric(
            "主类正确",
            f"{category_correct}/{len(completed)}",
        )
        b2.metric(
            "知识点正确",
            f"{knowledge_correct}/{len(completed)}",
        )
        b3.metric(
            "格式通过",
            f"{format_valid}/{len(completed)}",
        )
        st.dataframe(
            benchmark[
                [
                    "记录",
                    "期望类别",
                    "编译器初判",
                    "模型类别",
                    "模型知识点",
                    "格式有效",
                    "类别一致",
                    "耗时秒",
                ]
            ],
            width="stretch",
            hide_index=True,
        )
        benchmark_report = HERE / "reports" / "agent_benchmark.md"
        if benchmark_report.exists():
            st.download_button(
                "下载智能体评测报告",
                benchmark_report.read_text(encoding="utf-8"),
                file_name="agent_benchmark.md",
            )
        st.caption("这是 R004–R009 的开发期小样本，不代表最终产品准确率。")

    holdout_path = HERE / "holdout_results.csv"
    if learner_code == "owner" and holdout_path.exists():
        st.subheader("智能体留出测试")
        holdout = pd.read_csv(holdout_path, encoding="utf-8-sig")
        h1, h2, h3 = st.columns(3)
        h1.metric(
            "留出案例主类",
            f"{int((holdout['模型类别'] == holdout['期望类别']).sum())}/{len(holdout)}",
        )
        h2.metric(
            "留出案例知识点",
            f"{int((holdout['模型知识点'] == holdout['期望知识点']).sum())}/{len(holdout)}",
        )
        h3.metric(
            "格式通过",
            f"{int((holdout['格式有效'] == '是').sum())}/{len(holdout)}",
        )
        st.dataframe(
            holdout[
                [
                    "案例",
                    "名称",
                    "期望类别",
                    "编译器初判",
                    "模型类别",
                    "模型知识点",
                    "格式有效",
                    "耗时秒",
                ]
            ],
            width="stretch",
            hide_index=True,
        )
        holdout_report = HERE / "reports" / "holdout_evaluation.md"
        if holdout_report.exists():
            st.download_button(
                "下载留出测试报告",
                holdout_report.read_text(encoding="utf-8"),
                file_name="holdout_evaluation.md",
            )
        st.caption("这是独立构造的小样本，不代表开放环境中的真实准确率。")

    st.subheader("错因分布")
    left_chart, right_chart = st.columns(2)
    with left_chart:
        st.markdown("**全部记录**")
        counts = quality_data["它判的类别"].value_counts().reindex(sorted(CATS), fill_value=0)
        st.bar_chart(counts)
    with right_chart:
        st.markdown("**真实作业**")
        real_counts = (
            quality_data[quality_data["来源"] == "真实作业"]["它判的类别"]
            .value_counts()
            .reindex(sorted(CATS), fill_value=0)
        )
        st.bar_chart(real_counts)

    if learner_code == "owner":
        st.subheader("历史批量质检（旧版快照）")
        st.caption(
            "这里的 32 是早期 codes/ 目录中的 32 个 .c 文件，"
            "不是当前 Supabase 记录数，也不是 R004–R010 的审计数量。"
        )
        quality_left, quality_right = st.columns(2)
        compile_path = HERE / "compile_check.csv"
        runtime_path = HERE / "runtime_check.csv"
        with quality_left:
            if compile_path.exists():
                compile_data = pd.read_csv(compile_path, encoding="utf-8-sig")
                st.metric("历史编译文件", len(compile_data))
                st.metric("历史编译失败", int((compile_data["结果"] == "失败").sum()))
        with quality_right:
            if runtime_path.exists():
                runtime_data = pd.read_csv(runtime_path, encoding="utf-8-sig")
                st.metric("历史运行文件", len(runtime_data))
                st.metric(
                    "运行崩溃/超时",
                    int(runtime_data["运行"].astype(str).str.contains("崩溃|超时").sum()),
                )
        st.caption("抽检 8 条，合格 6 条（75%）；变式 5 道，4 道达到三级以上（80%）。")

    st.subheader("回答校验器")
    validation_text = st.text_area("粘贴一条完整回答", height=220)
    if st.button("单独校验"):
        validation_ok, validation_problems = check(validation_text)
        if validation_ok:
            st.success("校验通过。")
        else:
            st.error("校验未通过。")
            for problem in validation_problems:
                st.write("- " + problem)

    st.subheader("项目报告")
    report_lines = [
        "# C 语言错因诊断助手项目报告",
        "",
        f"- 记录总数：{len(quality_data)}",
        f"- 真实作业：{int((quality_data['来源'] == '真实作业').sum())}",
        f"- 待重做：{int((quality_data['重做结果'] == '未重做').sum())}",
        "- 固定输出：11 段结构化诊断",
        "- 规则：15 类错因与 K01–K15 知识点",
        "- 质控：格式校验、编译检查、运行检查",
    ]
    report_text = "\n".join(report_lines)
    st.download_button("下载 report.md", report_text, file_name="report.md")

    with st.expander("历史摘要（用于后续记忆实验）"):
        st.code(history_summary(quality_data), language="text")
