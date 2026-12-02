from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from agent import diagnose_with_agent


HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "holdout_cases.json"
CSV_PATH = HERE / "holdout_results.csv"
REPORT_PATH = HERE / "reports" / "holdout_evaluation.md"


def base_category(value: str) -> str:
    return str(value or "").split("（", 1)[0].split("(", 1)[0].strip()


def main() -> None:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    rows = []
    latencies = []
    for case in cases:
        started = time.perf_counter()
        result = diagnose_with_agent(
            case["code"],
            case["error"],
            case.get("problem", ""),
            owner_code="holdout",
            history_records=[],
        )
        elapsed = round(time.perf_counter() - started, 2)
        latencies.append(elapsed)
        parsed = result["parsed"]
        model_category = base_category(parsed.get("错因类别", ""))
        model_knowledge = str(parsed.get("知识点") or "")[:3]
        compiler_category = result.get("compiler_category") or "无编译器初判"
        agreement = result.get("category_agreement")
        rows.append(
            {
                "案例": case["id"],
                "名称": case["name"],
                "期望类别": case["category"],
                "编译器初判": compiler_category,
                "模型类别": model_category,
                "期望知识点": case["knowledge"],
                "模型知识点": model_knowledge,
                "格式有效": "是" if result.get("valid") else "否",
                "类别一致": (
                    "是" if agreement is True else "否" if agreement is False else "无编译器初判"
                ),
                "耗时秒": elapsed,
            }
        )

    fieldnames = list(rows[0].keys()) if rows else []
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    category_correct = sum(row["模型类别"] == row["期望类别"] for row in rows)
    knowledge_correct = sum(row["模型知识点"] == row["期望知识点"] for row in rows)
    format_valid = sum(row["格式有效"] == "是" for row in rows)
    compiler_rows = [
        row for row in rows if row["编译器初判"] != "无编译器初判"
    ]
    compiler_correct = sum(
        row["编译器初判"] == row["期望类别"] for row in compiler_rows
    )
    average_time = round(sum(latencies) / len(latencies), 2) if latencies else 0

    REPORT_PATH.parent.mkdir(exist_ok=True)
    report = f"""# 智能体留出测试

评测日期：2026-12-02

本测试使用未写入 Supabase 的独立代码案例，避免直接复用 R004–R009 进行调参。

## 汇总

| 指标 | 结果 |
|---|---:|
| 案例数 | {len(rows)} |
| 主类正确 | {category_correct} / {len(rows)} |
| 知识点正确 | {knowledge_correct} / {len(rows)} |
| 格式校验通过 | {format_valid} / {len(rows)} |
| 编译器有初判案例 | {len(compiler_rows)} |
| 编译器初判正确 | {compiler_correct} / {len(compiler_rows) if compiler_rows else 0} |
| 平均耗时 | {average_time} 秒 |

## 明细

| 案例 | 名称 | 期望类别 | 编译器初判 | 模型类别 | 期望知识点 | 模型知识点 | 格式有效 | 类别一致 | 耗时 |
|---|---|---|---|---|---|---|---|---:|
"""
    for row in rows:
        report += (
            f"| {row['案例']} | {row['名称']} | {row['期望类别']} | "
            f"{row['编译器初判']} | {row['模型类别']} | {row['期望知识点']} | "
            f"{row['模型知识点']} | {row['格式有效']} | {row['类别一致']} | {row['耗时秒']} |\n"
        )
    report += """
## 解释边界

这是开发期留出测试，不是大规模准确率；它用于检查当前规则是否只对调参样本有效。
编译器只能直接覆盖可以由编译器证明的错误，语义错误仍依赖模型和人工标签。
"""
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "cases": len(rows),
                "category_correct": category_correct,
                "knowledge_correct": knowledge_correct,
                "report": str(REPORT_PATH),
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
