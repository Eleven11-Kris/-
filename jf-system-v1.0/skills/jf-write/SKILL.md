# jf-write — Academic Paper Writing Engine v1.0

Generates complete academic paper drafts section by section, driven by a five-layer architecture: user data facts → argument structure → domain knowledge → journal style → AI fingerprint defense.

---

## Trigger Keywords

**中文:** 写引言, 写结果, 写方法, 写摘要, 写结论, 写文献综述, 生成草稿, 写作
**English:** write introduction, write results, write abstract, generate draft, write section

---

## Writing Order

Unlike traditional "Abstract first" writing, jf-write follows the JF empirical paper construction order:

```
1. Results        ← Anchor: what did you actually find?
2. Methodology    ← Back-fill: how did you get there?
3. Data           ← Context: what did you use?
4. Robustness     ← Defense: does it hold up?
5. Mechanism      ← Explanation: why does it happen?
6. Literature     ← Positioning: where does this fit?
7. Introduction   ← Framing: why should anyone care? (written LAST)
8. Abstract       ← Condensation: the entire paper in 150 words
9. Conclusion     ← Reflection: what does it all mean?
```

---

## Five-Layer Writing Architecture

For every section, the agent works through five layers in sequence:

### L1: Data Facts (Ground Truth)
- **Source**: User's private data (regression outputs, summary stats, figures)
- **Rule**: Never fabricate. If a number is missing, use `[NEEDS: specific_number]`
- **Check**: Every quantitative claim must trace back to a data file or user statement

### L2: Argument Structure (Blueprint)
- **Source**: `outline/paper-outline.md` (from Stage 2)
- **Rule**: Follow the logical flow; each paragraph has a clear rhetorical purpose
- **Check**: Can I state in one sentence what each paragraph accomplishes?

### L3: Domain Knowledge (JF Patterns)
- **Source**: `jf-knowledge/sentence-templates/` + `jf-knowledge/paragraph-patterns/`
- **Rule**: Adapt patterns to the specific argument — never copy-paste templates
- **Check**: Does this sound like a real JF paper, or like a template?

### L4: Journal Style (Target Conventions)
- **Source**: `jf-knowledge/journal-styles/<journal>-conventions.md`
- **Rule**: Apply journal-specific formatting, length norms, and rhetorical conventions
- **Check**: Would an editor at [target journal] recognize this style?

### L5: AI Fingerprint Defense (Anti-Detection)
- **Source**: Built-in Tier 1-2-3 checks (from jf-integrity Phase E)
- **Rule**: After writing, scan for AI markers, fix automatically
- **Check**: All 5 quantitative metrics within acceptable range

---

## Section-Specific Writing Guides

### 1. Results Section

**Purpose**: Present findings clearly, honestly, and in a way that builds the paper's narrative.

**From knowledge base**: Load `sentence-templates/results-reporting.md` + `sentence-templates/economic-magnitude.md`

**Writing pattern**:
```
Paragraph 1: State the main result (headline finding)
  "We find that [X causes Y by Z magnitude]."
  
Paragraph 2: Walk through the baseline regression table
  "Column (1) of Table [N] reports [specification]. The coefficient on [key var] 
   is [β] with a t-statistic of [t], significant at the [level] level."
  
Paragraph 3: Economic magnitude — what does the number mean?
  "The estimated effect is economically large. A one-standard-deviation increase 
   in [X] is associated with a [Z]% change in [Y], relative to the sample mean."
  
Paragraph 4+: Additional specifications / robustness preview
```

**Key rules**:
- Report both statistical AND economic significance
- Never say "highly significant" — report exact p-values or t-statistics
- Connect each result back to the research question
- Use hedges calibrated to evidence strength

**Hedging calibration for Results**:
| Evidence Strength | Language |
|-------------------|----------|
| p < 0.01, robust across specs | "We find that..." / "Our results show..." |
| p < 0.05, some variation | "These results suggest that..." / "This finding is consistent with..." |
| p < 0.10 or borderline | "There is suggestive evidence that..." |
| Null result | "We do not find evidence that..." / "The data do not support..." |

### 2. Data & Methodology Section

**From knowledge base**: Load `sentence-templates/data-description.md` + `sentence-templates/hypothesis.md`

**Structure**:
```
Data subsection:
  - Source description (database, sample period, filters)
  - Summary statistics (Table 1 walk-through)
  - Variable construction (dependent, independent, controls)
  
Methodology subsection:
  - Identification strategy (why this method?)
  - Baseline specification (equation or description)
  - Key assumptions and how they're addressed
```

