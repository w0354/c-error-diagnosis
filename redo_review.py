from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from compiler_tool import check_c
from diagnose import DiagnosisError, load_settings


SYSTEM_PROMPT = """你是 C 语言重做批改助手。你只判断学生提交的重做代码是否修正了同类题的主要错误。

不要重新生成九段诊断，不要执行代码，不要编造测试结果。必须根据给定的同类题、学生重做代码、参考答案和正确代码判断。

只输出以下四行，每行以固定标记开头：
【重做结论】正确、部分正确、错误或不能确定
【编译情况】如果给了编译器信息，概括它的确定性结果
【原因】说明学生是否修正了主要错误；不要只因为代码不同就判错
【下一步建议】给出一个具体检查或修改动作

判定规则：
1. 编译失败时，最多判“部分正确”或“错误”，并指出具体编译问题。
2. 代码能编译且主要错误已修复，判“正确”；代码可以不同，只要满足题意即可。
3. 只修复了表面现象但保留主要问题，判“部分正确”。
4. 仍保留原错误，判“错误”。
5. 无法确认题意或缺少关键信息，判“不能确定”。
"""

ORIGINAL_PROMPT = """你是 C 语言错题重做批改助手。你只判断学生修改后的代码是否修复了原来这道路题的主要错误。

不要重新生成九段诊断，不要执行代码，不要编造测试结果。必须结合原题代码、题目要求、学生重做代码和正确代码判断。

只输出以下四行：
【重做结论】正确、部分正确、错误或不能确定
【编译情况】概括编译器给出的确定性结果
【原因】说明主要错误是否被修复；不要因为代码写法不同就判错
【下一步建议】给出一个具体检查或修改动作

判定规则：
1. 编译失败时，不能判“正确”。
2. 代码能编译且原题的主要错误已修复、题意得到满足，判“正确”。
3. 只修复了一部分，判“部分正确”。
4. 仍然保留原主要错误，判“错误”。
5. 没有题目要求且无法确定原题意图时，判“不能确定”。
"""


def _extract(text: str, label: str) -> str:
    pattern = rf"【{re.escape(label)}】\s*(.*?)(?=\n?【[^】]+】|\Z)"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""


def _call_model(messages: list[dict]) -> str:
    settings = load_settings()
    endpoint = settings["DEEPSEEK_BASE_URL"].rstrip("/") + "/chat/completions"
    body = {
        "model": settings["DEEPSEEK_MODEL"],
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": 1200,
        "stream": False,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise DiagnosisError(f"重做复核请求失败（HTTP {exc.code}）：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DiagnosisError("无法连接 DeepSeek 进行重做复核。") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DiagnosisError("重做复核返回内容不是有效 JSON，请稍后重试。") from exc
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise DiagnosisError("重做复核返回了无法识别的结果。") from exc
    if not isinstance(content, str) or not content.strip():
        raise DiagnosisError("重做复核没有返回内容。")
    return content.strip()


def review_redo(
    same_type_code: str,
    redo_code: str,
    correct_code: str,
    answer_text: str = "",
    problem_text: str = "",
    mode: str = "same_type",
) -> dict:
    redo_code = str(redo_code or "").strip()
    if not redo_code:
        raise DiagnosisError("请先输入你的重做代码。")

    compiler = check_c(redo_code)
    if not compiler.get("available"):
        return {
            "verdict": "不能确定",
            "compiler": compiler,
            "raw": "",
            "reason": "当前环境无法调用 C 编译器，不能完成重做验证。",
        }
    if not compiler.get("success"):
        errors = compiler.get("errors") or []
        first_error = str(errors[0]).strip() if errors else ""
        suggestion = (
            "先根据下方编译器错误修复语法或类型问题，再重新提交。"
            + (f" 优先检查：{first_error}" if first_error else "")
        )
        return {
            "verdict": "错误",
            "compiler": compiler,
            "raw": "",
            "reason": "重做代码没有通过编译。",
            "suggestion": suggestion,
        }

    task_label = "原题代码" if mode == "original" else "同类题代码"
    user_content = f"""任务类型：
{"原题重做" if mode == "original" else "同类题练习"}

{task_label}：
<<<
{same_type_code.strip()}
>>>

题目要求：
<<<
{problem_text.strip() or '未提供完整题目要求'}
>>>

同类题参考答案：
<<<
{answer_text.strip() or '未提供'}
>>>

参考正确代码：
<<<
{correct_code.strip()}
>>>

学生重做代码：
<<<
{redo_code}
>>>

编译器语法检查：通过。
请严格按照固定四行格式复核。"""
    raw = _call_model(
        [
            {
                "role": "system",
                "content": ORIGINAL_PROMPT if mode == "original" else SYSTEM_PROMPT,
            },
            {"role": "user", "content": user_content},
        ]
    )
    verdict = _extract(raw, "重做结论")
    normalized = verdict.replace(" ", "")
    if normalized not in {"正确", "部分正确", "错误", "不能确定"}:
        normalized = "不能确定"
    return {
        "verdict": normalized,
        "compiler": compiler,
        "raw": raw,
        "reason": _extract(raw, "原因"),
        "suggestion": _extract(raw, "下一步建议"),
    }
