from __future__ import annotations

import difflib
import html

import streamlit as st


def build_diff_rows(original: str, corrected: str) -> list[dict]:
    """Return aligned old/new lines with change markers for display."""
    old_lines = original.splitlines()
    new_lines = corrected.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    rows: list[dict] = []
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        old_block = old_lines[old_start:old_end]
        new_block = new_lines[new_start:new_end]
        if tag == "equal":
            for offset, line in enumerate(old_block):
                rows.append(
                    {
                        "kind": "same",
                        "old_line": old_start + offset + 1,
                        "old_text": line,
                        "new_line": new_start + offset + 1,
                        "new_text": new_lines[new_start + offset],
                    }
                )
            continue

        old_kind = "deleted" if tag == "delete" else "changed"
        new_kind = "added" if tag == "insert" else "changed"
        height = max(len(old_block), len(new_block))
        for offset in range(height):
            rows.append(
                {
                    "kind": tag,
                    "old_line": old_start + offset + 1
                    if offset < len(old_block)
                    else None,
                    "old_text": old_block[offset]
                    if offset < len(old_block)
                    else "",
                    "old_kind": old_kind if offset < len(old_block) else "empty",
                    "new_line": new_start + offset + 1
                    if offset < len(new_block)
                    else None,
                    "new_text": new_block[offset]
                    if offset < len(new_block)
                    else "",
                    "new_kind": new_kind if offset < len(new_block) else "empty",
                }
            )
    return rows


def diff_counts(rows: list[dict]) -> dict[str, int]:
    return {
        "changed": sum(row["kind"] != "same" for row in rows),
        "old": sum(
            row.get("old_kind") in {"changed", "deleted"} for row in rows
        ),
        "new": sum(
            row.get("new_kind") in {"changed", "added"} for row in rows
        ),
    }


def _line_cell(row: dict, side: str) -> str:
    number_key = f"{side}_line"
    text_key = f"{side}_text"
    kind_key = f"{side}_kind"
    kind = row.get(kind_key) or row.get("kind", "same")

    if kind == "empty":
        background = "rgba(128,128,128,.045)"
        border = "transparent"
        marker = " "
        number = ""
        text = ""
    else:
        number = html.escape(str(row.get(number_key) or ""))
        text = html.escape(str(row.get(text_key) or ""))
        if side == "old" and kind in {"deleted", "changed"}:
            background = "rgba(239,68,68,.11)"
            border = "#ef4444"
            marker = "−"
        elif side == "new" and kind in {"added", "changed"}:
            background = "rgba(34,197,94,.11)"
            border = "#22c55e"
            marker = "+"
        else:
            background = "transparent"
            border = "transparent"
            marker = " "

    return (
        '<div style="'
        "display:grid;"
        "grid-template-columns:3.1rem 1.35rem minmax(0,1fr);"
        "align-items:start;"
        "min-width:0;"
        "min-height:1.72rem;"
        "padding:2px 10px 2px 6px;"
        "box-sizing:border-box;"
        f"background:{background};"
        f"border-left:3px solid {border};"
        '">'
        '<span style="'
        "opacity:.48;text-align:right;padding-right:8px;"
        "font-variant-numeric:tabular-nums;user-select:none;"
        '">'
        f"{number}"
        "</span>"
        '<span style="'
        "opacity:.72;font-weight:700;user-select:none;"
        '">'
        f"{marker}"
        "</span>"
        '<span style="'
        "min-width:0;overflow-x:auto;white-space:pre;"
        "scrollbar-width:thin;"
        '">'
        f"{text}"
        "</span>"
        "</div>"
    )


def _badge(text: str, *, background: str, color: str) -> str:
    return (
        '<span style="'
        "display:inline-flex;align-items:center;"
        "padding:4px 9px;border-radius:999px;"
        "font-size:.76rem;font-weight:650;line-height:1.2;"
        "white-space:nowrap;"
        f"background:{background};color:{color};"
        '">'
        f"{html.escape(text)}"
        "</span>"
    )


