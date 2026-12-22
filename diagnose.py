from __future__ import annotations

import json
import os
import re
import tomllib
import urllib.error
import urllib.request
from pathlib import Path


HERE = Path(__file__).resolve().parent
PROMPT_PATH = HERE / "prompt_v6.txt"
PRACTICE_PROMPT_PATH = HERE / "prompt_practice.txt"
PRACTICE_VERIFY_PROMPT_PATH = HERE / "prompt_practice_verify.txt"
SECRETS_PATH = HERE / ".streamlit" / "secrets.toml"
PLACEHOLDER = "PASTE_YOUR_KEY_HERE"


class DiagnosisError(RuntimeError):
    """An error that is safe to show in the Streamlit interface."""


def _streamlit_secret(name: str) -> str:
    try:
        import streamlit as st

        value = st.secrets.get(name, "")
    except Exception:
        return ""
    return str(value) if value else ""


def load_settings() -> dict[str, str]:
    values = {
        "DEEPSEEK_API_KEY": os.environ.get("DEEPSEEK_API_KEY", ""),
        "DEEPSEEK_MODEL": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        "DEEPSEEK_BASE_URL": os.environ.get(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
        ),
    }

    configured_path = os.environ.get("DEEPSEEK_SECRETS_FILE")
    secrets_path = Path(configured_path) if configured_path else SECRETS_PATH
    if secrets_path.exists():
        try:
            with secrets_path.open("rb") as handle:
                file_values = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise DiagnosisError("无法读取本地密钥文件，请检查 TOML 格式。") from exc
        for key in values:
            if not values[key] and file_values.get(key):
                values[key] = str(file_values[key])

    for key in values:
        if not values[key]:
            values[key] = _streamlit_secret(key)

    if not values["DEEPSEEK_API_KEY"] or values["DEEPSEEK_API_KEY"] == PLACEHOLDER:
        raise DiagnosisError("尚未配置 DeepSeek API Key。")

    return values


def api_key_configured() -> bool:
    try:
        load_settings()
        return True
    except DiagnosisError:
        return False


def _read_prompt(path: Path = PROMPT_PATH) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise DiagnosisError(f"无法读取 {path.name}。") from exc


def _build_messages(
    code: str,
    compiler_error: str,
    problem: str,
    history: str,
    repair_context: str,
) -> list[dict[str, str]]:
    code_lines = code.splitlines()
    line_width = max(2, len(str(len(code_lines))))
    numbered_code = "\n".join(
        f"{number:>{line_width}} | {line}"
        for number, line in enumerate(code_lines, start=1)
    )
    user_parts = [
        "请严格按系统提示中的固定 11 段格式诊断下面的代码。",
        "",
        "以下代码前面的数字是行号，仅用于准确定位。",
        "引用行号时必须以此编号为准，不得自行重新数行。",
        "<<<带行号的学生代码开始>>>",
        numbered_code,
        "<<<带行号的学生代码结束>>>",
        "【原文核对】仍按系统要求写原代码前三行，不要在原文核对中保留行号；",
        "【同类题代码】【同类题正确代码】【正确代码】中也不得保留行号。",
        "",
        "<<<编译器报错或运行现象开始>>>",
        compiler_error.strip() or "未提供编译器报错。",
        "<<<编译器报错或运行现象结束>>>",
    ]
    if problem.strip():
        user_parts.extend(
            [
                "",
                "<<<题目要求、样例与预期结果开始>>>",
                problem.strip(),
                "<<<题目要求、样例与预期结果结束>>>",
            ]
        )
    if history.strip():
        user_parts.extend(
            [
                "",
                "<<<历史摘要开始>>>",
                history.strip(),
                "<<<历史摘要结束>>>",
                "历史摘要只用于复习提示，不得覆盖本次代码和报错中的事实。",
            ]
        )
    if repair_context.strip():
        user_parts.extend(
            [
                "",
                "<<<自动校验未通过，需要修复的内容开始>>>",
                repair_context.strip(),
                "<<<自动校验未通过，需要修复的内容结束>>>",
                "请修复上述全部问题，重新输出完整的 11 段答案。",
                "不要只输出修改部分，不要解释修复过程，不要遗漏任何一段。",
            ]
        )

    return [
        {"role": "system", "content": _read_prompt()},
        {"role": "user", "content": "\n".join(user_parts)},
    ]


def _extract_content(payload: dict) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise DiagnosisError("DeepSeek 返回了无法识别的结果格式。") from exc
    if not isinstance(content, str) or not content.strip():
        raise DiagnosisError("DeepSeek 没有返回诊断内容。")
    return content.strip()


def _normalize_original_section(content: str, code: str) -> str:
    expected = "\n".join(code.splitlines()[:3])
    pattern = re.compile(r"【原文核对】\s*.*?(?=\s*【错因类别】)", re.DOTALL)
    replacement = "【原文核对】\n" + expected + "\n\n"
    return pattern.sub(lambda _: replacement, content, count=1)


