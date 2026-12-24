from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from compiler_tool import find_compiler


DEFAULT_COMPILE_TIMEOUT = 10
DEFAULT_RUN_TIMEOUT = 3
DEFAULT_OUTPUT_LIMIT = 4000
INPUT_DEMO_SAMPLE = {
    "id": "DEMO_INPUT_SUM",
    "title": "读取两个整数并输出它们的和",
    "description": "带真实 stdin 输入的受控运行验证样本，不属于模板库。",
    "input_text": "3 5\n",
    "expected_output": "8",
    "correct_code": (
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "    int a, b;\n"
        "    scanf(\"%d %d\", &a, &b);\n"
        "    printf(\"%d\\n\", a + b);\n"
        "    return 0;\n"
        "}"
    ),
    "wrong_code": (
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "    int a, b;\n"
        "    scanf(\"%d %d\", &a, &b);\n"
        "    printf(\"%d\\n\", a - b);\n"
        "    return 0;\n"
        "}"
    ),
}


def _isolated_env(workdir: Path) -> dict[str, str]:
    """Keep only process/system variables needed to run the toolchain."""
    env: dict[str, str] = {}
    for key in (
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
    ):
        value = os.environ.get(key)
        if value:
            env[key] = value
    env.update(
        {
            "TEMP": str(workdir),
            "TMP": str(workdir),
            "TMPDIR": str(workdir),
            "LANG": "C",
            "LC_ALL": "C",
        }
    )
    return env


def _truncate_text(value: Any, limit: int) -> tuple[str, bool]:
    text = str(value or "")
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def _normalize_output(value: Any) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\s+", " ", text).strip()


def _read_limited(
    pipe: Any,
    limit: int,
    holder: dict[str, tuple[bytes, bool]],
    key: str,
) -> None:
    collected = bytearray()
    truncated = False
    try:
        while True:
            chunk = pipe.read(4096)
            if not chunk:
                break
            remaining = limit - len(collected)
            if remaining > 0:
                collected.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    truncated = True
            else:
                truncated = True
    except Exception:
        pass
    finally:
        try:
            pipe.close()
        except Exception:
            pass
    holder[key] = (bytes(collected), truncated)


