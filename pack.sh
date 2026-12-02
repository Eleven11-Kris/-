#!/usr/bin/env bash
# 把工作区同步到源码包目录。只同步代码与文档，不带任何个人数据。
#
# 用法：
#   bash pack.sh                 同步到 ~/Desktop/金融计量导师Agent_源码包
#   bash pack.sh /tmp/pkg_verify 同步到别处（用于验证包能不能独立跑）
#
# --delete-excluded 让目标目录和源目录严格一致：被排除的路径在包里会被清掉，
# 所以不会出现「包里还留着一份旧的上传数据」这种情况。
set -euo pipefail
cd "$(dirname "$0")"

DEST=${1:-"$HOME/Desktop/金融计量导师Agent_源码包"}
mkdir -p "$DEST"

rsync -a --delete-excluded \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.DS_Store' \
  --exclude '.pytest_cache/' \
  --exclude '_scratch/' \
  --exclude '.workbuddy-ai/' \
  --exclude '.env' \
  --exclude 'data/uploads/' \
  --exclude 'data/runs/' \
  --exclude 'data/papers/' \
  --exclude 'data/materials/' \
  --exclude 'data/lineage/' \
  --exclude 'data/tutor.json*' \
  --exclude 'data/*.db*' \
  --exclude 'data/*.bak' \
  ./ "$DEST/"

# rsync 的 --exclude 对「整个目录」是直接跳过、不进去的，
# 所以目标里已存在的 data/uploads、.pytest_cache 不会被 --delete-excluded 清掉，这里显式删。
# 另外清掉传输中断留下的临时文件（.文件名.XXXXXX）。
if [ -n "$DEST" ] && [ -d "$DEST" ]; then
  # _scratch 也要清：在包里跑过验证脚本（pytest --basetemp、CDP 截图）会留下临时目录，
  # rsync 的 --exclude 不会回头删它们
  for d in data/uploads data/runs data/papers data/materials data/lineage .pytest_cache _scratch; do
    rm -rf "$DEST/$d"
  done
  rm -f "$DEST"/data/tutor.json* "$DEST"/data/*.db* "$DEST"/data/*.bak
  # 隐藏文件只该有这三个，其余都是 rsync 中断留下的临时文件
  find "$DEST" -type f -name '.*' ! -name '.env.example' ! -name '.gitignore' ! -name '.dockerignore' -delete
fi

echo "→ 已同步到 $DEST"
echo "  文件数: $(find "$DEST" -type f | wc -l | tr -d ' ')"
echo "  体积:   $(du -sh "$DEST" | cut -f1)"
