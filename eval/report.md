# 期末 benchmark 结果

同一套 50 题、同一份数据、同一个连续评分器。

| 方法 | 平均分 | 中位数 | 最低 | 最高 | 总 token | 平均 token | 估算成本(USD) | 错误数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| code_deepseek | 48.43 | 70.0 | 0.0 | 100.0 | 374510 | 7490.2 | 0.162 | 23 |
| code_glm | 7.78 | 0.0 | 0.0 | 72.5 | 178797 | 3575.9 | 0.0 | 25 |
| direct_deepseek | 59.82 | 65.0 | 0.0 | 100.0 | 44529 | 890.6 | 0.0262 | 8 |
| oracle | 100.0 | 100.0 | 100.0 | 100.0 | 0 | 0.0 | 0.0 | 0 |
| ours_deepseek | 73.06 | 100.0 | 0.0 | 100.0 | 2090608 | 41812.2 | 0.645 | 6 |

## 分类得分

| 类别 | code_deepseek | code_glm | direct_deepseek | oracle | ours_deepseek |
|---|---:|---:|---:|---:|---:|
| DID | 34.0 | 3.0 | 62.98 | 100.0 | 93.98 |
| IV | 0.0 | 0.0 | 70.9 | 100.0 | 75.58 |
| OLS | 100.0 | 14.5 | 0.0 | 100.0 | 100.0 |
| RDD | 51.0 | 0.0 | 51.0 | 100.0 | 57.0 |
| 事件研究 | 0.0 | 12.0 | 82.09 | 100.0 | 70.0 |
| 数据处理 | 98.0 | 34.0 | 68.0 | 100.0 | 100.0 |
| 研究设计 | 39.56 | 3.31 | 78.84 | 100.0 | 58.0 |
| 解释 | 60.0 | 0.0 | 78.0 | 100.0 | 26.0 |
| 诊断 | 49.71 | 6.0 | 73.0 | 100.0 | 75.0 |
| 面板 | 52.0 | 5.0 | 33.41 | 100.0 | 75.0 |

## 典型失败案例

### code_deepseek
- `q07`（面板）得分 0.0：超过最大步数仍未提交答案
- `q09`（面板）得分 0.0：超过最大步数仍未提交答案
- `q11`（IV）得分 0.0：超过最大步数仍未提交答案
- `q12`（IV）得分 0.0：超过最大步数仍未提交答案
- `q13`（IV）得分 0.0：超过最大步数仍未提交答案

### code_glm
- `q01`（OLS）得分 0.0：超过最大步数仍未提交答案
- `q03`（OLS）得分 0.0：超过最大步数仍未提交答案
- `q04`（OLS）得分 0.0：答案不完整/数值偏离
- `q05`（OLS）得分 0.0：答案不完整/数值偏离
- `q06`（面板）得分 0.0：超过最大步数仍未提交答案

### direct_deepseek
- `q01`（OLS）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q02`（OLS）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q03`（OLS）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q04`（OLS）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q05`（OLS）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>

### ours_deepseek
- `q09`（面板）得分 0.0：超过最大步数 8，模型仍未提交答案
- `q24`（事件研究）得分 0.0：答案不完整/数值偏离
- `q28`（RDD）得分 0.0：答案不完整/数值偏离
- `q29`（RDD）得分 0.0：超过最大步数 8，模型仍未提交答案
- `q41`（研究设计）得分 0.0：超过最大步数 8，模型仍未提交答案

