from __future__ import annotations

"""Reproduce the pre-isolation memory comparison.

Production uses the default ``memory_mode="review_only"``. The audit passes
``legacy_diagnosis`` only for the historical A/B measurement.
"""

import csv
import json
import time
from pathlib import Path

from agent import diagnose_with_agent
from supabase_store import list_records, list_recent_redo_attempts


HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "benchmark_cases.json"
CSV_PATH = HERE / "memory_ab_results.csv"
REPORT_PATH = HERE / "reports" / "memory_ab_report.md"


def base_category(value: str) -> str:
    return str(value or "").split("（", 1)[0].split("(", 1)[0].strip()


def run_case(record: dict, records: list[dict], redo_attempts: list[dict], use_memory: bool) -> dict:
    started = time.perf_counter()
    result = diagnose_with_agent(
        str(record.get("student_code") or ""),
        str(record.get("compiler_error") or ""),
        str(record.get("problem_text") or ""),
        owner_code="owner",
        history_records=records if use_memory else [],
        redo_attempts=redo_attempts if use_memory else [],
        use_memory=use_memory,
        memory_mode="legacy_diagnosis" if use_memory else "review_only",
    )
    elapsed = round(time.perf_counter() - started, 2)
    parsed = result["parsed"]
    return {
        "category": base_category(parsed.get("错因类别", "")),
        "knowledge": str(parsed.get("知识点") or "")[:3],
        "valid": bool(result.get("valid")),
        "elapsed": elapsed,
        "memory_status": result.get("memory_status"),
        "raw": result.get("raw_text", ""),
    }


def main() -> None:
    expected = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    records = list_records(owner_code="owner", timeout=12)
    record_map = {
        str(row.get("display_id") or ""): row
        for row in records
    }
    redo_attempts = list_recent_redo_attempts("owner", limit=5)

    rows = []
    for record_id, target in expected.items():
        record = record_map.get(record_id)
        if not record:
            rows.append(
                {
                    "记录": record_id,
                    "状态": "记录不存在",
                    "期望类别": target["category"],
                    "无记忆类别": "",
                    "有记忆类别": "",
                    "期望知识点": target["knowledge"],
                    "无记忆知识点": "",
                    "有记忆知识点": "",
                    "无记忆有效": "",
                    "有记忆有效": "",
                    "无记忆耗时": "",
                    "有记忆耗时": "",
                }
            )
            continue

        without_memory = run_case(record, records, redo_attempts, False)
        with_memory = run_case(record, records, redo_attempts, True)
        rows.append(
            {
                "记录": record_id,
                "状态": "完成",
                "期望类别": target["category"],
                "无记忆类别": without_memory["category"],
                "有记忆类别": with_memory["category"],
                "期望知识点": target["knowledge"],
                "无记忆知识点": without_memory["knowledge"],
                "有记忆知识点": with_memory["knowledge"],
                "无记忆有效": "是" if without_memory["valid"] else "否",
                "有记忆有效": "是" if with_memory["valid"] else "否",
                "无记忆耗时": without_memory["elapsed"],
                "有记忆耗时": with_memory["elapsed"],
                "无记忆一致性": without_memory["memory_status"],
                "有记忆一致性": with_memory["memory_status"],
            }
        )

    fields = [
        "记录",
        "状态",
        "期望类别",
        "无记忆类别",
        "有记忆类别",
        "期望知识点",
        "无记忆知识点",
        "有记忆知识点",
        "无记忆有效",
        "有记忆有效",
        "无记忆耗时",
        "有记忆耗时",
        "无记忆一致性",
        "有记忆一致性",
    ]
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    completed = [row for row in rows if row["状态"] == "完成"]
    no_category_ok = sum(row["无记忆类别"] == row["期望类别"] for row in completed)
    memory_category_ok = sum(row["有记忆类别"] == row["期望类别"] for row in completed)
    no_knowledge_ok = sum(row["无记忆知识点"] == row["期望知识点"] for row in completed)
    memory_knowledge_ok = sum(row["有记忆知识点"] == row["期望知识点"] for row in completed)
    no_valid = sum(row["无记忆有效"] == "是" for row in completed)
    memory_valid = sum(row["有记忆有效"] == "是" for row in completed)
    changed_category = sum(
        row["无记忆类别"] != row["有记忆类别"] for row in completed
    )
    no_avg = round(
        sum(float(row["无记忆耗时"]) for row in completed) / len(completed), 2
    ) if completed else 0
    memory_avg = round(
        sum(float(row["有记忆耗时"]) for row in completed) / len(completed), 2
    ) if completed else 0

    report = f"""# 记忆开/关对照实验

日期：2026-12-06

数据范围：R004–R009 六条真实作业开发样本。

## 汇总

| 指标 | 无记忆 | 有记忆 |
|---|---:|---:|
| 主类正确 | {no_category_ok}/{len(completed)} | {memory_category_ok}/{len(completed)} |
| 知识点正确 | {no_knowledge_ok}/{len(completed)} | {memory_knowledge_ok}/{len(completed)} |
| 格式校验通过 | {no_valid}/{len(completed)} | {memory_valid}/{len(completed)} |
| 平均耗时 | {no_avg} 秒 | {memory_avg} 秒 |

有记忆后主类发生变化的记录：{changed_category}/{len(completed)}。

## 明细

| 记录 | 期望类别 | 无记忆类别 | 有记忆类别 | 无记忆知识点 | 有记忆知识点 | 无记忆耗时 | 有记忆耗时 |
|---|---|---|---|---|---|---:|---:|
"""
    for row in rows:
        if row["状态"] != "完成":
            continue
        report += (
            f"| {row['记录']} | {row['期望类别']} | {row['无记忆类别']} | "
            f"{row['有记忆类别']} | {row['无记忆知识点']} | "
            f"{row['有记忆知识点']} | {row['无记忆耗时']} | {row['有记忆耗时']} |\n"
        )
    report += """
## 结论边界

这是 6 条开发样本的小规模对照实验，不能证明真实用户场景下的普遍效果。
样本曾参与过提示词和分类规则调整，因此结果应作为开发期回归证据。
"""
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "records": len(completed),
                "no_category_correct": no_category_ok,
                "memory_category_correct": memory_category_ok,
                "category_changed": changed_category,
                "csv": str(CSV_PATH),
                "report": str(REPORT_PATH),
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
