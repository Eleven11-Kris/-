# Harness：让模型通过工具完成实证任务

`harness/` 是期末作业的主体。它不是一个聊天界面，而是一个最小的 Codex 式循环：

```
读题 → 看数据结构 → 选工具 → 执行 → 读诊断 → 调整 → 提交结构化答案
```

## 组成

| 文件 | 作用 |
|---|---|
| `llm.py` | OpenAI 兼容客户端：DeepSeek / GLM / OpenAI；记录 token 与估算成本 |
| `tools.py` | 把 `finmetrics` 包装成 15 个工具：profile、describe、planner、precheck、estimate、iv、did、event_study、rd、merge_preview 等 |
| `agent.py` | 工具调用循环；两种协议：原生 function calling 与 JSON action |
| `cli.py` | 单题 / 批量运行 benchmark |

## 工具清单

| 工具 | 用途 |
|---|---|
| `profile_data` | 行列数、列类型、缺失、重复、面板结构 |
| `describe` | 描述统计、分位数、异常值 |
| `planner` | 推荐模型与前提 |
| `precheck` | 估计前的硬检查 |
| `estimate` | OLS / Pooled / FE / RE |
| `iv` | 2SLS / FE-2SLS + 弱工具 / 过度识别 / DWH |
| `did` | treat × post，四格检查 |
| `event_study` | 逐期系数 + 前置期联合检验 |
| `rd` | sharp RD + 带宽 + 协变量连续性 |
| `complete_rows` | 整行删除后剩多少样本 |
| `duplicate_rows` | 指定列组合的重复数 |
| `count_between` | 断点附近计数（操纵检查） |
| `winsorized_estimate` | 缩尾后的 OLS |
| `merge_preview` | 多表合并的覆盖率与丢失 |
| `submit_answer` | 最终结构化答案 |

## 运行

```bash
# 只校验题目与数据
python -m harness.cli --dry-run --all

# 跑一题
python -m harness.cli --provider deepseek --question q01

# 跑 50 题
python -m harness.cli --provider deepseek --all --out eval/runs/ours_deepseek.jsonl
```

模型 Key 放在项目根目录 `.env`：

```bash
DEEPSEEK_API_KEY=...
GLM_API_KEY=...
```

不要把 Key 写进代码或提交到 GitHub。

## 设计取舍

- **数字必须来自工具。** 系统提示明确禁止模型凭记忆写系数。
- **工具返回紧凑 JSON。** 一次不把整张表塞进上下文；模型按需再查。
- **失败可恢复。** 工具报错返回 `ok=false` 和原因，模型可以改参数重试。
- **最终答案结构化。** `submit_answer` 要求 `values` 的键与题目 `answer_keys` 一致，
  这样三套系统可以用同一套评分器。
- **不做通用聊天。** 这个 harness 只服务 benchmark，越窄越容易验证。
