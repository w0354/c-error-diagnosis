from __future__ import annotations

import unittest
from unittest.mock import patch

import learning_sheet
from learning_sheet import build_learning_sheet


class LearningSheetTests(unittest.TestCase):
    def test_builds_self_contained_html_with_all_learning_sections(self) -> None:
        record = {
            "显示编号": "R004",
            "日期": "2026-12-21",
            "它判的类别": "漏分号",
            "知识点": "K01｜程序结构与预处理",
            "来源": "构造测试",
            "重做结果": "未重做",
            "student_code": (
                '#include <stdio.h>\nint main(void) {\n'
                '    printf("x")\n    return 0;\n}'
            ),
            "correct_code": (
                '#include <stdio.h>\nint main(void) {\n'
                '    printf("x");\n    return 0;\n}'
            ),
            "practice_scenario": "输出两个整数的和。",
            "practice_code": "int main(void) { return 0 }",
            "practice_answer": "第1行缺少分号。",
            "practice_correct_code": "int main(void) { return 0; }",
            "compiler_error": "expected ';' before 'return'",
            "problem_text": "输出字符 x",
            "raw_response": (
                "【判断依据】第3行缺少分号。\n"
                "【复习方向】检查语句结尾。\n"
                "【逐行说明】补上分号。"
            ),
        }

        sheet = build_learning_sheet(record)

        self.assertTrue(sheet.startswith("<!doctype html>"))
        self.assertIn("C 语言错题学习单 · R004", sheet)
        self.assertIn("代码修改对照", sheet)
        self.assertIn("复习方向：检查语句结尾。", sheet)
        self.assertIn("同类题练习", sheet)
        self.assertIn("printf(&quot;x&quot;)</span>", sheet)
        self.assertIn("overflow:visible;", sheet)
        self.assertIn('.comparison [style*="max-height:360px"]', sheet)
        self.assertIn("max-height: none !important;", sheet)

    def test_falls_back_when_cached_comparison_function_has_old_signature(self) -> None:
        record = {
            "显示编号": "R004",
            "student_code": "int main(void) { return 0 }",
            "correct_code": "int main(void) { return 0; }",
        }
        with patch.object(
            learning_sheet,
            "build_comparison_html",
            side_effect=[TypeError("unexpected keyword"), "<div>fallback</div>"],
        ) as mocked:
            sheet = build_learning_sheet(record)

        self.assertEqual(mocked.call_count, 2)
        self.assertIn("<div>fallback</div>", sheet)
        self.assertIn("max-height: none !important;", sheet)


if __name__ == "__main__":
    unittest.main()
