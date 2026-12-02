# jf-integrity — Quality Verification Gate v1.0

Mandatory quality gate that runs at two points in the pipeline (Stage 4: post-write, Stage 8: pre-finalize). Five-phase check covering references, content, data consistency, evidence chains, and AI fingerprints.

---

## Trigger Keywords

**中文:** 完整性核查, 引用检查, 质量检查, 核查引用, integrity check
**English:** integrity check, verify references, quality check, audit paper

---

## Architecture

```
jf-integrity
    │
    ├── Phase A: Reference Existence (25 points)
    ├── Phase B: Reference Content (20 points)
    ├── Phase C: Data Internal Consistency (25 points)
    ├── Phase D: Claim-Evidence Chain (20 points)
    └── Phase E: AI Fingerprint Scan (10 points)

Total: 100 points
Pass: ≥ 85 (clean) | 70-84 (warning) | < 70 (fail → return to writing)
```

---

## Phase A: Reference Existence Verification (25 pts)

### Checks Per Reference

| Check | Method | Tool |
|-------|--------|------|
| Reference exists in scholarly databases | CrossRef API / Google Scholar search | WebSearch, WebFetch |
| Author names match database record | Compare first+last name | LLM comparison |
| Title matches database record | Fuzzy string match (>80% similarity) | difflib |
| Year is correct | Exact match | direct comparison |
| DOI resolves to a real paper | dx.doi.org/{DOI} → check response | WebFetch |
| Volume/issue/pages are correct | Compare with CrossRef metadata | direct comparison |
| Journal name is correct | Compare with database record | LLM comparison |

### Scoring

- Each reference: 0-4 points based on completeness of verification
- Total Phase A score = (sum of all ref scores / max possible) × 25

### Output Format

```json
{
  "phase": "A",
  "score": 22.5,
  "total_refs": 45,
  "verified": 42,
  "flagged": [
    {
      "ref_index": 12,
      "ref_text": "Fama & French (1993)...",
      "issue": "volume number mismatch: claims 33, actual 49",
      "severity": "minor"
    }
  ],
  "unverifiable": 3,
  "missing_doi": 2
}
```

---

## Phase B: Reference Content Verification (20 pts)

### For each key citation (top 10-15 most important claims)

1. **Fetch abstract** of the cited paper via CrossRef/Semantic Scholar
2. **Compare the claim** in the draft against the cited paper's actual content
3. **Flag type**:
   - **Mismatch**: Draft says paper claims X, but paper says Y or nothing about X
   - **Overclaim**: Draft says paper "establishes" X, but paper only "suggests" X
   - **Grafting**: Draft attributes finding from paper A to paper B
   - **Stretch**: Draft's interpretation goes beyond what the cited paper supports

### Scoring

- Each key citation: pass/fail/warning
- Total Phase B score = (pass count / total key citations) × 20

### Output Format

```json
{
  "phase": "B",
  "score": 16.0,
  "key_citations_checked": 12,
  "verified": 10,
  "flagged": [
    {
      "draft_claim": "Gorton & Metrick (2012) show that repo runs caused the crisis",
      "actual_finding": "Gorton & Metrick (2012) document increased haircuts in bilateral repo, 
                         interpreting this as evidence of a run. They do not claim causality.",
      "issue_type": "overclaim",
      "severity": "major",
      "suggested_fix": "Change 'show that repo runs caused' to 'document evidence consistent 
                        with a run on repo, including...'"
    }
  ]
}
```

---

## Phase C: Data Internal Consistency (25 pts)

### Automated Checks

| Check | Method |
|-------|--------|
| Numbers in text match numbers in tables | Extract all numbers from text and tables, cross-reference |
| Summary stats N matches regression N | Compare N in descriptive stats vs regression tables |
| Significance stars match reported t-stats | Verify */**/*** correspond to correct p-value thresholds |
| Coefficient signs match text description | "positive effect" → check sign in table |
| Economic magnitude calculations | Verify β × ΔX / mean(Y) arithmetic |
| Table cross-references | Every "Table N" in text exists and shows what's claimed |
| Figure cross-references | Every "Figure N" exists and supports the claim |

### Scoring

- Each inconsistency: -2 points (major) or -0.5 points (minor)
- Total Phase C score = max(0, 25 - deductions)

### Output Format

```json
{
  "phase": "C",
  "score": 23.0,
  "inconsistencies": [
    {
      "location": "Results paragraph 3, line 2",
      "text_claim": "coefficient of 0.034 (t=2.41)",
      "table_value": "coefficient=0.043 in Table 3 Column (2)",
      "type": "number_mismatch",
      "severity": "major"
    }
  ]
}
```

---

## Phase D: Claim-Evidence Chain (20 pts)

### Method

1. Extract all key claims from the paper (LLM identifies "we find that...", "our results show...", etc.)
2. For each claim, identify the supporting evidence (table number, figure reference, data source)
3. Build a claim→evidence map
4. Check each edge in the map:
   - Is the evidence present? (table/figure actually exists)
   - Is the evidence sufficient? (magnitude, direction, confidence)
   - Is the inference valid? (no logical leap)

### Claim classification

