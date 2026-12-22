from __future__ import annotations

import unittest
from unittest.mock import patch

import agent


VALID_RAW = """【原文核对】
#include <stdio.h>
int main(void) {
【错因类别】漏分号
【判断依据】第3行缺少分号。
【知识点】K01｜程序结构与预处理
【复习方向】检查语句结尾。
【同类题情景】仅凭代码判断，无需题目
【同类题代码】#include <stdio.h>
int main(void) {
printf("x")
return 0;
}
【同类题答案】第3行缺少分号。
【同类题正确代码】#include <stdio.h>
int main(void) {
printf("x");
return 0;
}
【正确代码】#include <stdio.h>
int main(void) {
printf("x");
return 0;
}
【逐行说明】第3行补分号。"""


class AgentQualityGateTests(unittest.TestCase):
    def test_retries_invalid_candidate_before_returning(self) -> None:
        invalid_raw = VALID_RAW.replace(
            "【同类题答案】第3行缺少分号。",
            "【同类题答案】",
        )
        student_compiler = {
            "available": True,
            "success": False,
            "status": "失败",
            "errors": ["error: expected ';'"],
            "stderr": "",
        }
        code_compiler = {
            "available": True,
            "success": True,
            "status": "通过",
            "errors": [],
            "warnings": [],
            "stderr": "",
        }
        compiler_results = [student_compiler] + [code_compiler] * 6
        with (
            patch.object(agent, "check_c", side_effect=compiler_results),
            patch.object(
                agent,
                "classify_compiler_errors",
                return_value={"category": "漏分号"},
            ),
            patch.object(
                agent,
                "diagnose",
                side_effect=[invalid_raw, VALID_RAW],
            ) as mocked_diagnose,
        ):
            result = agent.diagnose_with_agent(
                "int main(void) { printf(\"x\") }",
                "expected ;",
                use_memory=False,
                max_attempts=3,
            )

        self.assertEqual(mocked_diagnose.call_count, 2)
        self.assertTrue(result["valid"])
        self.assertEqual(result["attempts"], 2)
        self.assertTrue(result["code_quality"]["ok"])
        self.assertEqual(result["practice_source"], "template")
        self.assertTrue(result["template_id"].startswith("SEMI"))

    def test_rejects_generated_code_that_does_not_compile(self) -> None:
        parsed = {
            "错因类别": "逻辑错误",
            "正确代码": (
                '#include <stdio.h>\nint main(void){printf("ok");return 0;}'
            ),
            "同类题正确代码": "#include <stdio.h>\nint main(void){return 0",
            "同类题代码": (
                '#include <stdio.h>\nint main(void){printf("x");return 0;}'
            ),
        }

        result = agent._compile_generated_code(parsed)

        self.assertFalse(result["ok"])
        self.assertIn("同类题正确代码编译失败", result["issues"])


if __name__ == "__main__":
    unittest.main()