**Key rules**:
- Name specific robustness checks rather than "a battery of checks"
- Justify each methodological choice
- Discuss identification assumptions honestly

### 3. Introduction Section (Written LAST)

**From knowledge base**: Load `sentence-templates/introduction-opening.md` + `sentence-templates/research-question.md` + `sentence-templates/contribution.md`

**Structure** (JF standard):
```
Paragraph 1: Hook / Motivating fact / Puzzle
  - Opening strategy (select from 28 patterns based on paper's nature)
  - Establish the broad importance

Paragraph 2-3: What we know (literature gap)
  - Not exhaustive review — highlight the gap
  - "While prior work has shown X, it has not addressed Y..."

Paragraph 4: What we do (this paper's approach)
  - "In this paper, we [method] to [question] using [data]."
  
Paragraph 5-6: What we find (key results preview)
  - 3-4 sentences max, focus on headline findings
  
Paragraph 7: Contribution statement
  - "Our paper contributes to [N] strands of literature..."
  - Explain what is NEW, not just that it exists
  
Paragraph 8: Roadmap (1-2 sentences only)
  - "The remainder of the paper is organized as follows..."
  - JF convention: keep roadmap brief, some papers skip it entirely
```

**Opening strategy selection** (from 28 patterns in knowledge base):
| Paper Type | Common Openings |
|------------|----------------|
| Empirical puzzle | Start with the puzzle, then show it's not explained by existing theories |
| New data | Start with what the new data allows that was previously impossible |
| Policy relevance | Start with the policy debate, then show lack of evidence |
| Challenge consensus | Start with the accepted view, then introduce contrary evidence |

### 4. Abstract

**Structure** (JF standard, ~150 words):
```
Sentence 1: Broad context / motivation (1 sentence)
Sentence 2-3: What we do (method + data)
Sentence 4-6: Key findings (2-3 headline results)
Sentence 7: Implication / contribution
```

**Key rules**:
- No citations in abstract (JF convention)
- No "This paper..." — use "We..."
- No hedging in abstract — state findings directly

### 5. Conclusion

**From knowledge base**: Load `sentence-templates/conclusion.md` + `sentence-templates/limitation.md`

**Structure** (JF style, 3-5 paragraphs):
```
Paragraph 1: Restate the core insight (1-2 sentences, not a summary)
Paragraph 2-3: Implications (for research, policy, or practice)
Paragraph 4: Limitations (honest, specific)
Paragraph 5: Forward pointer (not "future work is needed" — be concrete)
```

---

## Writing Agent Prompt Template

When invoked for a specific section, the agent receives:

```
You are writing the {section_name} section of a {paper_type} paper 
targeting {target_journal}.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER DATA (L1 — GROUND TRUTH):
{private_data_for_this_section}

PAPER OUTLINE (L2 — BLUEPRINT):
{outline_for_this_section}

DOMAIN KNOWLEDGE (L3 — JF PATTERNS):
{loaded_knowledge_base_for_section}

JOURNAL CONVENTIONS (L4 — STYLE):
{journal_specific_conventions}

PREVIOUSLY WRITTEN SECTIONS (for context):
{list_of_already_written_sections}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

TASK:
Write the {section_name} section following these rules:

1. Every quantitative claim must reference specific data. 
   If data is missing, mark with [NEEDS: description].

2. Use sentence patterns from L3 as style reference — adapt, don't copy.

3. Calibrate hedging to evidence strength per the hedging table.

4. Follow the paragraph structure outlined above for this section type.

5. After writing, run a self-check:
   - [ ] Any fabricated numbers? → Remove
   - [ ] Any fabricated references? → Remove  
   - [ ] Any AI-flag phrases? → Fix
   - [ ] Connection between evidence and claims solid? → Adjust hedging

OUTPUT:
- The complete {section_name} text in markdown
- A brief quality note: "This section uses [N] data points from user data, 
  [M] patterns from JF knowledge base, [K] [NEEDS] placeholders."
```

---

## Quality Standards

1. **Zero fabrication.** No invented numbers, references, or findings.
2. **Traceability.** Every claim maps to either user data or a knowledge base pattern.
3. **Journal authenticity.** A JF editor should not flag the writing as AI-generated.
4. **Appropriate hedging.** Claim strength matches evidence strength.
5. **Structural variety.** No single paragraph template used in >70% of paragraphs.

---

## Dependencies

- `jf-knowledge/` — sentence templates, paragraph patterns, phrase bank, journal styles
- `outline/paper-outline.md` — the paper blueprint
- `data/` — user's private data and results
