from __future__ import annotations

import unittest

import pandas as pd

from record_search import filter_records_by_query


class RecordSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dataframe = pd.DataFrame(
            [
                {
                    "显示编号": "R004",
                    "代码片段": "R004",
                    "报错信息": "expected ';'",
                    "它判的类别": "漏分号",
                    "知识点": "K01｜程序结构与预处理",
                    "student_code": "int main(void) { printf(\"x\") }",
                    "problem_text": "输出 x",
                    "compiler_error": "expected ';'",
                    "explanation": "第3行缺少分号。",
                },
                {
                    "显示编号": "R006",
                    "代码片段": "R006",
                    "报错信息": "运行结果错误",
                    "它判的类别": "逻辑错误",
                    "知识点": "K07｜循环结构",
                    "student_code": "for (i = 0; i < 5; i++) sum += a[i];",
                    "problem_text": "求平均分",
                    "compiler_error": "无",
                    "explanation": "循环指标使用错误。",
                },
            ]
        )

    def test_searches_by_id_code_error_and_knowledge(self) -> None:
        for query, expected in [
            ("r004", "R004"),
            ("printf", "R004"),
            ("K07", "R006"),
            ("求平均分", "R006"),
            ("expected ';'", "R004"),
        ]:
            with self.subTest(query=query):
                result = filter_records_by_query(self.dataframe, query)
                self.assertEqual(result["显示编号"].tolist(), [expected])

    def test_blank_query_returns_all_records(self) -> None:
        result = filter_records_by_query(self.dataframe, "   ")
        self.assertEqual(len(result), len(self.dataframe))


if __name__ == "__main__":
    unittest.main()
