from __future__ import annotations

import unittest
from unittest.mock import patch

import agent


CURRENT_RAW = """【原文核对】
#include <stdio.h>
int main(void) {
【错因类别】漏分号
【判断依据】第3行缺少分号。
【知识点】K01｜程序结构与预处理
【复习方向】检查语句结尾。
【同类题情景】原来的同类题情景
【同类题代码】
#include <stdio.h>
int main(void) {
    int a = 1;
    printf("%d", a)
    return 0;
}
【同类题答案】第4行缺少分号。
【同类题正确代码】
#include <stdio.h>
int main(void) {
    int a = 1;
    printf("%d", a);
    return 0;
}
【正确代码】
#include <stdio.h>
int main(void) {
    printf("ok");
    return 0;
}
【逐行说明】检查每条语句末尾。"""

CURRENT_RAW_UNSUPPORTED = CURRENT_RAW.replace(
    "漏分号",
    "字符串处理",
).replace(
    "K01｜程序结构与预处理",
    "K09｜字符数组与字符串",
)

NEW_PRACTICE = """【同类题情景】计算两个整数的和并输出。
【同类题代码】
#include <stdio.h>
int main(void) {
    int a = 2, b = 3;
    printf("%d", a + b)
    return 0;
}
【同类题答案】第4行缺少分号。
【同类题正确代码】
#include <stdio.h>
int main(void) {
    int a = 2, b = 3;
    printf("%d", a + b);
    return 0;
}"""

SAME_PRACTICE = """【同类题情景】原来的同类题情景
【同类题代码】
#include <stdio.h>
int main(void) {
    int a = 1;
    printf("%d", a)
    return 0;
}
【同类题答案】第4行缺少分号。
【同类题正确代码】
#include <stdio.h>
int main(void) {
    int a = 1;
    printf("%d", a);
    return 0;
}"""


def compile_ok() -> dict:
    return {
        "available": True,
        "success": True,
        "status": "通过",
        "errors": [],
        "warnings": [],
        "stderr": "",
    }


class PracticeRegenerationTests(unittest.TestCase):
    def test_uses_verified_template_for_supported_category(self) -> None:
        with (
            patch.object(agent, "diagnose_practice") as mocked_model,
            patch.object(agent, "check_c", return_value=compile_ok()),
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
            )

        self.assertTrue(result["valid"])
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["practice_source"], "template")
        self.assertTrue(result["template_id"].startswith("SEMI"))
        mocked_model.assert_not_called()
        self.assertNotIn("原来的同类题情景", result["raw_text"])
        self.assertIn("【判断依据】\n第3行缺少分号。", result["raw_text"])
        self.assertIn("【正确代码】\n#include <stdio.h>", result["raw_text"])

    def test_template_swap_returns_a_different_question(self) -> None:
        with patch.object(agent, "check_c", return_value=compile_ok()):
            first = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
            )
            second = agent.regenerate_practice_sections(
                first["raw_text"],
                "int main(void) { return 0; }",
                "expected ';'",
            )

        self.assertTrue(first["valid"])
        self.assertTrue(second["valid"])
        self.assertNotEqual(first["template_id"], second["template_id"])
        self.assertNotEqual(
            first["parsed"]["同类题代码"],
            second["parsed"]["同类题代码"],
        )

    def test_hybrid_uses_model_after_all_templates_were_seen(self) -> None:
        def fake_compile(code: str, timeout: int = 15) -> dict:
            missing_semicolon = (
                'printf("%d", a + b)' in code
                and 'printf("%d", a + b);' not in code
            )
            if missing_semicolon:
                return {
                    "available": True,
                    "success": False,
                    "status": "失败",
                    "errors": ["error: expected ';' before 'return'"],
                    "warnings": [],
                    "stderr": "",
                }
            return compile_ok()

        with (
            patch.object(agent, "check_c", side_effect=fake_compile),
            patch.object(agent, "diagnose_practice", return_value=NEW_PRACTICE) as mocked,
        ):
            first = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
            )
            second = agent.regenerate_practice_sections(
                first["raw_text"],
                "int main(void) { return 0; }",
                "expected ';'",
                excluded_template_ids={first["template_id"]},
            )
            third = agent.regenerate_practice_sections(
                second["raw_text"],
                "int main(void) { return 0; }",
                "expected ';'",
                allow_template=False,
                excluded_template_ids={
                    first["template_id"],
                    second["template_id"],
                },
            )

        self.assertEqual(first["practice_source"], "template")
        self.assertEqual(second["practice_source"], "template")
        self.assertEqual(third["practice_source"], "model")
        self.assertTrue(third["valid"])
        self.assertEqual(mocked.call_count, 1)

    def test_retries_when_new_question_is_identical(self) -> None:
        with (
            patch.object(
                agent,
                "diagnose_practice",
                side_effect=[SAME_PRACTICE, NEW_PRACTICE],
            ) as mocked,
            patch.object(agent, "check_c", return_value=compile_ok()),
            patch.object(
                agent,
                "verify_practice_category",
                return_value="【符合目标错因】\n是\n\n【原因】\n错误类型一致。",
            ),
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW_UNSUPPORTED,
                "int main(void) { return 0; }",
                "expected ';'",
                max_attempts=3,
                allow_template=False,
            )

        self.assertTrue(result["valid"])
        self.assertEqual(mocked.call_count, 2)

    def test_retries_when_correct_code_does_not_compile(self) -> None:
        failed = {
            **compile_ok(),
            "success": False,
            "status": "失败",
            "errors": ["error: expected '}'"],
        }
        with (
            patch.object(
                agent,
                "diagnose_practice",
                side_effect=[NEW_PRACTICE, NEW_PRACTICE],
            ) as mocked,
            patch.object(
                agent,
                "check_c",
                side_effect=[compile_ok(), failed, compile_ok(), compile_ok()],
            ),
            patch.object(
                agent,
                "verify_practice_category",
                return_value="【符合目标错因】\n是\n\n【原因】\n错误类型一致。",
            ),
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW_UNSUPPORTED,
                "int main(void) { return 0; }",
                "expected ';'",
                max_attempts=3,
                allow_template=False,
            )

        self.assertTrue(result["valid"])
        self.assertEqual(mocked.call_count, 2)


if __name__ == "__main__":
    unittest.main()
