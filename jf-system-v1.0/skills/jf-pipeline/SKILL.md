# jf-pipeline — 学术论文全自动流水线主控 v1.0

The master orchestrator for the 10-stage academic paper writing pipeline. Coordinates all jf-system skills, manages stage transitions and quality gates, and maintains project state.

---

## Trigger Keywords

**中文:** 开始新论文, 新论文, 写论文, 论文流水线, 开始写作, pipeline
**English:** start paper, new paper, write paper, paper pipeline, begin writing

---

## Architecture

```
jf-pipeline (主控)
    │
    ├── Stage 1:   jf-research    → 文献检索 + 公开数据发现
    ├── Stage 1.5: (内置)          → 私有数据接入
    ├── Stage 2:   (内置)          → 大纲设计 + 论证链
    ├── Stage 3:   jf-write       → 逐节草案生成
    ├── Stage 4:   jf-integrity   → 首次完整性核查 [门控]
    ├── Stage 5:   jf-review      → 5人审稿团
    ├── Stage 6:   jf-revise      → 苏格拉底式修订
    ├── Stage 7:   jf-review      → 二轮审稿
    ├── Stage 8:   jf-integrity   → 最终完整性核查 [门控]
    ├── Stage 9:   jf-finalize    → LaTeX + Word 输出
    └── Stage 10:  (内置)          → 过程总结 + 审计报告
```

---

## Execution Flow

### On Trigger: "开始一篇新论文"

#### Step 0: Project Initialization

Ask the user (one question at a time):

1. **论文标题** (可暂定): What is the working title?
2. **目标期刊**: JF / JFE / RFS / JAR / JAE / AER / JPE / QJE / Econometrica / Other
3. **论文类型**: 实证(Empirical) / 理论(Theory) / 综述(Review) / 案例(Case Study)
4. **工作语言**: 中文大纲→英文论文 / 全程英文
5. **数据情况**: 手头已有数据 / 还在找数据 / 两者都有

Then:
- Generate a project slug from the title
- Create `paper-<slug>/` directory structure
- Write `manifest.json` with all metadata
- Display pipeline overview and next step

#### Project Directory Structure:
```
paper-<slug>/
├── manifest.json               # Project state and metadata
├── data/                       # 🔒 Private data (local only)
│   ├── data-description.md
│   ├── summary-stats.txt
│   ├── regressions/
│   └── figures/
├── research/
│   ├── literature-review.md
│   ├── key-papers.md
│   └── data-sources.md
├── outline/
│   └── paper-outline.md
├── drafts/
│   ├── v1-abstract.md
│   ├── v1-introduction.md
│   ├── v1-literature.md
│   ├── v1-data-methodology.md
│   ├── v1-results.md
│   ├── v1-robustness.md
│   ├── v1-mechanism.md
│   └── v1-conclusion.md
├── integrity-reports/
│   ├── integrity-1-report.json
│   └── integrity-2-report.json
├── review-reports/
│   ├── round-1/
│   │   ├── editor-in-chief.md
│   │   ├── methodologist.md
│   │   ├── domain-reviewer.md
│   │   ├── cross-discipline.md
│   │   ├── devils-advocate.md
│   │   └── synthesis-decision.json
│   └── round-2/
├── revision-log.md
├── final/
│   ├── paper.tex
│   ├── paper.docx
│   ├── references.bib
│   └── submission-package/
└── process-summary.md
```

### manifest.json Schema:
```json
{
  "project_slug": "repo-over-financial-crisis",
  "title": "Repo over the Financial Crisis",
  "target_journal": "JF",
  "paper_type": "empirical",
  "language_mode": "cn-to-en",
  "current_stage": 1,
  "stages_completed": [],
  "created_at": "2026-07-06T10:00:00",
  "updated_at": "2026-07-06T10:00:00",
  "quality_gates": {
    "integrity_1": {"passed": false, "score": null},
    "integrity_2": {"passed": false, "score": null},
    "review_1_decision": null,
    "review_2_decision": null
  },
  "stats": {
    "total_tokens_used": 0,
    "total_agent_calls": 0,
    "human_interventions": 0
  }
}
```

---

## Stage-by-Stage Implementation

### Stage 0: Project Init (built-in)
- Create directory structure
- Write manifest.json
- Display: "📁 项目已创建: paper-<slug>/"
- Prompt: "准备好了吗？让我们进入 Stage 1：文献检索。"

### Stage 1: Research (→ jf-research skill)
- Invoke `jf-research` with the user's research topic
- Output: `research/literature-review.md` + `research/key-papers.md`
- Also invoke `jf-search` if user needs data source suggestions
- Output: `research/data-sources.md`
- **Gate**: Show literature review summary to user → confirm scope → advance

### Stage 1.5: Data Intake (built-in)
- Ask user to provide private data:
  - Data description (natural language)
  - Summary statistics (paste output)
  - Regression results (paste or link files)
  - Figures (link files)
