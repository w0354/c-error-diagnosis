from __future__ import annotations

import html

from code_diff import build_comparison_html, build_diff_rows, diff_counts
from validator import parse as parse_sections


def _text(record: object, key: str) -> str:
    try:
        value = record.get(key, "")
    except AttributeError:
        return ""
    return str(value or "").strip()


def _section(record: object, raw_sections: dict, *keys: str) -> str:
    for key in keys:
        value = _text(record, key) or str(raw_sections.get(key) or "").strip()
        if value:
            return value
    return ""


def _code_block(code: str) -> str:
    if not code:
        return '<p class="empty">未提供代码。</p>'
    return f'<pre class="code"><code>{html.escape(code)}</code></pre>'


def _text_block(text: str) -> str:
    if not text:
        return '<p class="empty">未提供。</p>'
    return f'<p class="body-text">{html.escape(text)}</p>'


def build_learning_sheet(record: object) -> str:
    raw_response = _text(record, "raw_response")
    raw_sections = parse_sections(raw_response) if raw_response else {}

    display_id = _text(record, "显示编号") or _text(record, "代码片段") or "未编号"
    category = _text(record, "它判的类别") or str(raw_sections.get("错因类别") or "")
    knowledge = _text(record, "知识点")
    date_label = _text(record, "日期")
    source = _text(record, "来源")
    redo_status = _text(record, "重做结果") or "未重做"
    compiler_error = _text(record, "compiler_error") or _text(record, "报错信息")
    problem_text = _text(record, "problem_text")
    student_code = _text(record, "student_code")
    correct_code = _text(record, "correct_code")
    practice_scenario = _text(record, "practice_scenario")
    practice_code = _text(record, "practice_code")
    practice_answer = _text(record, "practice_answer")
    practice_correct_code = _text(record, "practice_correct_code")
    judgment = _section(record, raw_sections, "判断依据")
    review_direction = _section(record, raw_sections, "复习方向")
    explanation = _section(record, raw_sections, "explanation", "逐行说明")

    if student_code and correct_code:
        diff_rows = build_diff_rows(student_code, correct_code)
        counts = diff_counts(diff_rows)
        try:
            comparison = build_comparison_html(
                diff_rows,
                counts,
                scrollable=False,
            )
        except TypeError:
            # Compatibility with a stale cached code_diff module on hot reload.
            comparison = build_comparison_html(diff_rows, counts)
    else:
        comparison = '<p class="empty">缺少完整原代码或正确代码，无法生成对照。</p>'

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>C 语言错题学习单 - {html.escape(display_id)}</title>
  <style>
    :root {{ color-scheme: light; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 32px; color: #1f2937; background: #f8fafc;
      font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
      line-height: 1.7;
    }}
    main {{ max-width: 1080px; margin: 0 auto; }}
    .sheet {{
      background: #fff; border: 1px solid #e5e7eb; border-radius: 16px;
      padding: 28px; box-shadow: 0 12px 36px rgba(15, 23, 42, .07);
    }}
    h1 {{ margin: 0 0 6px; font-size: 1.75rem; }}
    h2 {{ margin: 30px 0 10px; padding-left: 10px; border-left: 4px solid #3b82f6; font-size: 1.15rem; }}
    .meta {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 8px; }}
    .tag {{ padding: 4px 10px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; font-size: .86rem; }}
    .hint {{ color: #64748b; font-size: .88rem; }}
    .code {{
      margin: 10px 0; padding: 14px 16px; overflow-x: auto; border-radius: 10px;
      background: #0f172a; color: #e2e8f0; white-space: pre;
      font: .88rem/1.6 ui-monospace, SFMono-Regular, Consolas, monospace;
    }}
    .body-text {{ margin: 8px 0; white-space: pre-wrap; }}
    .empty {{ color: #94a3b8; }}
    .notice {{ padding: 10px 14px; border-radius: 10px; background: #f1f5f9; color: #475569; }}
    .comparison [style*="max-height:360px"] {{
      max-height: none !important;
      overflow: visible !important;
    }}
    footer {{ margin-top: 28px; padding-top: 14px; border-top: 1px solid #e5e7eb; color: #64748b; font-size: .82rem; }}
    @media print {{
      body {{ padding: 0; background: #fff; }}
      .sheet {{ border: 0; box-shadow: none; padding: 0; }}
      h2 {{ break-after: avoid; }}
      .code, .comparison {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
<main>
  <article class="sheet">
    <h1>C 语言错题学习单 · {html.escape(display_id)}</h1>
    <div class="meta">
      <span class="tag">错因：{html.escape(category or "未识别")}</span>
      <span class="tag">知识点：{html.escape(knowledge or "未识别")}</span>
      <span class="tag">来源：{html.escape(source or "未标注")}</span>
      <span class="tag">重做：{html.escape(redo_status)}</span>
      <span class="tag">日期：{html.escape(date_label or "未记录")}</span>
    </div>
    <p class="hint">可在浏览器中打印本页，或选择“另存为 PDF”。</p>

    <h2>题目要求与报错</h2>
    {_text_block(problem_text)}
    {_text_block(compiler_error)}

    <h2>原始代码</h2>
    {_code_block(student_code)}

    <h2>错因判断与复习</h2>
    {_text_block(judgment)}
    <p class="notice">复习方向：{html.escape(review_direction or "未提供")}</p>

    <h2>代码修改对照</h2>
    <div class="comparison">{comparison}</div>

    <h2>完整正确代码</h2>
    {_code_block(correct_code)}

    <h2>同类题练习</h2>
    {_text_block(practice_scenario)}
    {_code_block(practice_code)}
    <h3>同类题答案</h3>
    {_text_block(practice_answer)}
    <h3>同类题正确代码</h3>
    {_code_block(practice_correct_code)}

    <h2>原题逐行说明</h2>
    {_text_block(explanation)}

    <footer>由 C 语言错因诊断助手导出。</footer>
  </article>
</main>
</body>
</html>
"""
