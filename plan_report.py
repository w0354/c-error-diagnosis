from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any

from study_planner import OBJECTIVE_PASS_RATIO, OBJECTIVE_QUIZ_SIZE


def _e(value: Any) -> str:
    return html.escape(str(value or ""))


def _code_text(value: Any) -> str:
    escaped = _e(value)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)


def _status_badge(status: str) -> str:
    status = str(status or "待完成")
    class_name = {
        "已完成": "done",
        "进行中": "progress",
        "待完成": "pending",
    }.get(status, "pending")
    icon = {
        "已完成": "✅",
        "进行中": "🔄",
        "待完成": "⬜",
    }.get(status, "⬜")
    return (
        f'<span class="status {class_name}">'
        f"{icon} {_e(status)}</span>"
    )


def _task_html(task: dict[str, Any]) -> str:
    status = str(task.get("status") or "待完成")
    class_name = {
        "已完成": "done",
        "进行中": "progress",
        "待完成": "pending",
    }.get(status, "pending")
    parts = [
        f'<article class="task {class_name}">',
        '<div class="task-head">',
        f'<div><strong>{_e(task.get("title"))}</strong>'
        f'<span class="kind">{_e(task.get("kind_label"))}</span></div>',
        _status_badge(status),
        "</div>",
    ]
    if task.get("description"):
        parts.append(f'<p>{_e(task.get("description"))}</p>')
    if task.get("reason"):
        parts.append(
            f'<p class="muted">安排原因：{_e(task.get("reason"))}</p>'
        )
    labels = task.get("knowledge_labels") or []
    if labels:
        parts.append(
            '<p class="muted">知识点：'
            + "、".join(_e(label) for label in labels)
            + "</p>"
        )
    display_ids = task.get("record_display_ids") or []
    if display_ids:
        parts.append(
            '<p class="muted">关联记录：'
            + "、".join(_e(item) for item in display_ids)
            + "</p>"
        )
    if task.get("progress"):
        parts.append(f'<p class="muted">{_e(task.get("progress"))}</p>')
    if task.get("result_summary"):
        parts.append(
            f'<p class="result">{_e(task.get("result_summary"))}</p>'
        )
    objective_results = task.get("objective_results") or {}
    if isinstance(objective_results, dict) and objective_results:
        rows = []
        for code, stat in objective_results.items():
            if not isinstance(stat, dict):
                continue
            accuracy = float(stat.get("accuracy") or 0)
            rows.append(
                "<tr>"
                f"<td>{_e(code)}</td>"
                f"<td>{_e(stat.get('correct', 0))}/"
                f"{_e(stat.get('total', 0))}</td>"
                f"<td>{round(accuracy * 100)}%</td>"
                f"<td>{'通过' if stat.get('passed') else '未通过'}</td>"
                "</tr>"
            )
        if rows:
            parts.append(
                '<table class="mini"><thead><tr>'
                "<th>知识点</th><th>正确数</th><th>正确率</th><th>结果</th>"
                "</tr></thead><tbody>"
                + "".join(rows)
                + "</tbody></table>"
            )
    parts.append("</article>")
    return "".join(parts)


