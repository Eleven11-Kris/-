#!/usr/bin/env bash
# 一键启动。首次运行会自动安装依赖并生成示例数据。
set -euo pipefail
cd "$(dirname "$0")"

PY=${PYTHON:-python3}
PORT=${PORT:-8000}

if [ ! -d ".venv" ]; then
  echo "→ 创建虚拟环境"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# 用真实导入检查代替「装过一次就不再装」的标记文件。
# 之前用 .venv/.deps_ok 做标记，结果 requirements.txt 新增的依赖永远不会被安装，
# 表现是启动即崩（ModuleNotFoundError），而且看不出是依赖问题。
if ! python - <<'PY' 2>/dev/null
import importlib, sys
need = ["fastapi", "uvicorn", "pandas", "numpy", "scipy", "statsmodels",
        "linearmodels", "openpyxl", "docx", "multipart"]
missing = []
for m in need:
    try:
        importlib.import_module(m)
    except ModuleNotFoundError:
        missing.append(m)
sys.exit(1 if missing else 0)
PY
then
  echo "→ 安装/补齐依赖"
  pip install -q --upgrade pip
  pip install -q -r requirements.txt
fi

if [ -f ".env" ]; then
  echo "→ 读取 .env"
  set -a; . ./.env; set +a
fi

echo "→ 生成示例数据"
python -c "from finmetrics.sampledata import ensure_samples; ensure_samples()"

echo ""
echo "  金融计量导师 Agent"
echo "  打开 http://127.0.0.1:${PORT}"
echo "  未配置 FIN_LLM_API_KEY 时为离线教学模式（功能完整）"
echo ""

exec python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
