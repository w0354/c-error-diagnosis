from __future__ import annotations


RULES = [
    (
        "漏分号",
        [
            "expected ';' before",
            "expected ‘;’ before",
            "expected ';' at end",
            "expected ‘;’ at end",
        ],
    ),
    (
        "预处理指令错误",
        [
            "#include expects",
            "invalid preprocessing directive",
            "stray '#'",
            "stray ‘#’",
        ],
    ),
    (
        "指针问题",
        [
            "dereferencing pointer to incomplete type",
            "invalid operands to binary",
            "pointer from integer",
            "assignment makes pointer from integer",
        ],
    ),
    (
        "变量未声明",
        [
            "undeclared",
            "was not declared in this scope",
            "‘.*’ undeclared",
        ],
    ),
    (
        "数组下标越界",
        [
            "array index out of bounds",
        ],
    ),
    (
        "类型不匹配",
        [
            "incompatible types",
            "invalid types",
            "array subscript is not an integer",
            "conversion to non-scalar type",
            "format '%d' expects",
            "format ‘%d’ expects",
        ],
    ),
    (
        "函数返回值与参数",
        [
            "called object",
            "cannot be used as a function",
            "implicit declaration of function",
            "too few arguments",
            "too many arguments",
        ],
    ),
    (
        "括号不配对",
        [
            "expected '}'",
            "expected ‘}’",
            "expected ')' before",
            "expected ‘)’ before",
            "expected declaration or statement at end",
        ],
    ),
]


def classify_compiler_errors(errors: list[str]) -> dict:
    """Return a deterministic candidate category from compiler diagnostics."""
    text = "\n".join(str(error) for error in errors)
    matched = []
    selected = None
    for error in errors:
        line = str(error).lower()
        for category, patterns in RULES:
            hits = [pattern for pattern in patterns if pattern.lower() in line]
            if hits:
                matched.append({"category": category, "patterns": hits})
                if selected is None:
                    selected = category
                break
    return {
        "category": selected,
        "matched": matched,
        "has_compiler_evidence": bool(text.strip()),
        "confidence": (
            "低"
            if len({item["category"] for item in matched}) > 1
            else ("中" if selected else "无")
        ),
    }