def build_comparison_html(
    rows: list[dict],
    counts: dict[str, int],
    *,
    scrollable: bool = True,
    left_label: str = "原代码",
    right_label: str = "正确代码",
    title: str = "代码修改对照",
    subtitle: str = "左侧是被修改的原代码，右侧是修复后的正确代码",
) -> str:
    """Build one compact HTML card with aligned original/corrected columns."""
    body_style = (
        "max-height:360px;"
        "overflow-y:auto;"
        "overflow-x:hidden;"
        "scrollbar-width:thin;"
        if scrollable
        else "overflow:visible;"
    )
    header_badges = "".join(
        [
            _badge(
                f"{left_label} -{counts['old']} 行",
                background="rgba(239,68,68,.13)",
                color="#ef4444",
            ),
            _badge(
                f"{right_label} +{counts['new']} 行",
                background="rgba(34,197,94,.14)",
                color="#22c55e",
            ),
            _badge(
                f"{counts['changed']} 处差异",
                background="rgba(128,128,128,.10)",
                color="inherit",
            ),
        ]
    )
    body_rows = []
    for row in rows:
        body_rows.append(
            '<div style="'
            "display:grid;"
            "grid-template-columns:minmax(0,1fr) minmax(0,1fr);"
            "border-top:1px solid rgba(128,128,128,.11);"
            '">'
            + _line_cell(row, "old")
            + '<div style="'
            "min-width:0;border-left:1px solid rgba(128,128,128,.22);"
            '">'
            + _line_cell(row, "new")
            + "</div>"
            + "</div>"
        )

    return (
        '<div style="'
        "border:1px solid rgba(128,128,128,.25);"
        "border-radius:14px;"
        "overflow:hidden;"
        "background:rgba(128,128,128,.018);"
        "box-shadow:0 8px 24px rgba(15,23,42,.06);"
        "font-family:ui-monospace,SFMono-Regular,Consolas,monospace;"
        "font-size:.86rem;"
        "line-height:1.58;"
        '">'
        '<div style="'
        "display:flex;align-items:center;justify-content:space-between;"
        "gap:12px;flex-wrap:wrap;padding:13px 16px;"
        "background:linear-gradient(135deg,"
        "rgba(59,130,246,.10),rgba(16,185,129,.07));"
        "border-bottom:1px solid rgba(128,128,128,.20);"
        "font-family:inherit;"
        '">'
        '<div style="display:flex;flex-direction:column;gap:2px;">'
        f'<span style="font-family:system-ui,sans-serif;font-size:.96rem;'
        f'font-weight:700;">{html.escape(title)}</span>'
        '<span style="font-family:system-ui,sans-serif;font-size:.76rem;'
        f'opacity:.65;">{html.escape(subtitle)}</span>'
        "</div>"
        '<div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;'
        'font-family:system-ui,sans-serif;">'
        f"{header_badges}"
        "</div>"
        "</div>"
        '<div style="'
        "display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);"
        "background:rgba(128,128,128,.045);"
        "border-bottom:1px solid rgba(128,128,128,.18);"
        "font-family:system-ui,sans-serif;font-size:.78rem;font-weight:700;"
        '">'
        f'<div style="padding:8px 14px;">{html.escape(left_label)}</div>'
        '<div style="padding:8px 14px;'
        'border-left:1px solid rgba(128,128,128,.22);">'
        f"{html.escape(right_label)}</div>"
        "</div>"
        f'<div style="{body_style}">'
        + "".join(body_rows)
        + "</div>"
        "</div>"
    )


def render_code_comparison(
    original: str,
    corrected: str,
    *,
    left_label: str = "原代码",
    right_label: str = "正确代码",
    title: str = "代码修改对照",
    subtitle: str = "左侧是被修改的原代码，右侧是修复后的正确代码",
    identical_message: str = "",
) -> None:
    rows = build_diff_rows(original or "", corrected or "")
    counts = diff_counts(rows)
    if not original.strip():
        st.info("缺少完整原代码，暂时无法生成代码对照。")
        return
    if counts["changed"] == 0:
        if identical_message:
            st.success(identical_message)
        else:
            st.info("原代码与正确代码一致，没有检测到代码行变化。")
        return

    st.html(
        build_comparison_html(
            rows,
            counts,
            left_label=left_label,
            right_label=right_label,
            title=title,
            subtitle=subtitle,
        )
    )
