from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from compiler_tool import find_compiler


@dataclass(frozen=True)
class PracticeTemplate:
    id: str
    category: str
    scenario: str
    wrong_code: str
    answer: str
    correct_code: str
    validation_mode: str
    expected_error: str = ""
    expected_correct_output: str = ""
    input_text: str = ""


TEMPLATES: tuple[PracticeTemplate, ...] = (
    PracticeTemplate(
        id="SEMI01",
        category="漏分号",
        scenario="计算长方形的周长并输出结果。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int width = 6, height = 4;
    int perimeter = 2 * (width + height);
    printf("perimeter=%d\\n", perimeter)
    return 0;
}""",
        answer="第5行 printf 语句末尾缺少分号，编译器会在下一行 return 前报错。",
        correct_code="""#include <stdio.h>
int main(void) {
    int width = 6, height = 4;
    int perimeter = 2 * (width + height);
    printf("perimeter=%d\\n", perimeter);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="expected ';'",
    ),
    PracticeTemplate(
        id="SEMI02",
        category="漏分号",
        scenario="比较两个整数并保存其中较大的数。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a = 8, b = 5;
    int max = a > b ? a : b
    printf("%d\\n", max);
    return 0;
}""",
        answer="第4行变量 max 的赋值语句末尾缺少分号。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a = 8, b = 5;
    int max = a > b ? a : b;
    printf("%d\\n", max);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="expected ',' or ';'",
    ),
    PracticeTemplate(
        id="BRACE01",
        category="括号不配对",
        scenario="把一个整数翻倍并输出结果。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int number = 12;
    int doubled = number * 2;
    printf("doubled=%d\\n", doubled);
    return 0;""",
        answer="main 函数的左花括号没有对应的右花括号，程序末尾缺少 }。",
        correct_code="""#include <stdio.h>
int main(void) {
    int number = 12;
    int doubled = number * 2;
    printf("doubled=%d\\n", doubled);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="expected",
    ),
    PracticeTemplate(
        id="BRACE02",
        category="括号不配对",
        scenario="判断两个数的大小，如果第一个数更大就输出 bigger。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a = 9, b = 4;
    if (a > b {
        printf("bigger\\n");
    }
    return 0;
}""",
        answer="if 条件中的左圆括号没有闭合，应在左花括号前补上 )。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a = 9, b = 4;
    if (a > b) {
        printf("bigger\\n");
    }
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="expected ')'",
    ),
    PracticeTemplate(
        id="PRE01",
        category="预处理指令错误",
        scenario="输出一行文字 hello。",
        wrong_code="""include <stdio.h>
int main(void) {
    printf("hello\\n");
    return 0;
}""",
        answer="第1行头文件包含语句缺少预处理符号 #，应写成 #include <stdio.h>。",
        correct_code="""#include <stdio.h>
int main(void) {
    printf("hello\\n");
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="expected",
    ),
    PracticeTemplate(
        id="PRE02",
        category="预处理指令错误",
        scenario="输出整数 7。",
        wrong_code="""#includes <stdio.h>
int main(void) {
    printf("%d\\n", 7);
    return 0;
}""",
        answer="第1行 #includes 不是合法的预处理指令，应为 #include。",
        correct_code="""#include <stdio.h>
int main(void) {
    printf("%d\\n", 7);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="invalid preprocessing directive",
    ),
    PracticeTemplate(
        id="UNDECL01",
        category="变量未声明",
        scenario="计算两个整数的和并输出结果。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a = 6, b = 7;
    total = a + b;
    printf("%d\\n", total);
    return 0;
}""",
        answer="第4行使用了变量 total，但前面没有声明它的类型。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a = 6, b = 7;
    int total = a + b;
    printf("%d\\n", total);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="undeclared",
    ),
    PracticeTemplate(
        id="UNDECL02",
        category="变量未声明",
        scenario="使用循环依次输出 1、2、3。",
        wrong_code="""#include <stdio.h>
int main(void) {
    for (i = 1; i <= 3; i++) {
        printf("%d\\n", i);
    }
    return 0;
}""",
        answer="第3行循环变量 i 没有声明，应在 for 前写 int i;。",
        correct_code="""#include <stdio.h>
int main(void) {
    int i;
    for (i = 1; i <= 3; i++) {
        printf("%d\\n", i);
    }
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="undeclared",
    ),
    PracticeTemplate(
        id="TYPE01",
        category="类型不匹配",
        scenario="输出整型数组中下标为 1 的元素。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a[3] = {10, 20, 30};
    double i = 1.0;
    printf("%d\\n", a[i]);
    return 0;
}""",
        answer="第5行数组下标 i 是 double 类型，C 语言要求数组下标为整数。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a[3] = {10, 20, 30};
    int i = 1;
    printf("%d\\n", a[i]);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="array subscript is not an integer",
    ),
    PracticeTemplate(
        id="TYPE02",
        category="类型不匹配",
        scenario="把成绩 100 保存到结构体 Score 的 value 成员并输出。",
        wrong_code="""#include <stdio.h>
struct Score { int value; };
int main(void) {
    struct Score s;
    s = 100;
    printf("%d\\n", s.value);
    return 0;
}""",
        answer="第5行不能把 int 直接赋给 struct Score，应修改成员 s.value。",
        correct_code="""#include <stdio.h>
struct Score { int value; };
int main(void) {
    struct Score s;
    s.value = 100;
    printf("%d\\n", s.value);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="incompatible types",
    ),
    PracticeTemplate(
        id="IO01",
        category="输入输出格式",
        scenario="输出整数 65。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int code = 65;
    printf("%c\\n", code);
    return 0;
}""",
        answer="第4行 %c 会输出字符，而题目要求输出整数 65，应使用 %d。",
        correct_code="""#include <stdio.h>
int main(void) {
    int code = 65;
    printf("%d\\n", code);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="65",
    ),
    PracticeTemplate(
        id="IO02",
        category="输入输出格式",
        scenario="以十进制形式输出整数 15。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int number = 15;
    printf("%x\\n", number);
    return 0;
}""",
        answer="第4行 %x 会输出十六进制，题目要求十进制输出，应使用 %d。",
        correct_code="""#include <stdio.h>
int main(void) {
    int number = 15;
    printf("%d\\n", number);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="15",
    ),
    PracticeTemplate(
        id="LOOP01",
        category="循环边界",
        scenario="依次输出 1 到 5，每个数字占一行。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int i;
    for (i = 1; i <= 6; i++) {
        printf("%d\\n", i);
    }
    return 0;
}""",
        answer="第4行循环条件使 i 从 1 跑到 6，应把 i <= 6 改为 i <= 5。",
        correct_code="""#include <stdio.h>
int main(void) {
    int i;
    for (i = 1; i <= 5; i++) {
        printf("%d\\n", i);
    }
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="1 2 3 4 5",
    ),
    PracticeTemplate(
        id="LOOP02",
        category="循环边界",
        scenario="累加数组前三个元素并输出总和。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a[4] = {2, 4, 6, 8};
    int i, sum = 0;
    for (i = 0; i <= 3; i++) {
        sum += a[i];
    }
    printf("%d\\n", sum);
    return 0;
}""",
        answer="题目要求只累加前三个元素，第5行应使用 i < 3，而不是访问 4 个元素。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a[4] = {2, 4, 6, 8};
    int i, sum = 0;
    for (i = 0; i < 3; i++) {
        sum += a[i];
    }
    printf("%d\\n", sum);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="12",
    ),
    PracticeTemplate(
        id="LOGIC01",
        category="逻辑错误",
        scenario="已知 4 个数的总和为 12，计算并输出它们的平均值。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int sum = 12;
    int average = sum / 3;
    printf("%d\\n", average);
    return 0;
}""",
        answer="第4行计算平均值时分母应是 4，写成了 3。",
        correct_code="""#include <stdio.h>
int main(void) {
    int sum = 12;
    int average = sum / 4;
    printf("%d\\n", average);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="3",
    ),
    PracticeTemplate(
        id="LOGIC02",
        category="逻辑错误",
        scenario="求 -5 和 -2 中的较大值并输出。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a = -5, b = -2, max = 0;
    if (a > max) max = a;
    if (b > max) max = b;
    printf("%d\\n", max);
    return 0;
}""",
        answer="第3行把 max 初始化为 0，导致负数无法替换它；应从 a、b 中取初始值。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a = -5, b = -2, max = a;
    if (b > max) max = b;
    printf("%d\\n", max);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="-2",
    ),
    PracticeTemplate(
        id="DIV01",
        category="整数除法与除零",
        scenario="求 3 和 4 的平均值，结果保留两位小数。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int a = 3, b = 4;
    double average = (a + b) / 2;
    printf("%.2f\\n", average);
    return 0;
}""",
        answer="第4行 (a + b) / 2 先执行整数除法结果为 3，应把其中一个数转成 double。",
        correct_code="""#include <stdio.h>
