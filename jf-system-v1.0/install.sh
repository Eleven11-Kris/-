#!/bin/bash
# JF System v1.0 — 安装脚本
# 将技能注册到 Claude Code，创建 symlink 到 ~/.claude/skills/
set -e

SKILLS_DIR="$(cd "$(dirname "$0")/skills" && pwd)"
CLAUDE_SKILLS="$HOME/.claude/skills"

echo "============================================"
echo "  JF System v1.0 安装"
echo "  商科论文全自动科研流水线"
echo "============================================"
echo ""
echo "技能目录: $SKILLS_DIR"
echo "目标位置: $CLAUDE_SKILLS"
echo ""

# 确保 ~/.claude/skills/ 存在
mkdir -p "$CLAUDE_SKILLS"

# 9 个技能列表
SKILLS=(
  "jf-distill"
  "jf-pipeline"
  "jf-write"
  "jf-integrity"
  "jf-review"
  "jf-revise"
  "jf-research"
  "jf-search"
  "jf-finalize"
)

INSTALLED=0
SKIPPED=0

for skill in "${SKILLS[@]}"; do
  TARGET="$CLAUDE_SKILLS/$skill"
  SOURCE="$SKILLS_DIR/$skill"

  if [ ! -d "$SOURCE" ]; then
    echo "⚠️  $skill: 源目录不存在，跳过 ($SOURCE)"
    continue
  fi

  if [ -L "$TARGET" ]; then
    # 已存在 symlink，检查指向
    CURRENT=$(readlink "$TARGET")
    if [ "$CURRENT" = "$SOURCE" ]; then
      echo "✅ $skill: 已安装"
      ((SKIPPED++)) || true
    else
      echo "⚠️  $skill: 已指向其他位置 ($CURRENT)"
      echo "   如需替换请手动执行: rm $TARGET && ln -sf $SOURCE $TARGET"
      ((SKIPPED++)) || true
    fi
  elif [ -e "$TARGET" ]; then
    echo "⚠️  $skill: 目标位置已存在非symlink文件/目录，跳过"
    ((SKIPPED++)) || true
  else
    ln -sf "$SOURCE" "$TARGET"
    echo "🔗 $skill: 已注册"
    ((INSTALLED++)) || true
  fi
done

echo ""
echo "============================================"
echo "  安装完成: $INSTALLED 新增, $SKIPPED 跳过"
echo "============================================"
echo ""
echo "使用方式:"
echo "  开始新论文          — 启动10阶段流水线"
echo "  jf-write 写引言     — 逐节写作"
echo "  jf-review 审稿      — 5人审稿团"
echo "  开始全量蒸馏         — 用PDF构建知识库（需要先有论文数据）"
echo ""
echo "知识库位置: $(cd "$(dirname "$0")/jf-knowledge" && pwd)"
echo ""

# 验证知识库
KB="$(cd "$(dirname "$0")/jf-knowledge" 2>/dev/null && pwd)"
if [ -f "$KB/index.json" ]; then
  PAPER_COUNT=$(python3 -c "import json; d=json.load(open('$KB/index.json')); print(d.get('paper_count','?'))" 2>/dev/null || echo "?")
  echo "📚 知识库: ${PAPER_COUNT} 篇论文已索引"
else
  echo "📚 知识库: 就绪"
fi
echo ""
echo "✅ JF System v1.0 安装完成！"
