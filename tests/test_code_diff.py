from __future__ import annotations

import unittest

from code_diff import build_comparison_html, build_diff_rows, diff_counts


class CodeDiffTests(unittest.TestCase):
    def test_builds_aligned_rows_and_counts(self) -> None:
        original = "int main(void) {\nprintf(\"x\")\nreturn 0;\n}"
        corrected = "int main(void) {\nprintf(\"x\");\nreturn 0;\n}"

        rows = build_diff_rows(original, corrected)
        counts = diff_counts(rows)

        self.assertEqual(counts["changed"], 1)
        self.assertEqual(counts["old"], 1)
        self.assertEqual(counts["new"], 1)
        changed = [row for row in rows if row["kind"] != "same"]
        self.assertEqual(changed[0]["old_text"], 'printf("x")')
        self.assertEqual(changed[0]["new_text"], 'printf("x");')

    def test_identical_code_has_no_differences(self) -> None:
        code = "int main(void) { return 0; }"

        rows = build_diff_rows(code, code)

        self.assertEqual(diff_counts(rows)["changed"], 0)

    def test_comparison_card_is_compact_aligned_html(self) -> None:
        rows = build_diff_rows(
            'int main(void) {\n    printf("x")\n    return 0;\n}',
            'int main(void) {\n    printf("x");\n    return 0;\n}',
        )

        panel = build_comparison_html(rows, diff_counts(rows))

        self.assertTrue(panel.startswith("<div"))
        self.assertNotIn("\n", panel)
        self.assertIn("代码修改对照", panel)
        self.assertIn("左侧是被修改的原代码", panel)
        self.assertIn("grid-template-columns:minmax(0,1fr) minmax(0,1fr);", panel)
        self.assertIn("background:rgba(34,197,94,.11);", panel)
        self.assertIn("background:rgba(239,68,68,.11);", panel)
        self.assertIn("printf(&quot;x&quot;);", panel)
        self.assertIn("max-height:360px;overflow-y:auto;", panel)

        printable = build_comparison_html(
            rows,
            diff_counts(rows),
            scrollable=False,
        )
        self.assertIn("overflow:visible;", printable)
        self.assertNotIn("max-height:360px", printable)


if __name__ == "__main__":
    unittest.main()