def build_plan_report(
    plan: dict[str, Any] | None,
    mastery_summary: list[dict[str, Any]] | None = None,
    schedule: list[dict[str, Any]] | None = None,
) -> str:
    plan = plan or {}
    mastery_summary = mastery_summary or []
    schedule = schedule or []
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    target_labels = plan.get("target_labels") or plan.get("target_codes") or []
    profile = plan.get("profile") or {}
    days = plan.get("days") or []
    all_tasks = [
        task for day in days for task in (day.get("tasks") or [])
    ]
    completed_tasks = sum(
        1 for task in all_tasks if task.get("status") == "已完成"
    )
    required_correct = int(
        OBJECTIVE_QUIZ_SIZE * OBJECTIVE_PASS_RATIO
    )
    mastery_by_code = {
        str(item.get("code") or "").strip(): item
        for item in mastery_summary
    }

    mastery_rows = []
    for code in plan.get("target_codes") or []:
        item = mastery_by_code.get(code) or {}
        code_rows = [
            row
            for row in schedule
            if str(row.get("knowledge") or "").strip()[:3] == code
        ]
        due_count = sum(1 for row in code_rows if row.get("due_now"))
        eligible_count = sum(
            1
            for row in code_rows
            if str(row.get("student_code") or "").strip()
            and str(row.get("correct_code") or "").strip()
        )
        future_dates = sorted(
            str(row.get("due_at") or "")[:10]
            for row in code_rows
            if not row.get("due_now")
            and str(row.get("due_at") or "").strip()
        )
        next_review = (
            future_dates[0]
            if future_dates
            else ("有到期记录" if due_count else "-")
        )
        mastery_rows.append(
            "<tr>"
            f"<td>{_e(code)}｜{_e(item.get('name', ''))}</td>"
            f"<td>{_e(item.get('mastery_score', '-'))}</td>"
            f"<td>{_e(item.get('status', '未练习'))}</td>"
            f"<td>{_e(item.get('record_count', len(code_rows)))}</td>"
            f"<td>{due_count}</td>"
            f"<td>{eligible_count}</td>"
            f"<td>{_e(next_review)}</td>"
            "</tr>"
        )

    adjustment_items = []
    for adjustment in plan.get("adjustments") or []:
        if not isinstance(adjustment, dict):
            continue
        adjustment_items.append(
            "<li>"
            f"<span class=\"muted\">{_e(adjustment.get('at', ''))}</span> "
            f"{_e(adjustment.get('message', ''))}"
            "</li>"
        )

    day_parts = []
    for day_obj in days:
        day_number = day_obj.get("day")
        focus_labels = day_obj.get("focus_labels") or []
        reinforce_codes = day_obj.get("reinforce_codes") or []
        cards = day_obj.get("knowledge_cards") or []
        tasks = day_obj.get("tasks") or []
        day_parts.append('<section class="day">')
        heading = f"Day {_e(day_number)}"
        if focus_labels:
            heading += "｜" + "、".join(_e(item) for item in focus_labels)
        day_parts.append(f"<h2>{heading}</h2>")
        if reinforce_codes:
            day_parts.append(
                '<p class="reinforce">次日加固：'
                + "、".join(_e(code) for code in reinforce_codes)
                + "（上次客观题未通过，先速查和同类客观题）</p>"
            )
        for card in cards:
            if not isinstance(card, dict):
                continue
            bullets = "".join(
                f"<li>{_code_text(bullet)}</li>"
                for bullet in (card.get("bullets") or [])
            )
            day_parts.append(
                '<div class="knowledge-card">'
                f"<h3>知识点速查｜{_e(card.get('code', ''))}｜"
                f"{_e(card.get('name', ''))}</h3>"
                f"<ul>{bullets}</ul>"
                "</div>"
            )
        if tasks:
            day_parts.extend(_task_html(task) for task in tasks)
        else:
            day_parts.append(
                '<p class="muted">当前没有可安排的可用任务。</p>'
            )
        day_parts.append("</section>")

    adjustments_html = (
        '<ul class="adjustments">'
        + "".join(adjustment_items)
        + "</ul>"
        if adjustment_items
        else '<p class="muted">暂无动态调整记录。</p>'
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>目标学习计划报告</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: #f5f3ff; color: #1e1b4b;
    font-family: system-ui, "Microsoft YaHei", sans-serif;
    line-height: 1.65;
  }}
  main {{ max-width: 980px; margin: 28px auto; padding: 0 18px 48px; }}
  header {{
    padding: 26px 28px; border-radius: 18px; color: white;
    background: linear-gradient(135deg, #6d28d9, #2563eb);
    box-shadow: 0 12px 30px rgba(76, 29, 149, .18);
  }}
  header h1 {{ margin: 0 0 6px; font-size: 1.65rem; }}
  header p {{ margin: 3px 0; opacity: .86; }}
  .card {{
    background: white; border: 1px solid #ddd6fe; border-radius: 16px;
    padding: 18px 22px; margin: 16px 0;
    box-shadow: 0 6px 20px rgba(76, 29, 149, .05);
  }}
  .card h2, .day h2 {{ margin: 0 0 10px; font-size: 1.12rem; }}
  .overview {{
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px; margin: 12px 0;
  }}
  .metric {{
    padding: 10px 12px; border-radius: 10px; background: #f5f3ff;
  }}
  .metric span {{ display: block; color: #6b7280; font-size: .78rem; }}
  .metric strong {{ font-size: 1.03rem; }}
  .muted {{ color: #6b7280; font-size: .9rem; }}
  .day {{
    background: white; border: 1px solid #ddd6fe; border-radius: 16px;
    padding: 18px 22px; margin: 16px 0;
  }}
  .knowledge-card {{
    background: #faf5ff; border: 1px solid #e9d5ff;
    border-radius: 12px; padding: 12px 16px; margin: 10px 0;
  }}
  .knowledge-card h3 {{ margin: 0 0 6px; font-size: 1rem; color: #5b21b6; }}
  .knowledge-card ul {{ margin: 0; padding-left: 20px; }}
  .knowledge-card code {{
    background: #ede9fe; color: #4c1d95; padding: 1px 5px;
    border-radius: 4px; font-family: ui-monospace, Consolas, monospace;
    font-size: .9em;
  }}
  .reinforce {{ color: #92400e; background: #fffbeb; border-radius: 8px; padding: 8px 10px; }}
  .task {{
    border: 1px solid #e2e8f0; border-left: 4px solid #94a3b8;
    border-radius: 12px; padding: 12px 14px; margin: 10px 0;
    background: #fcfcff;
  }}
  .task.done {{ border-left-color: #22c55e; }}
  .task.progress {{ border-left-color: #f59e0b; }}
  .task.pending {{ border-left-color: #8b5cf6; }}
  .task-head {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }}
  .kind {{ margin-left: 8px; color: #6d28d9; font-size: .8rem; }}
  .status {{ font-size: .78rem; font-weight: 700; padding: 3px 8px; border-radius: 999px; white-space: nowrap; }}
  .status.done {{ background: #dcfce7; color: #166534; }}
  .status.progress {{ background: #fef3c7; color: #92400e; }}
  .status.pending {{ background: #ede9fe; color: #5b21b6; }}
  .task p {{ margin: 6px 0; }}
  .result {{ color: #166534; font-weight: 650; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0; font-size: .88rem; }}
  th, td {{ text-align: left; padding: 8px 9px; border-bottom: 1px solid #e5e7eb; vertical-align: top; }}
  th {{ color: #4c1d95; background: #faf5ff; }}
  table.mini {{ width: auto; min-width: 360px; background: #f8fafc; border-radius: 8px; overflow: hidden; }}
  .adjustments {{ margin: 0; padding-left: 20px; }}
  .adjustments li {{ margin: 6px 0; }}
  footer {{ margin-top: 18px; color: #6b7280; font-size: .82rem; }}
  @media (max-width: 640px) {{
    .overview {{ grid-template-columns: 1fr; }}
    header, .card, .day {{ padding: 15px; }}
  }}
  @media print {{
    body {{ background: white; }}
    main {{ margin: 0; max-width: none; padding: 0; }}
    .card, .day {{ break-inside: avoid; box-shadow: none; }}
  }}
</style>
</head>
<body>
<main>
  <header>
    <h1>C 语言错因诊断助手 · 目标学习计划报告</h1>
    <p>导出时间：{_e(generated_at)}　·　计划编号：{_e(plan.get("plan_id", ""))}</p>
    <p>输入目标 → 自动排期 → 进入真实模块 → 按真实结果动态调整</p>
  </header>

  <section class="card">
    <h2>学习目标与当前策略</h2>
    <p><strong>目标知识点：</strong>{_e("、".join(target_labels) or "未指定")}</p>
    <div class="overview">
      <div class="metric"><span>计划天数</span><strong>{_e(plan.get("days_total", "-"))} 天</strong></div>
      <div class="metric"><span>当前策略</span><strong>{_e(plan.get("mode_label") or profile.get("label", "-"))}</strong></div>
      <div class="metric"><span>任务完成</span><strong>{completed_tasks}/{len(all_tasks)}</strong></div>
    </div>
    <p class="muted">策略说明：{_e(profile.get("reason", "暂无"))}</p>
    <p class="muted">客观题规则：每日 {OBJECTIVE_QUIZ_SIZE} 道，正确率达到 {int(OBJECTIVE_PASS_RATIO * 100)}%（{required_correct}/{OBJECTIVE_QUIZ_SIZE}）记为通过；未通过次日安排速查和同类客观题。</p>
    {f'<p class="reinforce">{_e(plan.get("day_notice"))}</p>' if plan.get("day_notice") else ""}
  </section>

  <section class="card">
    <h2>掌握度与复习排期快照</h2>
    <table>
      <thead><tr><th>知识点</th><th>掌握度</th><th>状态</th><th>档案记录</th><th>当前到期</th><th>可练习</th><th>下次复习</th></tr></thead>
      <tbody>{"".join(mastery_rows) or '<tr><td colspan="7" class="muted">暂无目标知识点数据</td></tr>'}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>计划动态调整记录</h2>
    {adjustments_html}
  </section>

  {''.join(day_parts)}

  <footer>
    说明：本报告由当前浏览器会话中的目标学习计划导出；计划状态保存在 session_state，刷新页面会清空。
    客观题结果来自真实答题，整码结果来自真实重做记录；计划不会修改或删除原错题记录。
  </footer>
</main>
</body>
</html>
"""
