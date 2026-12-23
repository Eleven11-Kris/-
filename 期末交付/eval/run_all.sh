#!/usr/bin/env bash
# 一键复现期末 benchmark：生成数据/题目 → 跑三套系统 → 汇总报告。
#
# Key 读取顺序：
#   1. .env 里显式写的 DEEPSEEK_API_KEY / GLM_API_KEY 优先；
#   2. .env 里的 FIN_LLM_API_KEY（指向 DeepSeek 时）自动转为 DEEPSEEK_API_KEY，
#      并覆盖 shell 里残留的旧 DEEPSEEK_API_KEY（旧 Key 无效会导致 50 题全 0 分）；
#   3. 都没有 GLM Key 时，代码解释器基线自动退回用 DeepSeek。
set -euo pipefail
cd "$(dirname "$0")/.."

# 用项目虚拟环境；不存在时退回系统 python3
if [ -d .venv ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
else
  echo "→ 未找到 .venv，使用系统 python3"
fi

# ---- Key 规整（不打印任何 Key 内容）----
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi

FIN_KEY="${FIN_LLM_API_KEY:-}"
FIN_BASE="${FIN_LLM_BASE_URL:-}"
case "$FIN_BASE" in
  *deepseek*) FIN_IS_DEEPSEEK=1 ;;
  *) FIN_IS_DEEPSEEK=0 ;;
esac

# .env 里没有显式 DEEPSEEK_API_KEY，但 FIN_LLM_API_KEY 指向 DeepSeek：
# 用 FIN 的 Key 覆盖环境里可能残留的旧 DEEPSEEK_API_KEY
if [ -z "${DEEPSEEK_API_KEY:-}" ] || { [ -z "$(grep '^DEEPSEEK_API_KEY=.' .env 2>/dev/null || true)" ] && [ "$FIN_IS_DEEPSEEK" = 1 ]; }; then
  if [ -n "$FIN_KEY" ] && [ "$FIN_IS_DEEPSEEK" = 1 ]; then
    export DEEPSEEK_API_KEY="$FIN_KEY"
  fi
fi

CODE_PROVIDER="glm"
CODE_MODEL="${GLM_MODEL:-glm-4-air}"
if [ -z "${GLM_API_KEY:-}${ZHIPU_API_KEY:-}" ]; then
  echo "→ 未配置 GLM_API_KEY，代码解释器基线退回使用 DeepSeek"
  CODE_PROVIDER="deepseek"
  CODE_MODEL="${DEEPSEEK_MODEL:-deepseek-chat}"
fi

echo "→ 生成数据与 100 题"
python -m benchmark.build_questions

echo "→ 跑自研 harness + 直答基线 + 代码解释器基线"
python -m eval.run_eval --method all --provider deepseek --code-provider "$CODE_PROVIDER" --code-model "$CODE_MODEL"

echo "→ 生成汇总报告"
python -m eval.report

echo "完成：eval/report.md"
