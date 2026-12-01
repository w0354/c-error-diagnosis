from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


COMPILER_CANDIDATES = [
    r"D:\Program Files (x86)\Dev-Cpp\MinGW64\bin\gcc.exe",
    r"C:\Program Files (x86)\Dev-Cpp\MinGW64\bin\gcc.exe",
]


def find_compiler() -> str | None:
    configured = os.environ.get("C_COMPILER", "").strip()
    if configured and Path(configured).exists():
        return configured

    discovered = shutil.which("gcc") or shutil.which("gcc.exe")
    if discovered:
        return discovered

    for candidate in COMPILER_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def check_c(code: str, timeout: int = 15) -> dict:
    """Run a syntax-only compiler check without executing student code."""
    compiler = find_compiler()
    if compiler is None:
        return {
            "available": False,
            "success": False,
            "status": "编译器不可用",
            "compiler": None,
            "errors": [],
            "stderr": "",
        }

    code = str(code or "").strip()
    if not code:
        return {
            "available": True,
            "success": False,
            "status": "没有代码",
            "compiler": compiler,
            "errors": ["没有可检查的代码"],
            "stderr": "",
        }

    with tempfile.TemporaryDirectory(prefix="c-diagnosis-compiler-") as temp:
        source_path = Path(temp) / "student_code.c"
        source_path.write_text(code, encoding="utf-8")
        try:
            result = subprocess.run(
                [
                    compiler,
                    "-fsyntax-only",
                    "-std=c99",
                    "-Wall",
                    "-Wextra",
                    str(source_path),
                ],
                capture_output=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {
                "available": True,
                "success": False,
                "status": "检查超时",
                "compiler": compiler,
                "errors": ["编译器检查超时"],
                "stderr": "",
            }

    stderr = result.stderr.decode("utf-8", errors="replace")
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
    return {
        "available": True,
        "success": result.returncode == 0,
        "status": "通过" if result.returncode == 0 else "失败",
        "compiler": compiler,
        "errors": errors,
        "warnings": warnings,
        "stderr": stderr,
    }
