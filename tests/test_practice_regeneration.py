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
    def test_replaces_only_practice_sections(self) -> None:
        with (
            patch.object(agent, "diagnose_practice", return_value=NEW_PRACTICE),
            patch.object(agent, "check_c", return_value=compile_ok()),
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
            )

        self.assertTrue(result["valid"])
        self.assertEqual(result["attempts"], 1)
        self.assertIn("计算两个整数的和", result["raw_text"])
        self.assertNotIn("原来的同类题情景", result["raw_text"])
        self.assertIn("【判断依据】\n第3行缺少分号。", result["raw_text"])
        self.assertIn("【正确代码】\n#include <stdio.h>", result["raw_text"])

    def test_retries_when_new_question_is_identical(self) -> None:
        with (
            patch.object(
                agent,
                "diagnose_practice",
                side_effect=[SAME_PRACTICE, NEW_PRACTICE],
            ) as mocked,
            patch.object(agent, "check_c", return_value=compile_ok()),
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
                max_attempts=3,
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
        ):
            result = agent.regenerate_practice_sections(
                CURRENT_RAW,
                "int main(void) { return 0; }",
                "expected ';'",
                max_attempts=3,
            )

        self.assertTrue(result["valid"])
        self.assertEqual(mocked.call_count, 2)


if __name__ == "__main__":
    unittest.main()