int main(void) {
    int a = 3, b = 4;
    double average = (double)(a + b) / 2;
    printf("%.2f\\n", average);
    return 0;
}""",
        validation_mode="runtime_wrong",
        expected_correct_output="3.50",
    ),
    PracticeTemplate(
        id="DIV02",
        category="整数除法与除零",
        scenario="实现除法程序：除数为 0 时输出提示，否则输出商。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int dividend = 10;
    int divisor = 0;
    printf("result=%d\\n", dividend / divisor);
    return 0;
}""",
        answer="第5行直接计算 dividend / divisor，divisor 为 0 会发生除零异常，应先判断除数。",
        correct_code="""#include <stdio.h>
int main(void) {
    int dividend = 10;
    int divisor = 0;
    if (divisor == 0) {
        printf("cannot divide by zero\\n");
    } else {
        printf("%d\\n", dividend / divisor);
    }
    return 0;
}""",
        validation_mode="runtime_error",
        expected_correct_output="cannot divide by zero",
    ),
    PracticeTemplate(
        id="FUNC01",
        category="函数返回值与参数",
        scenario="计算整数 1 和 2 的和并输出结果。",
        wrong_code="""#include <stdio.h>
int main(void) {
    int total = 3;
    total = total(1, 2);
    printf("%d\\n", total);
    return 0;
}""",
        answer="第4行 total 是 int 变量，不是函数，不能写成 total(1, 2)。",
        correct_code="""#include <stdio.h>
int add(int x, int y) {
    return x + y;
}
int main(void) {
    int s = 3;
    s = add(1, 2);
    printf("%d\\n", s);
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="called object",
    ),
    PracticeTemplate(
        id="FUNC02",
        category="函数返回值与参数",
        scenario="实现 add 函数，并输出 3 与 4 的和。",
        wrong_code="""#include <stdio.h>
int add(int x, int y) {
    return x + y;
}
int main(void) {
    printf("%d\\n", add(3));
    return 0;
}""",
        answer="第6行调用 add 只传了一个参数，但函数定义需要两个参数。",
        correct_code="""#include <stdio.h>
int add(int x, int y) {
    return x + y;
}
int main(void) {
    printf("%d\\n", add(3, 4));
    return 0;
}""",
        validation_mode="compile_error",
        expected_error="too few arguments",
    ),
)


def template_dict(template: PracticeTemplate) -> dict:
    return asdict(template)


def templates_for_category(category: str) -> list[PracticeTemplate]:
    return [item for item in TEMPLATES if item.category == category]


def template_by_id(template_id: str) -> PracticeTemplate | None:
    return next((item for item in TEMPLATES if item.id == template_id), None)


def select_template(
    category: str,
    previous_code: str = "",
    seed: int = 0,
    excluded_ids: set[str] | None = None,
) -> PracticeTemplate | None:
    excluded = set(excluded_ids or set())
    candidates = [
        item
        for item in templates_for_category(category)
        if item.id not in excluded
    ]
    if not candidates:
        return None
    normalized_previous = re.sub(r"\s+", "", str(previous_code or ""))
    different = [
        item
        for item in candidates
        if re.sub(r"\s+", "", item.wrong_code) != normalized_previous
    ]
    pool = different or candidates
    return pool[seed % len(pool)]


def seed_from_text(text: str) -> int:
    digest = hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def to_practice_sections(template: PracticeTemplate) -> dict[str, str]:
    return {
        "同类题情景": template.scenario,
        "同类题代码": template.wrong_code,
        "同类题答案": template.answer,
        "同类题正确代码": template.correct_code,
    }


def _run_process(command: list[str], *, timeout: int = 10) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        capture_output=True,
        timeout=timeout,
    )


def validate_template(template: PracticeTemplate) -> dict:
    compiler = find_compiler()
    if not compiler:
        return {
            "ok": False,
            "mode": template.validation_mode,
            "issues": ["编译器不可用"],
            "wrong_compile": "无法检查",
            "correct_compile": "无法检查",
            "wrong_run": "",
            "correct_run": "",
            "wrong_output": "",
            "correct_output": "",
        }

    issues: list[str] = []
    result = {
        "ok": False,
        "mode": template.validation_mode,
        "issues": issues,
        "wrong_compile": "",
        "correct_compile": "",
        "wrong_run": "",
        "correct_run": "",
        "wrong_output": "",
        "correct_output": "",
    }
    with tempfile.TemporaryDirectory(prefix="practice-template-") as temp:
        workdir = Path(temp)
        wrong_path = workdir / "wrong.c"
        correct_path = workdir / "correct.c"
        wrong_path.write_text(template.wrong_code, encoding="utf-8")
        correct_path.write_text(template.correct_code, encoding="utf-8")

        if template.validation_mode in {"compile_error", "runtime_wrong", "runtime_error"}:
            wrong_compile = _run_process(
                [
                    compiler,
                    "-fsyntax-only",
                    "-std=c99",
                    "-Wall",
                    "-Wextra",
                    str(wrong_path),
                ]
            )
            correct_compile = _run_process(
                [
                    compiler,
                    "-fsyntax-only",
                    "-std=c99",
                    "-Wall",
                    "-Wextra",
                    str(correct_path),
                ]
            )
            wrong_stderr = wrong_compile.stderr.decode("utf-8", errors="replace")
            result["wrong_compile"] = "失败" if wrong_compile.returncode != 0 else "通过"
            result["correct_compile"] = (
                "通过" if correct_compile.returncode == 0 else "失败"
            )
            if correct_compile.returncode != 0:
                issues.append("正确代码未通过编译")

            if template.validation_mode == "compile_error":
                if wrong_compile.returncode == 0:
                    issues.append("错误代码没有产生编译错误")
                elif template.expected_error.lower() not in wrong_stderr.lower():
                    issues.append(
                        f"编译错误不包含预期关键字：{template.expected_error}"
                    )
            else:
                if wrong_compile.returncode != 0:
                    issues.append("运行类错误代码不应产生编译错误")
                wrong_exe = workdir / "wrong.exe"
                correct_exe = workdir / "correct.exe"
                wrong_build = _run_process(
                    [
                        compiler,
                        "-std=c99",
                        "-Wall",
                        "-Wextra",
                        str(wrong_path),
                        "-o",
                        str(wrong_exe),
                    ]
                )
                correct_build = _run_process(
                    [
                        compiler,
                        "-std=c99",
                        "-Wall",
                        "-Wextra",
                        str(correct_path),
                        "-o",
                        str(correct_exe),
                    ]
                )
                if wrong_build.returncode != 0 or correct_build.returncode != 0:
                    issues.append("生成可执行文件失败")
                else:
                    try:
                        wrong_run = _run_process(
                            [str(wrong_exe)],
                            timeout=5,
                        )
                        result["wrong_run"] = (
                            "正常" if wrong_run.returncode == 0 else "异常退出"
                        )
                        result["wrong_output"] = wrong_run.stdout.decode(
                            "utf-8", errors="replace"
                        ).strip()
                    except subprocess.TimeoutExpired:
                        result["wrong_run"] = "超时"
                    try:
                        correct_run = _run_process(
                            [str(correct_exe)],
                            timeout=5,
                        )
                        result["correct_run"] = (
                            "正常" if correct_run.returncode == 0 else "异常退出"
                        )
                        result["correct_output"] = correct_run.stdout.decode(
                            "utf-8", errors="replace"
                        ).strip()
                    except subprocess.TimeoutExpired:
                        result["correct_run"] = "超时"

                    expected = re.sub(
                        r"\s+", " ", template.expected_correct_output
                    ).strip()
                    actual_correct = re.sub(
                        r"\s+", " ", result["correct_output"]
                    ).strip()
                    if result["correct_run"] != "正常" or actual_correct != expected:
                        issues.append("正确代码运行输出不符合预期")
                    if template.validation_mode == "runtime_wrong":
                        actual_wrong = re.sub(
                            r"\s+", " ", result["wrong_output"]
                        ).strip()
                        if result["wrong_run"] != "正常" or actual_wrong == expected:
                            issues.append("错误代码没有产生与正确代码不同的结果")
                    elif result["wrong_run"] != "异常退出":
                        issues.append("除零模板没有产生运行异常")

    result["ok"] = not issues
    return result


def validate_all_templates() -> dict[str, dict]:
    return {template.id: validate_template(template) for template in TEMPLATES}
