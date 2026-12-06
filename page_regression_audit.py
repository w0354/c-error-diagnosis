from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

from supabase_store import list_records
from validator import parse


HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "benchmark_cases.json"
CSV_PATH = HERE / "page_regression_results.csv"
REPORT_PATH = HERE / "reports" / "page_regression_audit.md"


def base_category(value: str) -> str:
    return str(value or "").split("（", 1)[0].split("(", 1)[0].strip()


def source_version() -> tuple[str, str]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=HERE,
            capture_output=True,
            check=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    prompt_hash = hashlib.sha256(
        (HERE / "prompt_v6.txt").read_bytes()
    ).hexdigest()[:8]
    return commit, prompt_hash


def page_case(record: dict, expected: dict) -> dict:
    started = time.perf_counter()
    at = AppTest.from_file("app.py", default_timeout=240)
    at.run(timeout=30)
    if at.exception:
        return {
            "记录": record["display_id"],
            "状态": "页面启动失败",
            "期望类别": expected["category"],
            "模型类别": "",
            "期望知识点": expected["knowledge"],
            "模型知识点": "",
            "格式有效": "",
            "编译器初判": "",
            "类别一致": "",
            "历史策略": "",
            "耗时秒": round(time.perf_counter() - started, 2),
            "错误": " | ".join(item.message for item in at.exception),
        }

    at.text_area(key="api_code").input(str(record.get("student_code") or ""))
    at.text_area(key="api_error").input(str(record.get("compiler_error") or ""))
    at.text_area(key="api_problem").input(str(record.get("problem_text") or ""))
    next(button for button in at.button if button.label == "开始诊断").click()
    at.run(timeout=240)

    raw_text = str(at.session_state.get("raw_text") or "")
    parsed = parse(raw_text) if raw_text else {}
    status = at.session_state.get("agent_status") or {}
    return {
        "记录": record["display_id"],
        "状态": "完成" if raw_text and not at.exception else "诊断失败",
        "期望类别": expected["category"],
        "模型类别": base_category(parsed.get("错因类别", "")),
        "期望知识点": expected["knowledge"],
        "模型知识点": str(parsed.get("知识点") or "")[:3],
        "格式有效": "是" if status.get("valid") else "否",
        "编译器初判": status.get("compiler_category") or "无编译器初判",
        "类别一致": (
            "是"
            if status.get("category_agreement") is True
            else "否"
            if status.get("category_agreement") is False
            else "无编译器初判"
        ),
        "历史策略": "已读取，仅用于复习提示"
        if status.get("memory_review_hint")
        else status.get("memory_status") or "未读取",
        "耗时秒": round(time.perf_counter() - started, 2),
        "错误": " | ".join(item.message for item in at.exception),
    }


def main() -> None:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    records = {
        str(row.get("display_id") or ""): row
        for row in list_records(owner_code="owner", timeout=12)
    }
    rows = []
    for record_id, expected in cases.items():
        record = records.get(record_id)
        if record is None:
            rows.append(
                {
                    "记录": record_id,
                    "状态": "记录不存在",
                    "期望类别": expected["category"],
                    "模型类别": "",
                    "期望知识点": expected["knowledge"],
                    "模型知识点": "",
                    "格式有效": "",
                    "编译器初判": "",
                    "类别一致": "",
                    "历史策略": "",
                    "耗时秒": "",
                    "错误": "",
                }
            )
            continue
        rows.append(page_case(record, expected))

    fieldnames = [
        "记录",
        "状态",
        "期望类别",
        "模型类别",
        "期望知识点",
        "模型知识点",
        "格式有效",
        "编译器初判",
        "类别一致",
        "历史策略",
        "耗时秒",
        "错误",
    ]
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    completed = [row for row in rows if row["状态"] == "完成"]
    category_correct = sum(
        row["模型类别"] == row["期望类别"] for row in completed
    )
    knowledge_correct = sum(
        row["模型知识点"] == row["期望知识点"] for row in completed
    )
    format_valid = sum(row["格式有效"] == "是" for row in completed)
    average_time = (
        round(sum(float(row["耗时秒"]) for row in completed) / len(completed), 2)
        if completed
        else 0
    )
    commit, prompt_hash = source_version()
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")

    report = f"""# 当前网页端到端回归记录

- 测试时间：{generated_at}
- 网页代码版本：`{commit}`
- 提示词：`prompt_v6.txt`（SHA-256 前 8 位：`{prompt_hash}`）
- 测试方式：Streamlit `AppTest` 直接运行当前 `app.py`，填写代码、报错和题目后点击“开始诊断”
- 数据保护：未点击“保存记录”，未修改 Supabase

## 汇总

| 指标 | 结果 |
|---|---:|
| 完成记录 | {len(completed)} / {len(rows)} |
| 主类正确 | {category_correct} / {len(completed)} |
| 知识点正确 | {knowledge_correct} / {len(completed)} |
| 格式校验通过 | {format_valid} / {len(completed)} |
| 平均页面诊断耗时 | {average_time} 秒 |

## 明细

| 记录 | 期望类别 | 模型类别 | 期望知识点 | 模型知识点 | 格式有效 | 编译器初判 | 类别一致 | 耗时 |
|---|---|---|---|---|---|---|---:|
"""
    for row in rows:
        report += (
            f"| {row['记录']} | {row['期望类别']} | {row['模型类别']} | "
            f"{row['期望知识点']} | {row['模型知识点']} | {row['格式有效']} | "
            f"{row['编译器初判']} | {row['类别一致']} | {row['耗时秒']} |\n"
        )
    report += """
## 说明

本记录测试的是当前网页的生产流程，包括页面表单、编译器工具、模型诊断、
11 段校验和历史复习提示。它不评价 Supabase 中已有旧记录本身的正确率。

R004–R009 是开发期样本，结果不能等同于大规模真实用户准确率。R010 的
分类口径仍有争议，因此没有放入本轮严格主类统计。
"""
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "records": len(completed),
                "category_correct": category_correct,
                "knowledge_correct": knowledge_correct,
                "format_valid": format_valid,
                "csv": str(CSV_PATH),
                "report": str(REPORT_PATH),
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