| Type | Definition | Example |
|------|-----------|---------|
| **Direct** | Claim directly reports a coefficient or test result | "β = 0.043, p < 0.01" |
| **Interpretive** | Claim interprets what a result means | "This suggests that information asymmetry drives the effect" |
| **Comparative** | Claim compares results across specifications | "The effect is stronger in the post-crisis period" |
| **Speculative** | Claim about implications or mechanisms not directly tested | "This may reflect changes in market structure" |

### Scoring

- Direct claims must have exact evidence match → 0 points for mismatch
- Interpretive claims: check if interpretation is within reasonable bounds
- Comparative claims: verify both sides of comparison exist in tables
- Speculative claims: must be explicitly hedged; unhedged speculative claims → -2 each

### Output Format

```json
{
  "phase": "D",
  "score": 17.5,
  "total_claims": 34,
  "direct_claims": 18,
  "interpretive_claims": 10,
  "speculative_claims": 6,
  "flagged": [
    {
      "claim": "The effect is particularly pronounced among small firms",
      "evidence": "Table 5 Column (3) — triple interaction coefficient",
      "issue": "triple interaction not statistically significant at conventional levels",
      "severity": "major",
      "suggested_fix": "Hedge or move to suggestive evidence"
    }
  ]
}
```

---

## Phase E: AI Fingerprint Scan (10 pts)

Three-tier defense adapted from JF style guide methodology.

### Tier 1: Phrase-Level Scan (12 Markers)

| # | Marker | Threshold | Deduction per violation |
|---|--------|-----------|------------------------|
| 1 | "notably" / "importantly" as sentence starters | ≤1/section | -0.3 |
| 2 | Double quotes around technical terms for emphasis | 0 | -0.3 |
| 3 | Em dashes as sentence connectors | 0 | -0.3 |
| 4 | "This is because" | ≤1/paper | -0.3 |
| 5 | Triple-dot ellipses in body text | 0 | -0.3 |
| 6 | "potentially" / "arguably" | ≤1/section | -0.3 |
| 7 | Em dashes total | ≤1/paragraph | -0.2 |
| 8 | "Furthermore" / "Moreover" / "Additionally" / "It is worth noting" / "In conclusion" / "To summarize" | 0 | -0.5 |
| 9 | Distinctive collocation overuse (>2 types) | ≤2 types/paper | -0.5 |
| 10 | "Not X, but Y" binary contrast | ≤1/paper | -0.5 |
| 11 | GPTZero-learned hedging phrases (5 specific) | 0 | -0.5 |
| 12 | ALL CAPS for own findings | 0 | -0.5 |

### Tier 2: Structural Self-Audit (5 Questions, 5 pts)

1. Does any single paragraph template appear >2 times? (-1 if yes)
2. Is Introduction the standard territory→gap→answer→roadmap? (-0.5 if yes, -1 if roadmap >1 sentence)
3. Do parallel subsections use identical reporting templates? (-1 if yes)
4. Are there ≥2 admissions of uncertainty/surprise/limitation? (-1 if no)
5. Does Conclusion recapitulate contributions one-by-one? (-1 if yes)

### Tier 3: Quantitative Metrics (5 Metrics, 5 pts)

| Metric | Threshold | Fail Deduction |
|--------|-----------|---------------|
| Sentence length std dev | >25 | -1 |
| Connector density (however/therefore/thus/hence/moreover/furthermore) | <4/1000 words | -1 |
| Extreme-length paragraph fraction (≤3 or ≥8 sentences) | ≥20% | -1 |
| Uncertainty expression count | ≥3 distinct types | -1 |
| Dominant template share | No template >70% | -1 |

---

## Final Report Format

```json
{
  "integrity_check_id": "int-20260706-001",
  "paper_slug": "repo-over-financial-crisis",
  "timestamp": "2026-07-06T12:00:00",
  "overall_score": 86.0,
  "verdict": "PASS",
  "phases": {
    "A_reference_existence": { "score": 22.5, "status": "pass" },
    "B_reference_content": { "score": 16.0, "status": "pass" },
    "C_data_consistency": { "score": 23.0, "status": "pass" },
    "D_claim_evidence": { "score": 17.5, "status": "pass" },
    "E_ai_fingerprint": { "score": 7.0, "status": "warning" }
  },
  "total_flags": 8,
  "critical_flags": 0,
  "major_flags": 2,
  "minor_flags": 6,
  "fix_required_before_next_stage": [
    "Phase C: coefficient mismatch in Results paragraph 3",
    "Phase D: hedge the triple interaction claim"
  ]
}
```

---

## Gate Logic

```
Score ≥ 85 → PASS: Advance to next stage
Score 70-84 → WARNING: Advance but address flagged issues
Score < 70 → FAIL: Return to writing stage with fix list

Critical flags (any phase): Auto-fail regardless of score → Must fix before retry
```

---

## Usage

```
# Full integrity check
jf-integrity: 完整检查 paper-repo-over-financial-crisis

# Specific phase
jf-integrity: 只检查引用 paper-<slug>
jf-integrity: Phase A only paper-<slug>

# Quick AI fingerprint scan
jf-integrity: AI指纹扫描 paper-<slug>
```