def _run_bounded(
    command: list[str],
    *,
    workdir: Path,
    env: dict[str, str],
    input_text: str,
    timeout: int,
    output_limit: int,
) -> dict[str, Any]:
    process = subprocess.Popen(
        command,
        cwd=str(workdir),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    holder: dict[str, tuple[bytes, bool]] = {}
    readers = [
        threading.Thread(
            target=_read_limited,
            args=(process.stdout, output_limit, holder, "stdout"),
            daemon=True,
        ),
        threading.Thread(
            target=_read_limited,
            args=(process.stderr, output_limit, holder, "stderr"),
            daemon=True,
        ),
    ]
    for reader in readers:
        reader.start()

    timed_out = False
    try:
        payload = str(input_text or "").encode("utf-8")
        if process.stdin is not None:
            if payload:
                process.stdin.write(payload)
            process.stdin.close()
    except (BrokenPipeError, OSError):
        pass

    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        try:
            returncode = process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            returncode = None

    for reader in readers:
        reader.join(timeout=2)
    stdout_bytes, stdout_truncated = holder.get(
        "stdout",
        (b"", False),
    )
    stderr_bytes, stderr_truncated = holder.get(
        "stderr",
        (b"", False),
    )
    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")
    if len(stdout) > output_limit:
        stdout = stdout[:output_limit]
        stdout_truncated = True
    if len(stderr) > output_limit:
        stderr = stderr[:output_limit]
        stderr_truncated = True
    return {
        "returncode": returncode,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
    }


def _compile_errors(stderr: str) -> tuple[list[str], list[str]]:
    errors = [
        line
        for line in stderr.splitlines()
        if "error:" in line.lower() or "fatal error:" in line.lower()
    ]
    warnings = [
        line
        for line in stderr.splitlines()
        if "warning:" in line.lower()
    ]
    return errors, warnings


def run_c(
    code: str,
    *,
    input_text: str = "",
    expected_output: str | None = None,
    compile_timeout: int = DEFAULT_COMPILE_TIMEOUT,
    run_timeout: int = DEFAULT_RUN_TIMEOUT,
    output_limit: int = DEFAULT_OUTPUT_LIMIT,
) -> dict[str, Any]:
    """Compile and run C code in a temporary directory with strict limits.

    No API/environment secrets are passed to the child process. Output is
    truncated while it is being read so a noisy program cannot grow memory.
    """
    code = str(code or "").strip()
    output_limit = max(256, int(output_limit))
    result: dict[str, Any] = {
        "available": True,
        "compiler": "",
        "compile": {
            "status": "未执行",
            "success": False,
            "returncode": None,
            "errors": [],
            "warnings": [],
            "stderr": "",
            "stderr_truncated": False,
        },
        "run": {
            "status": "未运行",
            "attempted": False,
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "timed_out": False,
            "stdout_truncated": False,
            "stderr_truncated": False,
        },
        "output_check": {
            "applicable": expected_output is not None,
            "status": (
                "无预期输出，仅稳定性检查"
                if expected_output is None
                else "未比对：尚未成功运行"
            ),
            "expected": "",
            "actual": "",
            "matched": None,
        },
        "limits": {
            "compile_timeout": int(compile_timeout),
            "run_timeout": int(run_timeout),
            "output_limit": output_limit,
        },
    }
    compiler = find_compiler()
    if not compiler:
        result["available"] = False
        result["compile"]["status"] = "编译器不可用"
        return result
    result["compiler"] = compiler
    if not code:
        result["compile"]["status"] = "没有代码"
        result["compile"]["errors"] = ["没有可验证的代码"]
        return result
    if expected_output is not None:
        expected_text, expected_truncated = _truncate_text(
            expected_output,
            output_limit,
        )
        result["output_check"]["expected"] = expected_text
        result["output_check"]["expected_truncated"] = expected_truncated

    with tempfile.TemporaryDirectory(prefix="c-diagnosis-runtime-") as temp:
        workdir = Path(temp)
        source = workdir / "student_code.c"
        executable = workdir / (
            "student_program.exe" if os.name == "nt" else "student_program"
        )
        source.write_text(code, encoding="utf-8")
        env = _isolated_env(workdir)
        command = [
            compiler,
            "-std=c99",
            "-Wall",
            "-Wextra",
            str(source),
            "-o",
            str(executable),
        ]
        if os.name != "nt":
            command.append("-lm")
        try:
            compiled = subprocess.run(
                command,
                cwd=str(workdir),
                env=env,
                capture_output=True,
                timeout=max(1, int(compile_timeout)),
            )
        except subprocess.TimeoutExpired:
            result["compile"]["status"] = "编译超时"
            result["compile"]["errors"] = ["编译超时"]
            if expected_output is not None:
                result["output_check"]["status"] = "未比对：编译超时"
            return result
        except OSError as exc:
            result["compile"]["status"] = "编译失败"
            result["compile"]["errors"] = [f"无法启动编译器：{exc}"]
            if expected_output is not None:
                result["output_check"]["status"] = "未比对：编译失败"
            return result

        stderr = compiled.stderr.decode("utf-8", errors="replace")
        errors, warnings = _compile_errors(stderr)
        result["compile"].update(
            {
                "returncode": compiled.returncode,
                "success": compiled.returncode == 0,
                "status": "编译通过" if compiled.returncode == 0 else "编译失败",
                "errors": errors,
                "warnings": warnings,
                "stderr": _truncate_text(stderr, output_limit)[0],
                "stderr_truncated": len(stderr) > output_limit,
            }
        )
        if compiled.returncode != 0:
            if expected_output is not None:
                result["output_check"]["status"] = "未比对：编译失败"
            return result
        if not executable.exists():
            result["run"]["status"] = "运行异常"
            result["run"]["stderr"] = "编译器没有生成可执行文件"
            return result

        result["run"]["attempted"] = True
        try:
            completed = _run_bounded(
                [str(executable)],
                workdir=workdir,
                env=env,
                input_text=input_text,
                timeout=max(1, int(run_timeout)),
                output_limit=output_limit,
            )
        except OSError as exc:
            result["run"]["status"] = "运行异常"
            result["run"]["stderr"] = f"无法启动程序：{exc}"
            return result

        result["run"].update(completed)
        if completed["timed_out"]:
            result["run"]["status"] = "运行超时"
        elif completed["returncode"] == 0:
            result["run"]["status"] = "运行正常"
        else:
            result["run"]["status"] = "运行异常"

        actual = result["run"]["stdout"]
        result["output_check"]["actual"] = actual
        if expected_output is None:
            result["output_check"].update(
                {
                    "applicable": False,
                    "status": "无预期输出，仅稳定性检查",
                    "matched": None,
                }
            )
        elif result["run"]["status"] != "运行正常":
            result["output_check"].update(
                {
                    "applicable": True,
                    "status": "未比对：运行未正常结束",
                    "matched": False,
                }
            )
        else:
            matched = _normalize_output(actual) == _normalize_output(
                expected_output
            )
            result["output_check"].update(
                {
                    "applicable": True,
                    "status": "输出符合预期" if matched else "输出不符合预期",
                    "matched": matched,
                }
            )
    return result


def runtime_summary_lines(result: dict[str, Any] | None) -> list[str]:
    """Human-readable status lines for a runtime result."""
    if not result:
        return []
    compile_result = result.get("compile") or {}
    run_result = result.get("run") or {}
    output_result = result.get("output_check") or {}
    lines = [
        "编译：" + str(compile_result.get("status") or "未执行"),
        "运行：" + str(run_result.get("status") or "未运行"),
    ]
    applicable = bool(output_result.get("applicable"))
    matched = output_result.get("matched")
    if applicable and matched is True:
        lines.append("输出：输出符合预期")
    elif applicable and matched is False:
        lines.append("输出：" + str(output_result.get("status") or "输出不符合预期"))
    elif applicable:
        lines.append(
            "输出：未比对（" + str(output_result.get("status") or "未成功运行") + "）"
        )
    else:
        lines.append("输出：无预期输出，仅稳定性检查")
    if (
        run_result.get("stdout_truncated")
        or run_result.get("stderr_truncated")
    ):
        lines.append("输出已按上限截断")
    return lines


def run_runtime_demo_sample() -> dict[str, Any]:
    """Run the independent stdin/output comparison demo sample."""
    sample = INPUT_DEMO_SAMPLE
    return {
        "sample": sample,
        "correct": run_c(
            sample["correct_code"],
            input_text=sample["input_text"],
            expected_output=sample["expected_output"],
        ),
        "wrong": run_c(
            sample["wrong_code"],
            input_text=sample["input_text"],
            expected_output=sample["expected_output"],
        ),
    }