- Save all to `data/` directory
- Write `data/data-description.md`
- **Gate**: User confirms all data is loaded → advance

### Stage 2: Outline (built-in)
- Read `manifest.json` + `research/` + `data/`
- Load `jf-knowledge/section-conventions/` for target journal
- Design paper outline:
  - Section structure
  - Key argument chain
  - What each section needs to accomplish
- Output: `outline/paper-outline.md`
- **Gate**: User reviews and approves outline → advance

### Stage 3: Write (→ jf-write skill)
- For each section, invoke `jf-write` with:
  - Section name
  - Outline for that section
  - Private data/results
  - Target journal conventions
  - Knowledge base references
- Writing order: Results → Data & Methodology → Literature → Robustness → Mechanism → Introduction → Abstract → Conclusion
- Output: `drafts/v1-*.md`
- Tracking: update manifest.json with writing progress
- **Auto-advance** to Stage 4

### Stage 4: Integrity-1 (→ jf-integrity skill)
- Invoke `jf-integrity` on all draft files
- Run Phase A-E checks
- Output: `integrity-reports/integrity-1-report.json`
- **Gate logic**:
  - Score ≥ 85 → advance to Stage 5
  - Score 70-84 → advance with warnings logged
  - Score < 70 → return to Stage 3 with fix list

### Stage 5: Review Round 1 (→ jf-review skill)
- Invoke `jf-review` with 5 reviewers in parallel
- Output: `review-reports/round-1/` (5 files + synthesis)
- **Gate**: Display synthesis + decision to user → advance to Stage 6

### Stage 6: Revise (→ jf-revise skill)
- Invoke `jf-revise` with review reports and current drafts
- Socratic dialogue: one comment at a time
- Output: updated `drafts/v2-*.md` + `revision-log.md`
- **Auto-advance** to Stage 7

### Stage 7: Re-Review (→ jf-review skill)
- Invoke `jf-review` on revised drafts
- Focus: verify that all critical/major issues are resolved
- Output: `review-reports/round-2/`
- **Gate logic**:
  - Score ≥ 80 OR score improved → advance to Stage 8
  - Score < 80 AND not improved → return to Stage 6 (max 2 more rounds)

### Stage 8: Integrity-2 (→ jf-integrity skill)
- Final integrity check on final drafts
- Particularly verify: all references, all numbers, all claims
- Output: `integrity-reports/integrity-2-report.json`
- **Gate logic**: Score ≥ 85 → advance to Stage 9

### Stage 9: Finalize (→ jf-finalize skill)
- Invoke `jf-finalize` to produce:
  - LaTeX file with journal template
  - Compiled PDF
  - Word document
  - Cover letter draft
  - Submission package
- **Gate**: User reviews final outputs → advance to Stage 10

### Stage 10: Process Summary (built-in)
- Generate `process-summary.md`:
  - Pipeline execution summary
  - Token usage and cost breakdown
  - Quality gate results
  - Human intervention log
  - AI usage disclosure (for journal submission)
- Display final summary to user

---

## Stage State Machine

```
INIT → Stage 0 → Stage 1 → Stage 1.5 → Stage 2 → Stage 3
                                                       │
                                            ┌──────────┴──────────┐
                                            ▼                      ▼ (retry)
                                         Stage 4 ──(fail)──→ Stage 3
                                            │ (pass)
                                            ▼
                                         Stage 5
                                            │
                                            ▼
                                         Stage 6
                                            │
                                            ▼
                                         Stage 7
                                            │
                                    ┌───────┴───────┐
                                    ▼ (fail)        ▼ (pass)
                                 Stage 6         Stage 8
                                                    │
                                    ┌───────┐───────┘
                                    ▼ (fail)▼ (pass)
                                 Stage 3  Stage 9
                                            │
                                            ▼
                                         Stage 10 → DONE
```

---

## Commands

```
# Start
开始新论文 / start new paper

# Resume
继续论文 <project-slug> / resume paper <project-slug>

# Status
论文状态 / paper status

# Jump to stage
跳到第N阶段 / jump to stage N

# List projects
论文列表 / list papers

# Cancel
取消论文 <project-slug> / cancel paper <project-slug>
```

---

## Quality Standards

1. **No skipping integrity gates.** Stage 4 and Stage 8 are mandatory.
2. **User approves all major decisions.** Outline, literature scope, data sources, revision decisions.
3. **All state changes logged.** manifest.json is the source of truth.
4. **No data fabrication.** The pipeline uses `[NEEDS: ...]` placeholders when information is missing.
5. **Transparent AI usage.** Stage 10 generates full disclosure for journal submission requirements.

---

## Dependencies

- `jf-knowledge/` — shared knowledge base (must be populated by jf-distill first)
- `jf-research` — literature search
- `jf-search` — data source discovery
- `jf-write` — draft generation
- `jf-integrity` — quality verification
- `jf-review` — reviewer simulation
- `jf-revise` — revision coaching
- `jf-finalize` — output formatting
