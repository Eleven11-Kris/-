# JF System — 商科论文全自动科研流水线 v1.0

完整的学术论文自动写作系统，覆盖从文献检索到最终定稿的10阶段科研流水线。从零构建，蒸馏 3137 篇 JF 及其他商科顶刊 PDF 论文。

---

## 快速开始

```
# 1. 蒸馏知识库（一次性，必须先做）
jf-distill: 开始全量蒸馏

# 2. 开始一篇新论文
开始新论文
```

---

## 技能清单

| 技能 | 触发方式 | 功能 |
|------|---------|------|
| **jf-distill** | `jf-distill: 开始全量蒸馏` | 3137篇PDF → 结构化知识库 |
| **jf-pipeline** | `开始新论文` / `start new paper` | 流水线主控，10阶段调度 |
| **jf-research** | `文献检索 <topic>` | 多源文献搜索 + 文献综述生成 |
| **jf-search** | `找数据 <need>` | 公开数据源发现与推荐 |
| **jf-write** | `写引言` / `write introduction` | 逐节草稿生成（Results优先） |
| **jf-integrity** | `完整性核查` / `integrity check` | 5阶段质量门控（引用+数据+论断+AI指纹） |
| **jf-review** | `审稿 <paper>` / `review paper` | 5人独立审稿团 + 量化打分 |
| **jf-revise** | `修订 <paper>` / `revise paper` | 苏格拉底式修订教练 |
| **jf-finalize** | `定稿 <paper>` / `finalize paper` | LaTeX + Word + 投稿包 |

---

## 流水线概览

```
Stage 1:   Research       文献检索 + 公开数据发现
Stage 1.5: Data Intake    私有数据接入（本地处理，不外传）
Stage 2:   Outline        论文大纲 + 论证链设计
Stage 3:   Write          逐节草案生成
Stage 4:   Integrity-1    首次完整性核查 [强制门控 ≥70分]
Stage 5:   Review         5人审稿团 + 量化打分
Stage 6:   Revise         苏格拉底式修订
Stage 7:   Re-Review      二轮审稿
Stage 8:   Integrity-2    最终完整性核查 [强制门控 ≥85分]
Stage 9:   Finalize       LaTeX + Word 双格式输出
Stage 10:  Process Summary 过程总结 + 可审计报告
```

---

## 目录结构

```
jf-system/
├── README.md                    # 本文件
├── skills/                      # 9个技能
│   ├── jf-distill/              # 蒸馏管道
│   │   ├── SKILL.md
│   │   └── scripts/
│   │       └── extract_pdfs.py  # Phase 1 PDF提取脚本
│   ├── jf-pipeline/             # 流水线主控
│   ├── jf-write/                # 写作引擎
│   ├── jf-integrity/            # 完整性核查
│   ├── jf-review/               # 审稿团
│   ├── jf-revise/               # 修订教练
│   ├── jf-research/             # 文献检索
│   ├── jf-search/               # 数据发现
│   └── jf-finalize/             # 排版输出
├── jf-knowledge/                # 蒸馏知识库（共享只读层）
│   ├── index.json
│   ├── sentence-templates/
│   ├── paragraph-patterns/
│   ├── phrase-bank/
│   ├── journal-styles/
│   ├── statistical-language/
│   └── review-standards/
└── distill-output/              # 蒸馏中间产物
    ├── parsed/                  # Phase 1: 3124篇已解析
    ├── structured/              # Phase 2: 结构化标注
    ├── patterns/                # Phase 3-4: 模式提取
    └── compiled/                # Phase 5: 编译为知识库
```

---

## 当前进度

| 阶段 | 状态 | 说明 |
|------|------|------|
| 技能系统架构 | ✅ 完成 | 9个技能 SKILL.md 全部就绪 |
| 技能注册 | ✅ 完成 | 已注册到 ~/.claude/skills/ |
| jf-distill Phase 1 | ✅ 完成 | 3124/3137 篇 PDF 成功解析 |
| jf-distill Phase 2 | ⏳ 待进行 | 结构化标注与打标签 |
| jf-distill Phase 3-4 | ⏳ 待进行 | 模式提取 |
| jf-distill Phase 5 | ⏳ 待进行 | 知识编译 |
| jf-knowledge | ⏳ 待填充 | 知识库目录已建，内容待蒸馏 |

---

## 数据来源

- 3137 篇 PDF 论文（2002-2026）
- 存储位置：`~/Desktop/论文文献/`
- 主要期刊：Journal of Finance（主体），少量 JES 等
- 格式：按年分 25 个文件夹，总大小 1.8GB

---

## 技术栈

- **PDF 解析**: pymupdf (fitz)
- **语言模型**: Claude (via Claude Code agents)
- **文献验证**: CrossRef API, Google Scholar, Semantic Scholar
- **排版**: LaTeX (pdflatex) + Pandoc (Word导出)
- **数据格式**: Markdown（写作）, JSON（知识库）, CSV（统计）

---

## 版本

v1.0 — 第一代，后续迭代优化
