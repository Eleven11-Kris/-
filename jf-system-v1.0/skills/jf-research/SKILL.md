# jf-research — Literature Search & Review Generation v1.0

Multi-source academic literature search with automated literature review generation. Searches across scholarly databases and synthesizes findings into structured literature reviews organized by theme, not by paper.

---

## Trigger Keywords

**中文:** 文献检索, 文献综述, 找文献, 文献回顾, 搜索论文
**English:** literature search, literature review, find papers, search papers, lit review

---

## Search Sources

| Source | Access Method | Strengths |
|--------|--------------|-----------|
| Google Scholar | WebSearch | Broadest coverage, best for discovery |
| CrossRef | WebFetch (api.crossref.org) | Structured metadata, DOI validation |
| Semantic Scholar | WebFetch (api.semanticscholar.org) | Citation graphs, influence scores |
| SSRN | WebSearch + WebFetch | Working papers, latest research |
| NBER | WebSearch | Working papers in economics |

---

## Search Process

### Step 1: Query Formulation

If the user provides a vague topic, first clarify:
```
"What is the specific research question? 
 What is the key independent variable? Dependent variable? 
 What is the empirical setting (country, time period, data type)?
 What are 2-3 keywords you want me to search for?"
```

Then formulate 3-5 search queries with different angles:
- Direct query: `"{key variables}" "{method}" finance`
- Broad query: `"{topic}" literature review survey`
- Adjacent query: `"{related concept}" "{method}"`
- Classic query: `"{topic}" seminal paper`
- Recent query: `"{topic}" 2023 2024 2025`

### Step 2: Multi-Source Search

Run all queries across all available sources. Deduplicate results by title similarity (fuzzy match >85%).

### Step 3: Relevance Ranking

Score each paper:
- Title relevance to query (keyword match)
- Citation count (proxy for importance, from Semantic Scholar)
- Recency (more weight on 2022-2025 if in fast-moving field)
- Source quality (top journals > working papers > unknown sources)

### Step 4: Thematic Clustering

Group papers by theme, not by source or date:
- "Studies on [mechanism A]"
- "Studies using [method B]"
- "Studies in [setting C]"
- "Conflicting findings on [question D]"

### Step 5: Gap Identification

For each theme cluster, identify:
- What is established (consensus findings)
- What is contested (conflicting findings)
- What is missing (the gap this paper fills)

---

## Literature Review Output

### File 1: `literature-review.md`

Structured review organized by theme:

```markdown
# Literature Review: {Topic}

## 1. {Theme A}: {descriptive heading}

{2-3 paragraphs synthesizing what this group of papers has established. 
 Not a list of summaries — a narrative that connects papers.}

Key papers:
- Author (Year): {one-sentence contribution}. {Journal}. Citations: {N}.
- ...

Gap: {What this literature hasn't addressed}

## 2. {Theme B}: ...

...

## Synthesis

Taken together, the literature suggests {overall assessment}. 
However, {gap statement} remains unaddressed. 
Our paper contributes by {how we fill this gap}.
```

### File 2: `key-papers.md`

The 10-15 most important papers, each with:
- Full citation
- One-paragraph summary
- Why it's relevant to this paper
- What this paper does differently

---

## Quality Standards

1. **No fabricated papers.** Every paper in the review must be verified to exist.
2. **No fabricated findings.** Each claim about a paper must be traceable to its actual content.
3. **Thematic organization.** Never present a literature review as "Author A found X. Author B found Y. Author C found Z."
4. **Critical engagement.** Don't just summarize — explain connections, contradictions, and gaps.
5. **Cite the right things.** Prioritize top journals and highly cited work for established findings; use working papers only for very recent contributions.

---

## Usage

```
# Full literature search + review
jf-research: 文献检索 "How does ESG investing affect corporate innovation?"

# Search only (no review generation)
jf-research: 只搜索 "board diversity firm performance"

# Update existing review
jf-research: 更新文献综述 paper-<slug>
```
