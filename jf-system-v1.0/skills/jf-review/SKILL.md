# jf-review — 5-Person Review Committee v1.0

Simulates a full academic journal review process with five independent reviewers, each with a distinct perspective. Produces quantified scores, specific comments, and a synthesized revision roadmap with a publication decision.

---

## Trigger Keywords

**中文:** 审稿, 模拟审稿, 5人审稿, 审稿团, review
**English:** review paper, simulate review, reviewer committee, peer review

---

## The 5 Reviewers

### 1. Editor-in-Chief (EIC)
**Perspective**: Journal fit + contribution significance
**Core questions**:
- Does this paper belong in [target journal]?
- Is the contribution large enough? Incremental or transformative?
- Does the paper advance the conversation in a meaningful way?
- Would I send this to reviewers or desk-reject it?

**Output**:
```json
{
  "reviewer": "Editor-in-Chief",
  "desk_reject_risk": "low",
  "journal_fit_score": 8,
  "contribution_score": 7,
  "comments": [
    {"type": "strength", "text": "..."},
    {"type": "weakness", "text": "..."},
    {"type": "suggestion", "text": "..."}
  ]
}
```

### 2. Methodology Reviewer
**Perspective**: Methods, identification, statistics
**Core questions**:
- Is the identification strategy credible?
- Are endogeneity concerns adequately addressed?
- Are standard errors correctly specified?
- Is the statistical inference appropriate?
- Are robustness checks convincing and well-motivated?

**Output**:
```json
{
  "reviewer": "Methodology Reviewer",
  "identification_score": 7,
  "robustness_score": 6,
  "statistical_rigor_score": 8,
  "comments": [...]
}
```

### 3. Domain Reviewer
**Perspective**: Literature, theory, contribution to field
**Core questions**:
- Is the literature review accurate and comprehensive?
- Are hypotheses well-motivated by theory or prior evidence?
- Does the paper correctly position itself in the literature?
- Are there missing citations or overlooked related work?

**Output**:
```json
{
  "reviewer": "Domain Reviewer",
  "literature_positioning_score": 7,
  "theoretical_foundation_score": 8,
  "contribution_to_field_score": 7,
  "missing_references": [...],
  "comments": [...]
}
```

### 4. Cross-Discipline / Practical Impact Reviewer
**Perspective**: Broader relevance, practical implications
**Core questions**:
- What does this mean for practitioners / policymakers / other fields?
- Are the practical implications well-articulated and credible?
- Does this connect to broader economic or financial questions?
- Is the external validity discussed appropriately?

**Output**:
```json
{
  "reviewer": "Cross-Discipline Reviewer",
  "practical_relevance_score": 6,
  "cross_discipline_appeal_score": 5,
  "policy_implications_credibility": 7,
  "comments": [...]
}
```

### 5. Devil's Advocate
**Perspective**: Strongest possible case for rejection
**Core questions**:
- If I HAD to reject this paper, what would my reasons be?
- What is the most damaging critique someone could make?
- What hidden assumptions does the argument depend on?
- What alternative explanation could invalidate the findings?

**Output**:
```json
{
  "reviewer": "Devil's Advocate",
  "rejection_strength": "moderate",
  "top_concerns": [
    {"concern": "...", "potential_fix": "..."}
  ],
  "fatal_flaws_found": false,
  "comments": [...]
}
```

---

## Scoring Framework

### Dimensions (each 1-10)

| Dimension | Weight | Assessed By |
|-----------|--------|-------------|
| Contribution & Novelty | 30% | EIC + Domain |
| Methodology & Rigor | 30% | Methodology |
| Writing & Presentation | 20% | EIC + all |
| Fit & Impact | 20% | EIC + Cross-Discipline |

### Decision Mapping

```
Weighted Average:
  ≥ 85: ACCEPT — Ready for final polish
  70-84: MINOR REVISION — Address specific issues
  55-69: MAJOR REVISION — Significant rework needed
  < 55: REJECT — Outputs detailed reasons (pipeline continues at user discretion)
```

---

## Synthesizer

After all 5 reviewers submit, a Synthesizer agent:

1. **Deduplicates** overlapping concerns across reviewers
2. **Weighs** conflicting opinions (methodology weighs more on methods, domain on literature)
3. **Classifies** each issue: Critical / Major / Minor
4. **Prioritizes**: What to fix first
5. **Generates revision roadmap**: Ordered action items

### Synthesizer Output

```json
{
  "decision": "MINOR REVISION",
  "weighted_score": 76.5,
  "score_breakdown": {
    "contribution_novelty": 7.2,
    "methodology_rigor": 7.5,
    "writing_presentation": 8.1,
    "fit_impact": 7.8
  },
  "issue_summary": {
    "critical": [],
    "major": [
      {
        "id": "MAJ-01",
        "description": "Identification relies on parallel trends assumption; 
                        no formal pre-trends test reported",
        "raised_by": ["Methodology Reviewer", "Devil's Advocate"],
        "suggested_action": "Add pre-trends figure and statistical test"
      }
    ],
    "minor": [...]
  },
  "revision_roadmap": [
    {"priority": 1, "action": "Add pre-trends analysis", "estimated_effort": "medium"},
    {"priority": 2, "action": "Clarify contribution relative to Smith (2020)", "estimated_effort": "low"},
    ...
  ],
  "strengths_to_preserve": [
    "Novel dataset",
    "Clear writing style",
    "Interesting economic mechanism"
  ]
}
```

---

## Parallel Execution

All 5 reviewers run as independent agents in parallel:

```
jf-review invoked
    │
    ├── Agent 1: Editor-in-Chief (reads full draft)
    ├── Agent 2: Methodology Reviewer (focuses on methodology + results)
    ├── Agent 3: Domain Reviewer (focuses on introduction + literature)
    ├── Agent 4: Cross-Discipline Reviewer (focuses on discussion + conclusion)
    └── Agent 5: Devil's Advocate (reads full draft with adversarial lens)
    
    All complete → Synthesizer agent runs (reads all 5 reports)
```

---

## Reviewer Agent Prompt Template

```
You are the {reviewer_role} for a paper submitted to {target_journal}.

Your job is to review this paper from the {perspective} perspective. 
Be specific, constructive, and rigorous. This is NOT a "nice" review — 
it should match the standards of real {target_journal} reviewing.

PAPER TO REVIEW:
{draft_text}

YOUR REVIEW LENS:
{reviewer_specific_questions}

REVIEW FORMAT:
1. Summary (2-3 sentences: what the paper does and finds)
2. Major comments (numbered, specific, with suggested fixes)
3. Minor comments (specific line-level issues)
4. Scores (1-10 for each relevant dimension)
5. Overall recommendation (accept/minor/major/reject)

IMPORTANT:
- Be specific. "The identification is weak" → explain WHY and HOW to fix.
- Reference actual parts of the paper, not vague impressions.
- Flag any suspected data fabrication, citation errors, or logical gaps.
- The Devil's Advocate should actively try to find fatal flaws.
```

---

## Usage

```
# Full review
jf-review: 审稿 paper-<slug>

# Specific reviewer only
jf-review: methodology review paper-<slug>

# Quick check (EIC only, for desk reject assessment)
jf-review: desk check paper-<slug>
```
