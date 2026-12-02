# jf-distill — JF Paper Distillation Pipeline v1.0

Distills 3137+ academic finance/accounting/economics PDF papers into a structured, queryable knowledge base that powers all other jf-system skills.

---

## Architecture

```
3137 PDFs
   │
   ├── Phase 1: PDF Text Extraction (Python batch, pymupdf)
   │   └── Output: distill-output/parsed/{paper_id}/
   │       ├── full.txt, meta.json, sections.json, tables.json, bib.json
   │
   ├── Phase 2: Structured Parsing (Agent batches, ~100 papers/batch)
   │   └── Output: distill-output/structured/{paper_id}.json
   │       (domain tags, method tags, journal, year, section map, key claims)
   │
   ├── Phase 3: Statistical Pattern Extraction (Python)
   │   └── Output: distill-output/patterns/statistical/
   │       (sentence distributions, collocation frequencies, connector density, etc.)
   │
   ├── Phase 4: Semantic Pattern Extraction (Agent per pattern category)
   │   └── Output: distill-output/patterns/semantic/
   │       (rhetorical patterns, paragraph structures, argument chains)
   │
   └── Phase 5: Knowledge Compilation
       └── Output: jf-knowledge/ (final queryable knowledge base)
```

---

## Phase 1: PDF Text Extraction

### Script: `scripts/extract_pdfs.py`

Batch process all PDFs using pymupdf (fitz):

```python
# Key operations per PDF:
# 1. Extract full text via fitz.open(pdf).pages
# 2. Extract metadata (title, author from first page heuristics)
# 3. Section splitting via regex on common finance paper section headers
# 4. Table detection via font-size heuristics + tabular text patterns
# 5. Bibliography extraction via "REFERENCES" section boundary

# Output per paper:
# distill-output/parsed/{paper_id}/
#   full.txt       — complete extracted text
#   meta.json      — {title, authors, year, journal, doi, volume, issue, pages}
#   sections.json  — {section_name: text_content, ...}
#   tables.json    — [{table_id, caption, raw_text, page_num}, ...]
#   bib.json       — [{author, title, year, journal}, ...]
```

### Execution:
```bash
python3 scripts/extract_pdfs.py \
  --input ~/Desktop/论文文献/ \
  --output distill-output/parsed/ \
  --workers 8
```

### Expected output: 3137 parsed paper directories

---

## Phase 2: Structured Parsing (Agent-based)

### Process in batches of 100 papers

For each batch, launch a Claude Code agent that:

1. Reads each paper's `full.txt` and `sections.json`
2. Tags the paper:
   - **Domain**: Corporate Finance / Asset Pricing / Accounting / Banking / Macro-Finance / Household Finance / Behavioral / Market Microstructure / International Finance / Other
   - **Method**: DID / IV / RDD / Event Study / Structural Estimation / Field Experiment / Lab Experiment / Survey / Reduced-form Regression / Machine Learning / Theory Model / Simulation / Other
   - **Journal**: JF / JFE / RFS / JAR / JAR (Journal of Accounting Research) / JPE / AER / Econometrica / QJE / Other
   - **Year**: extracted from filename or metadata
3. Extracts structured metadata:
   - Research question (1-sentence summary)
   - Core finding (1-sentence summary)
   - Identification strategy (if empirical)
   - Data sources used
   - Key variables
4. Outputs `distill-output/structured/{paper_id}.json`

### Agent prompt template (per batch):
```
You are processing a batch of finance academic papers for a knowledge base.
For each paper in the batch, read the full text and output a structured JSON:

{
  "paper_id": "...",
  "meta": { title, authors, year, journal, doi },
  "tags": { domain, method, data_sources },
  "research_question": "1-sentence",
  "core_finding": "1-sentence",
  "identification": "strategy description or null",
  "data_description": { sample_period, sample_size, key_variables },
  "section_structure": { section_name: word_count },
  "contribution_type": "methodological / empirical / theoretical / review"
}

Output one JSON object per paper, separated by --- lines.
```

---

## Phase 3: Statistical Pattern Extraction (Python)

### Script: `scripts/extract_statistics.py`

Runs mechanical analysis across all structured papers:

**3a. Sentence-level statistics**
- Sentence length distribution (mean, std, skewness) per section type
- Sentence opening patterns (frequency of X% of sentences starting with "We", "The", "This", "Our", etc.)
- Verb choice distribution in results vs introduction vs conclusion

**3b. Collocation frequencies**
- Verb-noun pairs: "find evidence", "present results", "address endogeneity", etc.
- Adjective-noun pairs: "robust finding", "causal effect", "economic magnitude", etc.
- Hedging phrases: "suggest that", "consistent with", "cannot rule out", etc.

