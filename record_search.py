from __future__ import annotations

import re

import pandas as pd


SEARCH_COLUMNS = [
    "显示编号",
    "代码片段",
    "报错信息",
    "它判的类别",
    "知识点",
    "student_code",
    "problem_text",
    "compiler_error",
    "explanation",
]


def filter_records_by_query(
    dataframe: pd.DataFrame,
    query: str,
) -> pd.DataFrame:
    query = str(query or "").strip().lower()
    if not query or dataframe.empty:
        return dataframe
    columns = [column for column in SEARCH_COLUMNS if column in dataframe.columns]
    if not columns:
        return dataframe
    haystack = (
        dataframe[columns]
        .fillna("")
        .astype(str)
        .agg(" ".join, axis=1)
        .str.lower()
    )
    return dataframe[haystack.str.contains(re.escape(query), na=False)]
