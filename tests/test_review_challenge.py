from __future__ import annotations

import unittest

import pandas as pd

from review_challenge import (
    build_challenge_header_html,
    build_review_queue,
    summarize_challenge,
)


class ReviewChallengeTests(unittest.TestCase):
    def test_builds_up_to_three_eligible_pending_records(self) -> None:
        dataframe = pd.DataFrame(
            [
                {
                    "数据库ID": "u1",
                    "显示编号": "R001",
                    "它判的类别": "漏分号",
                    "知识点": "K01｜程序结构与预处理",
                    "problem_text": "",
                    "student_code": "int main(void){return 0}",
                    "correct_code": "int main(void){return 0;}",
                    "复习原因": "从未重做",
                    "连续通过": 0,
                    "下次复习": "今天",
                },
                {
                    "数据库ID": "u2",
                    "显示编号": "R002",
                    "它判的类别": "逻辑错误",
                    "知识点": "K07｜循环结构",
                    "problem_text": "求和",
                    "student_code": "",
                    "correct_code": "int main(void){return 0;}",
                },
                {
                    "数据库ID": "u3",
                    "显示编号": "R003",
                    "它判的类别": "循环边界",
                    "知识点": "K07｜循环结构",
                    "problem_text": "",
                    "student_code": "int main(void){return 1}",
                    "correct_code": "int main(void){return 0;}",
                },
                {
                    "数据库ID": "u4",
                    "显示编号": "R004",
                    "它判的类别": "变量未初始化",
                    "知识点": "K11｜变量初始化与作用域",
                    "problem_text": "",
                    "student_code": "int main(void){return 2}",
                    "correct_code": "int main(void){return 0;}",
                },
                {
                    "数据库ID": "u5",
                    "显示编号": "R005",
                    "它判的类别": "函数返回值与参数",
                    "知识点": "K10｜函数与参数传递",
                    "problem_text": "",
                    "student_code": "int main(void){return 3}",
                    "correct_code": "int main(void){return 0;}",
                },
            ]
        )

        queue = build_review_queue(dataframe)

        self.assertEqual([item["display_id"] for item in queue], ["R001", "R003", "R004"])
        self.assertEqual(queue[0]["review_reason"], "从未重做")

    def test_summarizes_first_try_and_attempts(self) -> None:
        state = {
            "queue": [{"display_id": "R001"}, {"display_id": "R002"}],
            "results": [
                {"display_id": "R001", "first_try": True},
                {"display_id": "R002", "first_try": False},
            ],
            "attempts": [{}, {}, {}],
        }

        summary = summarize_challenge(state)

        self.assertEqual(
            summary,
            {
                "total": 2,
                "completed": 2,
                "first_try_correct": 1,
                "attempts": 3,
            },
        )

    def test_builds_distinct_challenge_header_with_stage_states(self) -> None:
        state = {
            "queue": [
                {"display_id": "R001"},
                {"display_id": "R002"},
                {"display_id": "R003"},
            ],
            "results": [{"display_id": "R001", "first_try": True}],
            "index": 1,
            "completed": False,
        }

        header = build_challenge_header_html(state)

        self.assertTrue(header.startswith("<div"))
        self.assertNotIn("\n", header)
        self.assertIn("今日复习闯关", header)
        self.assertIn("今日重点 3 题", header)
        self.assertIn("已通关", header)
        self.assertIn("当前关", header)
        self.assertIn("待完成", header)

    def test_empty_header_still_explains_no_due_today(self) -> None:
        header = build_challenge_header_html(
            {"queue": [], "results": [], "index": 0, "completed": False}
        )

        self.assertIn("今日复习闯关", header)
        self.assertIn("今天没有到期的可练习题目", header)
        self.assertIn("今日无到期题", header)

    def test_custom_title_is_used_for_targeted_review(self) -> None:
        header = build_challenge_header_html(
            {
                "queue": [{"display_id": "R001"}],
                "results": [],
                "index": 0,
                "completed": False,
                "title": "K07｜循环结构 专项复习",
                "subtitle": "专项训练",
                "theme": "amber",
            }
        )

        self.assertIn("K07｜循环结构 专项复习", header)
        self.assertIn("专项训练", header)
        self.assertIn("rgba(245,158,11,.20)", header)


if __name__ == "__main__":
    unittest.main()
