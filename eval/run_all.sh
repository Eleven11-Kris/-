#!/usr/bin/env bash
# 一键复现期末 benchmark：生成数据/题目 → 跑三套系统 → 汇总报告。
# 运行前请在项目根目录 .env 配置 DEEPSEEK_API_KEY 与 GLM_API_KEY。
set -euo pipefail
cd "$(dirname "$0")/.."

echo "→ 生成数据与 50 题"
python -m benchmark.build_questions

echo "→ 跑自研 harness + DeepSeek 直答 + GLM 代码解释器"
python -m eval.run_eval --method all

echo "→ 生成汇总报告"
python -m eval.report

echo "完成：eval/report.md"