def _chat_completion(
    messages: list[dict[str, str]],
    *,
    max_tokens: int = 3500,
    timeout: int = 180,
) -> str:
    settings = load_settings()
    endpoint = settings["DEEPSEEK_BASE_URL"].rstrip("/") + "/chat/completions"
    body = {
        "model": settings["DEEPSEEK_MODEL"],
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": max_tokens,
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
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")[:500]
        raise DiagnosisError(
            f"DeepSeek 请求失败（HTTP {exc.code}）。请检查 Key、余额和接口地址。"
            + (f" 返回信息：{details}" if details else "")
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DiagnosisError("无法连接 DeepSeek，请检查网络后重试。") from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DiagnosisError("DeepSeek 返回内容不是有效 JSON。") from exc
    if payload.get("error"):
        message = payload["error"].get("message", "未知错误")
        raise DiagnosisError(f"DeepSeek 返回错误：{message}")
    return _extract_content(payload)


def diagnose(
    code: str,
    compiler_error: str,
    problem: str = "",
    history: str = "",
    repair_context: str = "",
    timeout: int = 180,
) -> str:
    code = code.strip()
    compiler_error = compiler_error.strip()
    problem = problem.strip()
    history = history.strip()
    repair_context = repair_context.strip()

    if not code:
        raise DiagnosisError("请先输入出错的 C 代码。")
    if len(code) > 16000:
        raise DiagnosisError("代码太长，请控制在 16000 个字符以内。")
    if len(compiler_error) > 6000:
        raise DiagnosisError("报错信息太长，请控制在 6000 个字符以内。")
    if len(problem) > 8000:
        raise DiagnosisError("题目要求和样例太长，请控制在 8000 个字符以内。")
    if len(history) > 4000:
        raise DiagnosisError("历史摘要太长，请控制在 4000 个字符以内。")
    if len(repair_context) > 16000:
        raise DiagnosisError("自动修复上下文太长。")

    content = _chat_completion(
        _build_messages(
            code,
            compiler_error,
            problem,
            history,
            repair_context,
        ),
        timeout=timeout,
    )
    return _normalize_original_section(content, code)


def _build_practice_messages(
    code: str,
    compiler_error: str,
    problem: str,
    diagnosis_text: str,
    previous_practice: str,
    repair_context: str,
) -> list[dict[str, str]]:
    user_parts = [
        "请根据下面的原题诊断，生成一道新的同类题。",
        "",
        "<<<原题诊断开始>>>",
        diagnosis_text[:14000],
        "<<<原题诊断结束>>>",
        "",
        "<<<上一道同类题开始>>>",
        previous_practice[:6000],
        "<<<上一道同类题结束>>>",
        "新题必须与上一道题不同，且只能针对原诊断的主要错误。",
    ]
    if code.strip():
        user_parts.extend(["", "<<<原题代码开始>>>", code[:10000], "<<<原题代码结束>>>"])
    if compiler_error.strip():
        user_parts.extend(
            [
                "",
                "<<<原题编译报错或运行现象开始>>>",
                compiler_error[:5000],
                "<<<原题编译报错或运行现象结束>>>",
            ]
        )
    if problem.strip():
        user_parts.extend(
            [
                "",
                "<<<原题要求开始>>>",
                problem[:5000],
                "<<<原题要求结束>>>",
            ]
        )
    if repair_context.strip():
        user_parts.extend(
            [
                "",
                "<<<上次同类题未通过校验的内容开始>>>",
                repair_context[:14000],
                "<<<上次同类题未通过校验的内容结束>>>",
                "请修复全部问题，只输出完整的 4 段同类题内容，不解释。",
            ]
        )
    return [
        {"role": "system", "content": _read_prompt(PRACTICE_PROMPT_PATH)},
        {"role": "user", "content": "\n".join(user_parts)},
    ]


def diagnose_practice(
    code: str,
    compiler_error: str,
    problem: str,
    diagnosis_text: str,
    previous_practice: str,
    repair_context: str = "",
    timeout: int = 180,
) -> str:
    content = _chat_completion(
        _build_practice_messages(
            code.strip(),
            compiler_error.strip(),
            problem.strip(),
            diagnosis_text.strip(),
            previous_practice.strip(),
            repair_context.strip(),
        ),
        max_tokens=2600,
        timeout=timeout,
    )
    return content.strip()


def verify_practice_category(
    category: str,
    knowledge: str,
    practice: dict[str, str],
    original_diagnosis: str = "",
    timeout: int = 120,
) -> str:
    user_content = f"""目标错因：{category.strip()}
目标知识点：{knowledge.strip() or "未指定"}

同类题情景：
<<<
{str(practice.get("同类题情景") or "").strip()}
>>>

同类题错误代码：
<<<
{str(practice.get("同类题代码") or "").strip()}
>>>

同类题答案：
<<<
{str(practice.get("同类题答案") or "").strip()}
>>>

同类题正确代码：
<<<
{str(practice.get("同类题正确代码") or "").strip()}
>>>

原题诊断摘要：
<<<
{original_diagnosis[:5000].strip()}
>>>

请判断这道同类题是否准确对应目标错因，并严格按两段格式输出。"""
    return _chat_completion(
        [
            {
                "role": "system",
                "content": _read_prompt(PRACTICE_VERIFY_PROMPT_PATH),
            },
            {"role": "user", "content": user_content},
        ],
        max_tokens=500,
        timeout=timeout,
    )
