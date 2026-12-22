# 期末 benchmark 结果

同一套 100 题、同一份数据、同一个连续评分器。

| 方法 | 平均分 | 中位数 | 总 token | 平均 token/题 | 平均耗时/题 | 估算成本(USD) | 错误数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| code_deepseek | 78.43 | 93.56 | 1471344 | 14713.4 | 26.4s | 0.5579 | 0 |
| code_glm | 42.94 | 35.0 | 1076828 | 10768.3 | 0.0s | 0.0754 | 28 |
| direct_deepseek | 56.74 | 58.64 | 110529 | 1105.3 | 3.3s | 0.0651 | 0 |
| oracle | 100.0 | 100.0 | 0 | 0.0 | 0.0s | 0.0 | 0 |
| ours_deepseek | 88.24 | 100.0 | 3863912 | 38639.1 | 7.5s | 1.1353 | 0 |

## 分类得分

| 类别 | code_deepseek | code_glm | direct_deepseek | oracle | ours_deepseek |
|---|---:|---:|---:|---:|---:|
| DID | 75.67 | 43.08 | 78.69 | 100.0 | 82.5 |
| IV | 70.7 | 54.97 | 69.35 | 100.0 | 81.0 |
| OLS | 96.0 | 66.29 | 50.03 | 100.0 | 93.75 |
| RDD | 82.1 | 27.94 | 43.05 | 100.0 | 88.5 |
| 事件研究 | 28.79 | 22.64 | 77.19 | 100.0 | 91.53 |
| 数据处理 | 96.0 | 35.5 | 56.5 | 100.0 | 92.5 |
| 研究设计 | 78.37 | 20.4 | 47.08 | 100.0 | 87.75 |
| 解释 | 97.03 | 56.41 | 44.76 | 100.0 | 93.1 |
| 诊断 | 80.0 | 35.0 | 45.18 | 100.0 | 84.0 |
| 面板 | 79.67 | 67.16 | 55.61 | 100.0 | 87.75 |

## 典型失败案例

### code_deepseek
- `q15`（IV）得分 0.0：答案不完整/数值偏离
- `q21`（事件研究）得分 0.0：答案不完整/数值偏离
- `q22`（事件研究）得分 0.0：答案不完整/数值偏离
- `q23`（事件研究）得分 0.0：答案不完整/数值偏离
- `q24`（事件研究）得分 0.0：答案不完整/数值偏离

### code_glm
- `q18`（DID）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q19`（DID）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q20`（DID）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q21`（事件研究）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>
- `q22`（事件研究）得分 0.0：LLMError: 模型调用失败：URLError：<urlopen error [Errno 8] nodename nor servname provided, or not known>

### direct_deepseek
- `q41`（研究设计）得分 0.0：答案不完整/数值偏离
- `q47`（解释）得分 0.0：答案不完整/数值偏离
- `q76`（RDD）得分 0.0：答案不完整/数值偏离
- `q81`（诊断）得分 0.0：答案不完整/数值偏离
- `q83`（诊断）得分 0.0：答案不完整/数值偏离

### ours_deepseek
- `q76`（RDD）得分 30.0：答案不完整/数值偏离
- `q69`（DID）得分 35.0：答案不完整/数值偏离
- `q13`（IV）得分 50.0：答案不完整/数值偏离
- `q34`（诊断）得分 50.0：答案不完整/数值偏离
- `q41`（研究设计）得分 52.88：答案不完整/数值偏离

