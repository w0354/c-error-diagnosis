# C 语言错因诊断工作台

这是一个面向 C 语言初学者的错因诊断与复习辅助项目。当前公开版本负责：

- 输入出错代码和编译器报错，调用 DeepSeek 完成诊断；
- 代码能编译但不符合题意时，可补充题目、样例和实际输出；
- 解析固定格式的 11 段诊断回答；
- 校验错因类别、知识点和必要字段；
- 展示原题、同类题、正确代码和逐行说明；
- 查看错题记录、待重做题目和错因分布；
- 展示编译检查与运行检查结果。

## 本地运行

```powershell
python -m pip install -r requirements.txt
Copy-Item .streamlit/secrets.example.toml .streamlit/secrets.toml
streamlit run app.py
```

然后将 `.streamlit/secrets.toml` 中的 `DEEPSEEK_API_KEY` 替换为自己的
DeepSeek API Key。该文件已加入 `.gitignore`，不得提交。

## API 配置

默认使用：

- 模型：`deepseek-chat`
- 接口地址：`https://api.deepseek.com`
- 系统提示词：`prompt_v6.txt`

## 数据存储

错题主数据保存在 Supabase 的 `records` 表中。首次建库使用
`supabase_schema.sql`，现有 CSV 数据通过以下命令迁移：

```powershell
python migrate_to_supabase.py
```

本地 `records_v3.csv` 与 `codes` 目录保留为迁移前备份，不再作为网页的
正式数据源。

需要在 `.streamlit/secrets.toml` 中配置：

```toml
SUPABASE_URL = "你的 Supabase Project URL"
SUPABASE_SERVICE_ROLE_KEY = "你的 Secret key"
```

## 质量审计

本地编译审计会读取 Supabase 中的 R004–R010，分别检查原题正确代码、
同类题代码和同类题正确代码，并生成 `quality_audit.csv`：

```powershell
python quality_audit.py
```

脚本优先使用环境变量 `C_COMPILER`，否则尝试系统 `gcc`，再回退到
Dev-C++ 的 MinGW 编译器。逻辑类错误的同类题应能编译但运行结果错误；
若同类题产生额外编译错误，会被标记为不合格。

运行结果审计：

```powershell
python quality_runtime_audit.py
```

该脚本使用 `quality_cases.json` 中的固定输入和预期输出，检查原题正确代码、
同类题正确代码，并确认逻辑类同类题是否产生与正确代码不同的运行结果。

诊断智能体的第一步会调用 `compiler_tool.py`，再由
`compiler_classifier.py` 根据编译器诊断给出候选错因。该候选只作为模型
推理和校验的参考，不会直接覆盖模型结论。

历史错题和重做记录会在诊断完成后自动汇总为“复习提示”，但不会进入
DeepSeek 的错因判断。这样既不需要手工粘贴历史，也避免旧错题覆盖本次
代码和编译器提供的事实。

一键诊断采用完整结果校验：

- 生成完整的 11 段回答；
- 检查格式、错因类别、知识点和编译器/模型一致性；
- 编译“正确代码”“同类题正确代码”，逻辑/运行类错误还要求同类题能够编译；
- 不合格时把具体问题反馈给模型并重新生成，最多自动尝试 3 次；
- 只有最终全部通过才显示完整答案，中间结果不会展示或保存。

`runtime_audit.csv` 会显示在“项目质量”页；记录的详情页也会显示“待修复”
或“通过”的质量状态。质量结果目前以 Git 中的审计文件为准，不修改 Supabase
原始错题记录。

公开部署使用 `packages.txt` 安装 `build-essential`，让 Streamlit Cloud
也能提供 C 编译器检查；本地运行时优先使用系统中可用的 GCC。

网页左侧的“学习者代号”用于数据分组，不是登录密码。现有记录使用
`owner`；新用户输入自己的代号后，只会读取和保存该代号下的记录。

重做历史使用独立的 `redo_attempts` 表。首次启用时，在 Supabase SQL Editor
执行 `supabase_redo_schema.sql`；该表不会修改现有 `records` 错题记录。

## V2 界面预览

公开入口暂时仍是 `app.py`。新版界面在完成验收前通过以下命令本地预览：

```powershell
streamlit run app_v2.py
```

V2 将页面拆分为“一键诊断”“错题库与复习”“项目质量”三个标签页，
诊断、知识分类和保存逻辑继续复用原有模块。

## 当前限制

- API 回答需通过格式与代码编译质检，完整结果合格后才允许保存。
- 题目可以留空；只有无法从代码、报错或运行现象判断是否符合题意时，才会返回“需题目”。
- V2 已使用 Supabase 持久化，公开入口切换前仍应通过 V2 预览版验收。
- 多用户数据隔离和账号权限尚未实现。
- 自动修复最多尝试 3 次，避免模型无限重试和不可控的 API 消耗。

## 记忆对照实验

在 R004–R009 六条真实作业开发样本上进行的开/关对照显示：

| 指标 | 无记忆 | 有记忆 |
|---|---:|---:|
| 主类正确 | 6/6 | 5/6 |
| 知识点正确 | 6/6 | 5/6 |
| 格式校验通过 | 6/6 | 6/6 |
| 平均耗时 | 5.51 秒 | 6.14 秒 |

旧版把历史直接注入诊断上下文时，R006 被从“逻辑错误 / K07”带偏为
“输入输出格式 / K05”。因此当前版本改为“历史只影响复习提示，不影响
主类判断”。这是 6 条开发样本的小规模回归结果，不代表通用准确率。

实验明细见 `reports/memory_ab_report.md` 和 `memory_ab_results.csv`。

## 下一步

1. 完成 V2 公开入口切换。
2. 完成第一位真实用户测试。
3. 用新增真实样本复测“隔离历史后的诊断”是否稳定。
