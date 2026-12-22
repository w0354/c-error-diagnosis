from __future__ import annotations

import unittest
from urllib.error import URLError
from unittest.mock import patch

import redo_review


class RedoReviewTests(unittest.TestCase):
    def test_compile_failure_keeps_compiler_details_and_actionable_suggestion(self) -> None:
        compiler_result = {
            "available": True,
            "success": False,
            "status": "失败",
            "errors": ["main.c:4:5: error: expected ';' before 'return'"],
            "warnings": [],
            "stderr": "",
        }
        with patch.object(redo_review, "check_c", return_value=compiler_result):
            result = redo_review.review_redo(
                same_type_code="int main(void) { return 0; }",
                redo_code="int main(void) { return 0 }",
                correct_code="int main(void) { return 0; }",
                mode="original",
            )

        self.assertEqual(result["verdict"], "错误")
        self.assertEqual(result["reason"], "重做代码没有通过编译。")
        self.assertEqual(result["compiler"]["errors"], compiler_result["errors"])
        self.assertIn("根据下方编译器错误", result["suggestion"])
        self.assertIn("expected ';'", result["suggestion"])

    def test_connection_reset_becomes_visible_diagnosis_error(self) -> None:
        compiler_ok = {
            "available": True,
            "success": True,
            "status": "通过",
            "errors": [],
            "warnings": [],
            "stderr": "",
        }
        with (
            patch.object(redo_review, "check_c", return_value=compiler_ok),
            patch.object(
                redo_review.urllib.request,
                "urlopen",
                side_effect=URLError("connection reset"),
            ),
        ):
            with self.assertRaises(redo_review.DiagnosisError) as caught:
                redo_review.review_redo(
                    same_type_code="int main(void) { return 0; }",
                    redo_code="int main(void) { return 0; }",
                    correct_code="int main(void) { return 0; }",
                    mode="original",
                )

        self.assertIn("无法连接 DeepSeek", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
