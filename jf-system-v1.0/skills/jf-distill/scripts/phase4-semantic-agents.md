# Phase 4: Semantic Pattern Extraction — Agent Prompts

These prompts are designed to be used with Claude Code agents after Phase 2 and Phase 3 are complete. Each agent processes a subset of papers and extracts semantic-level patterns.

---

## Agent 1: Introduction Patterns

**Objective**: Extract and categorize how JF papers open, pose research questions, and position contributions.

**Input**: Read structured JSONs from `distill-output/structured/` for all papers where status=success

**Task**:
1. For each paper, read the Introduction section from `distill-output/parsed/{paper_id}/sections.json`
2. Classify the opening strategy into one of 28+ categories:
   - ALL CAPS stylized fact opening
   - Historical arc ("Over the past three decades...")
   - Concrete anecdote or event
   - Regulatory change or policy shock
   - Puzzle or paradox
   - Challenge conventional wisdom
   - Data innovation ("We use new data to...")
   - Methodological gap
   - Theoretical tension
   - Empirical contradiction
   - ... (expand as you find more)

3. For each category, extract:
   - 3-5 verbatim opening sentences (with paper_id for traceability)
   - Frequency count
   - Typical paragraph length (words)
   - Common transitional phrases

4. Also extract research question phrasing patterns:
   - "We ask whether..."
   - "This paper investigates..."
   - "The central question is..."
   - etc.

5. Also extract contribution framing patterns:
   - "We contribute to X strands of literature..."
   - "Our paper makes X contributions..."
   - etc.

**Output**: `distill-output/patterns/semantic/introduction-patterns.json`

---

## Agent 2: Results Reporting Patterns

**Objective**: Extract how JF papers report empirical results, structure findings, and discuss economic magnitude.

**Input**: Read structured JSONs + parsed sections for all papers

**Task**:
1. For each paper, read the Results section
2. Extract:
   - How is the first result introduced? (pattern + example)
   - How are coefficients reported? (table reference style, inline stats)
   - How is economic magnitude discussed? (separate subsection? embedded?)
   - How are significance levels reported? (stars? exact p-values? t-stats?)
   - What is the balance between statistical and economic significance language?

3. Create a taxonomy of result-reporting patterns with frequency and examples

**Output**: `distill-output/patterns/semantic/results-patterns.json`

---

## Agent 3: Robustness Patterns

**Objective**: Extract how JF papers structure and discuss robustness checks.

**Input**: Read structured JSONs + parsed sections

**Task**:
1. For each paper, read the Robustness section (if it exists)
2. Categorize robustness checks:
   - Alternative dependent variables
   - Alternative independent variables
   - Alternative samples (exclude financial crisis, exclude top 1%, etc.)
   - Alternative fixed effects
   - Alternative clustering
   - Placebo/falsification tests
   - Alternative methodologies
   - Subsample analysis
   - External validity checks

3. For each category, extract:
   - Frequency of use
   - Typical framing language ("To address concerns about X, we...")
   - How null results are discussed (honest vs defensive)

**Output**: `distill-output/patterns/semantic/robustness-patterns.json`

---

## Agent 4: Mechanism Patterns

**Objective**: Extract how JF papers discuss economic mechanisms and channels.

**Input**: Read structured JSONs + parsed sections

**Task**:
1. For papers with a Mechanism section (or embedded mechanism discussion):
   - How is the mechanism introduced? ("What explains this finding?")
   - How are competing mechanisms handled?
   - How is causal evidence for mechanisms presented?

2. Categorize mechanism-testing approaches:
   - Cross-sectional heterogeneity
   - Mediation analysis
   - Additional outcome variables
   - Instrument for the mechanism
   - Structural estimation
   - Qualitative/case evidence

**Output**: `distill-output/patterns/semantic/mechanism-patterns.json`

---

## Agent 5: Conclusion Patterns

**Objective**: Extract how JF papers conclude — limitations, implications, forward pointers.

**Input**: Read structured JSONs + parsed sections

**Task**:
1. For each paper, read the Conclusion section
2. Categorize:
   - How are limitations discussed? (separate paragraph? embedded?)
   - Types of limitations mentioned (external validity, measurement, endogeneity, generalizability)
   - How are policy implications framed? (confident vs speculative)
   - How do papers point forward? (specific next steps vs generic "future research")

3. Extract the 5 most common limitation templates and 5 most common closing patterns

**Output**: `distill-output/patterns/semantic/conclusion-patterns.json`

---

## Agent 6: Paragraph Archetypes

**Objective**: Identify and categorize distinct paragraph structures across all sections.

**Input**: Read parsed sections from a representative sample (at least 500 papers)

**Task**:
1. Read paragraphs from all sections across 500+ papers
2. Identify recurring structural patterns:
   - Claim-Evidence-Interpretation
   - Gap-Fill
   - Broad-to-Narrow
   - Puzzle-Resolution
   - Alternative-Explanation
   - Competing-Mechanisms
   - Expectation-Contradiction
   - Peel-the-Onion (layered evidence)
   - ... (identify as many as you find)

3. For each pattern:
   - Name and describe the structure
   - Provide 3-5 verbatim examples from different papers
   - Note which sections it appears in most frequently
   - Estimate frequency across the corpus

**Output**: `distill-output/patterns/semantic/paragraph-archetypes.json`

---

## Agent 7: Statistical Language Patterns

**Objective**: Extract the mapping from statistical output to prose.

**Input**: Read Results sections from all papers + tables.json from parsed papers

**Task**:
1. Identify common templates for reporting regression results:
   - "Column (X) reports... The coefficient on Y is Z (t = ...)"
   - "The estimated effect of X on Y is Z, significant at the 1% level"
   - etc.

2. Create a rule set for converting statistical output to prose:
   - When to report t-stat vs p-value vs standard error
   - How to describe coefficient magnitude
   - How to describe model fit (R², F-test)
   - How to describe fixed effects and clustering

3. Extract table-caption patterns

**Output**: `distill-output/patterns/semantic/statistical-language.json`

---

## Quality Requirements for All Agents

1. **Traceability**: Every pattern must cite at least 3 specific paper_ids
2. **Frequency**: Every pattern must report how many papers use it
3. **Diversity**: Capture both common patterns AND rare distinctive ones
4. **No fabrication**: Never invent an example — only use verbatim text from papers
