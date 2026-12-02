from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from agent import diagnose_with_agent
from supabase_store import list_records


HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "benchmark_cases.json"
CSV_PATH = HERE / "agent_benchmark.csv"
REPORT_PATH = HERE / "reports" / "agent_benchmark.md"


def base_category(value: str) -> str:
    return str(value or "").split("（", 1)[0].split("(", 1)[0].strip()


def main() -> None:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    records = {
        str(row.get("display_id") or ""): row
        for row in list_records(owner_code="owner", timeout=12)
    }
    rows = []
    latencies = []

    for record_id, expected in cases.items():
        record = records.get(record_id)
        if not record:
            rows.append(
                {
                    "记录": record_id,
                    "状态": "记录不存在",
                    "期望类别": expected["category"],
                    "编译器初判": "",
                    "模型类别": "",
                    "期望知识点": expected["knowledge"],
                    "模型知识点": "",
                    "格式有效": "",
                    "类别一致": "",
                    "耗时秒": "",
                }
            )
            continue

        started = time.perf_counter()
        result = diagnose_with_agent(
            str(record.get("student_code") or ""),
            str(record.get("compiler_error") or ""),
            str(record.get("problem_text") or ""),
            owner_code="owner",
            history_records=list(records.values()),
        )
        elapsed = round(time.perf_counter() - started, 2)
        latencies.append(elapsed)
        parsed = result["parsed"]
        model_category = base_category(parsed.get("错因类别", ""))
        model_knowledge = str(parsed.get("知识点") or "")[:3]
        agreement = result.get("category_agreement")
        rows.append(
            {
                "记录": record_id,
                "状态": "完成",
                "期望类别": expected["category"],
                "编译器初判": result.get("compiler_category") or "无编译错误",
                "模型类别": model_category,
                "期望知识点": expected["knowledge"],
                "模型知识点": model_knowledge,
                "格式有效": "是" if result.get("valid") else "否",
                "类别一致": (
                    "是"
                    if agreement is True
                    else "否"
                    if agreement is False
                    else "无编译器初判"
                ),
                "耗时秒": elapsed,
            }
        )

    fieldnames = [
        "记录",
        "状态",
        "期望类别",
        "编译器初判",
        "模型类别",
        "期望知识点",
        "模型知识点",
        "格式有效",
        "类别一致",
        "耗时秒",
    ]
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    completed = [row for row in rows if row["状态"] == "完成"]
    model_category_correct = sum(
        row["模型类别"] == row["期望类别"] for row in completed
    )
    knowledge_correct = sum(
        row["模型知识点"] == row["期望知识点"] for row in completed
    )
    format_valid = sum(row["格式有效"] == "是" for row in completed)
    compiler_rows = [row for row in completed if row["编译器初判"] != "无编译错误"]
    compiler_correct = sum(
        row["编译器初判"] == row["期望类别"] for row in compiler_rows
    )
    agreement_rows = [
        row for row in completed if row["类别一致"] in {"是", "否"}
    ]
    agreement_count = sum(row["类别一致"] == "是" for row in agreement_rows)
    average_time = round(sum(latencies) / len(latencies), 2) if latencies else 0

    REPORT_PATH.parent.mkdir(exist_ok=True)
    report = f"""# 智能体固定样本评测

评测日期：2026-12-02

数据范围：R004–R009 六条已保存真实作业。R010 分类存在争议，不纳入本轮严格准确率。

## 汇总

| 指标 | 结果 |
|---|---:|
| 完成记录 | {len(completed)} |
| 模型主类正确 | {model_category_correct} / {len(completed)} |
| 模型知识点正确 | {knowledge_correct} / {len(completed)} |
| 格式校验通过 | {format_valid} / {len(completed)} |
| 编译器有初判的记录 | {len(compiler_rows)} |
| 编译器初判正确 | {compiler_correct} / {len(compiler_rows) if compiler_rows else 0} |
| 编译器与模型类别一致 | {agreement_count} / {len(agreement_rows) if agreement_rows else 0} |
| 平均单次耗时 | {average_time} 秒 |

## 明细

| 记录 | 期望类别 | 编译器初判 | 模型类别 | 期望知识点 | 模型知识点 | 格式有效 | 类别一致 | 耗时 |
|---|---|---|---|---|---|---|---:|
"""
    for row in rows:
        report += (
            f"| {row['记录']} | {row['期望类别']} | {row['编译器初判']} | "
            f"{row['模型类别']} | {row['期望知识点']} | {row['模型知识点']} | "
            f"{row['格式有效']} | {row['类别一致']} | {row['耗时秒']} |\n"
        )
    report += """
## 使用限制

这是开发期小样本评测，不代表最终产品准确率。编译器只能覆盖确定的语法/类型问题；
语义错误、同类题质量和多用户数据隔离仍需继续验证。
"""
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(json.dumps({"records": len(completed), "csv": str(CSV_PATH), "report": str(REPORT_PATH)}, ensure_ascii=True))


if __name__ == "__main__":
    main()