**3c. Connector density**
- Per 1000 words: "however", "therefore", "thus", "hence", "moreover", "furthermore", "additionally"
- Stratified by section and journal

**3d. Paragraph structure distribution**
- Average paragraphs per section
- Extreme paragraph detection (≤3 sentences or ≥8 sentences)
- Template pattern frequency mapping

### Output: CSV files in `distill-output/patterns/statistical/`

---

## Phase 4: Semantic Pattern Extraction (Agent-based)

### One agent per pattern category, processing all papers

| Agent | Focus | Output |
|-------|-------|--------|
| **Introduction patterns** | Opening strategies, research question phrasing, contribution positioning | `patterns/semantic/introduction.json` |
| **Results patterns** | Coefficient reporting, economic significance framing, table→prose rules | `patterns/semantic/results.json` |
| **Robustness patterns** | How authors frame robustness, what checks they name, how they handle null results | `patterns/semantic/robustness.json` |
| **Mechanism patterns** | Channel testing language, competing explanations framing | `patterns/semantic/mechanism.json` |
| **Conclusion patterns** | Limitation framing, policy implications, forward pointers | `patterns/semantic/conclusion.json` |
| **Paragraph archetypes** | Identify and categorize 30+ distinct paragraph structures with examples | `patterns/semantic/paragraph-archetypes.json` |

Each agent reads the full corpus of structured papers and extracts:
1. Common patterns (frequency > 10% of papers)
2. Distinctive patterns (rare but high-quality, used in best papers)
3. Anti-patterns (markers of weak writing)
4. Verbatim examples (3-5 per pattern, with paper_id for traceability)

---

## Phase 5: Knowledge Compilation

### Script: `scripts/compile_knowledge.py`

Combines Phase 3 (statistical) and Phase 4 (semantic) outputs into the final knowledge base:

```
jf-knowledge/
├── index.json                              # Global index with cross-references
├── papers-index.json                        # Every paper's structured metadata
├── sentence-templates/
│   ├── introduction-opening.md+json         # 28 opening styles with frequency stats
│   ├── research-question.md+json
│   ├── contribution.md+json
│   ├── hypothesis.md+json
│   ├── data-description.md+json
│   ├── results-reporting.md+json
│   ├── economic-magnitude.md+json
│   ├── robustness.md+json
│   ├── mechanism.md+json
│   ├── limitation.md+json
│   └── conclusion.md+json
├── paragraph-patterns/
│   ├── *.md                                 # 30+ named patterns with examples
│   └── frequency-by-section.csv
├── phrase-bank/
│   ├── verb-collocations.csv                # With frequency and context
│   ├── hedging-calibration.csv              # By certainty level and section
│   ├── connectors.csv                       # With usage context
│   └── academic-to-jf.csv                   # Non-academic → JF alternative
├── journal-styles/
│   ├── jf-conventions.md
│   ├── jfe-conventions.md
│   ├── rfs-conventions.md
│   └── cross-journal-comparison.csv
├── statistical-language/
│   ├── coefficient-reporting.md
│   ├── significance-reporting.md
│   ├── table-description.md
│   └── result-to-prose-rules.json
└── review-standards/
    ├── scoring-rubric.md
    ├── common-rejection-reasons.md
    └── section-checklist.json
```

Each Markdown file contains:
- Statistical frequency data (from Phase 3)
- Pattern descriptions with verbatim examples (from Phase 4)
- Usage guidance (when to use, when not to use)
- Cross-references to related patterns

Each JSON file provides the same data in machine-readable form for programmatic access by other skills.

---

## Incremental Update

After initial distillation, `jf-distill` supports incremental updates:
- New papers: process through all 5 phases, merge into existing knowledge base
- Pattern refresh: re-run Phase 3-4 on a sampled subset to update frequencies
- Version tracking: `jf-knowledge/VERSION` records the last distillation date and paper count

---

## Quality Gates

| Phase | Gate |
|-------|------|
| Phase 1 | Random sample 50 papers: verify full.txt contains >80% of visible PDF text |
| Phase 2 | Random sample 50 papers: verify domain/method tags are correct |
| Phase 3 | All output CSVs have no null columns, row counts match paper count |
| Phase 4 | Each pattern category has ≥5 verbatim examples with valid paper_ids |
| Phase 5 | `index.json` covers all 3137 papers; all MD files have corresponding JSON |

---

## Usage

```
# Initial full distillation
jf-distill: 开始全量蒸馏

# Incremental update
jf-distill: 增量更新，新论文在 ~/Desktop/新论文/

# Re-extract specific pattern
jf-distill: 重新提取 introduction 模式

# Quality audit
jf-distill: 质量审计，抽查50篇
```
