# jf-finalize — Output Formatting & Submission Package v1.0

Converts polished markdown drafts into publication-ready LaTeX and Word documents. Compiles PDF, validates references, and generates a complete submission package.

---

## Trigger Keywords

**中文:** 排版, 定稿, 导出, 生成PDF, 投稿包, 最终输出
**English:** finalize, format, export, generate PDF, submission package, latex

---

## Output Pipeline

```
drafts/final-*.md (polished markdown)
    │
    ├── Step 1: Markdown → LaTeX conversion
    │   - Apply target journal template
    │   - Convert tables, math, citations, cross-references
    │
    ├── Step 2: LaTeX compilation
    │   - pdflatex → bibtex → pdflatex × 2
    │   - Check for errors and warnings
    │
    ├── Step 3: LaTeX → Word conversion
    │   - pandoc with reference docx
    │   - Preserve table formatting
    │
    └── Step 4: Submission package assembly
        - Cover letter generation
        - File organization
        - Checklist verification
```

---

## Step 1: Markdown → LaTeX

### Conversion Rules

| Markdown | LaTeX |
|----------|-------|
| `# Section` | `\section{Section}` |
| `## Subsection` | `\subsection{Subsection}` |
| `**bold**` | `\textbf{bold}` |
| `*italic*` | `\textit{italic}` |
| `[NEEDS: ...]` | `\textbf{[TO BE FILLED: ...]}` (flagged for user) |
| `| Table |` | `\begin{table}...\begin{tabular}...` with booktabs |
| `$x^2$` | `\(x^2\)` (inline) / `\[x^2\]` (display) |
| `[@smith2020]` | `\citep{smith2020}` |
| `@smith2020` | `\citet{smith2020}` |
| `![caption](fig.png)` | `\begin{figure}...\includegraphics...\caption{}` |
| `\label{tab:name}` | `\label{tab:name}` |

### Journal Template Application

```
Target journal → template file:
  JF   → jf.cls (custom JF LaTeX class)
  JFE  → jfe.cls
  RFS  → rfs.cls
  JAR  → jar.cls
  AER  → aer.cls (AEA template)
  Other → generic.tex (article class, basic formatting)
```

### Table Conversion

Markdown tables → LaTeX booktabs format:

```latex
\begin{table}[htbp]
  \centering
  \caption{Summary Statistics}
  \label{tab:summary}
  \begin{tabular}{lcccc}
    \toprule
    & Mean & SD & Min & Max \\
    \midrule
    Variable 1 & 0.45 & 0.12 & 0.10 & 0.89 \\
    Variable 2 & 2.31 & 1.05 & 0.00 & 5.67 \\
    \bottomrule
  \end{tabular}
  \begin{tablenotes}
    \item This table reports summary statistics for the main variables.
    The sample period is 2005--2023.
  \end{tablenotes}
\end{table}
```

---

## Step 2: LaTeX Compilation

### Compile Sequence

```bash
pdflatex -interaction=nonstopmode paper.tex
bibtex paper
pdflatex -interaction=nonstopmode paper.tex
pdflatex -interaction=nonstopmode paper.tex
```

### Error Checking

| Issue | Action |
|-------|--------|
| `Undefined reference` | Check all `\ref{}` and `\label{}` match |
| `Citation undefined` | Check all `\citep{}`/`\citet{}` have corresponding .bib entries |
| `Overfull hbox` | Flag long lines; suggest rewording or linebreak |
| `Underfull hbox` | Flag for review (usually acceptable) |
| `Missing \begin{document}` | Template application error → fix |
| `Font not found` | Fall back to standard LaTeX fonts |
| Missing figures | Flag: `[MISSING: figure_name.pdf]` |

### Quality Checks on Compilation Output

- PDF page count (should be within journal limits)
- Each `\ref{}` resolves to actual content
- Each `\cite{}` has a .bib entry
- No `[NEEDS: ...]` or `[TO BE FILLED: ...]` remain
- Abstract word count verification

---

## Step 3: LaTeX → Word

```bash
pandoc paper.tex \
  -o paper.docx \
  --reference-doc=journal-reference.docx \
  --bibliography=references.bib \
  --citeproc \
  --from=latex \
  --to=docx
```

### Post-conversion Checks
- Open and verify major formatting elements
- Check that equations rendered correctly
- Verify table formatting survived
- Ensure heading hierarchy is preserved

---

## Step 4: Submission Package

### Package Structure

```
submission-package/
├── manuscript.tex              # Main LaTeX file
├── manuscript.pdf              # Compiled PDF
├── manuscript.docx             # Word version
├── references.bib              # Bibliography
├── cover-letter.md             # Cover letter (generated)
├── cover-letter.pdf            # Cover letter PDF
├── figures/                    # All figures (PDF/EPS for LaTeX)
│   ├── fig1-parallel-trends.pdf
│   ├── fig2-coefficient-plot.pdf
│   └── ...
├── tables/                     # Standalone table files
│   ├── table1-summary.tex
│   ├── table2-baseline.tex
│   └── ...
├── online-appendix.tex         # Internet Appendix (if applicable)
├── online-appendix.pdf
└── README.md                   # Package inventory
```

### Cover Letter Generation

Template:
```markdown
Dear Editor,

We are pleased to submit our manuscript entitled "{TITLE}" for consideration 
for publication in {JOURNAL}.

{2-3 sentences on what the paper does and its main finding}

Our paper contributes to the literature on {FIELD} by {CONTRIBUTION}. 
We believe this paper will be of interest to the readers of {JOURNAL} 
because {REASON}.

This manuscript has not been published elsewhere and is not under 
consideration by another journal. All authors have approved the 
manuscript and agree with its submission to {JOURNAL}.

{AI USAGE DISCLOSURE: This paper was drafted with the assistance of 
the jf-system academic writing pipeline. All data analysis, interpretation, 
and conclusions are the authors' own work. All references have been 
independently verified.}

Sincerely,
{AUTHORS}
```

### Pre-Submission Checklist

```
□ All [NEEDS] and [TO BE FILLED] placeholders resolved
□ All references verified and .bib entries complete
□ All figures included and referenced in text
□ All tables formatted and cross-referenced
□ Abstract within word limit
□ Paper length within journal limits
□ LaTeX compiles without errors
□ PDF renders correctly
□ Word version formatted correctly
□ Cover letter drafted
□ AI usage disclosure included
□ All authors have reviewed final version
```

---

## Journal-Specific Formatting Rules

### JF (Journal of Finance)

- Abstract: ≤ 150 words
- No citations in abstract
- ALL CAPS for section headers
- Footnotes at bottom of page
- Tables and figures at end (or embedded per author preference)
- Reference style: Author (Year) in text, alphabetical bibliography

### JFE (Journal of Financial Economics)

- Abstract: ≤ 150 words
- JEL classification codes required
- Keywords after abstract
- Numbered sections
- Tables and figures embedded in text

### AER (American Economic Review)

- Abstract: ≤ 150 words
- JEL codes mandatory
- Structured format: I. Introduction, II. ..., etc.
- Data availability statement required
- Online appendix for additional materials

---

## Usage

```
# Full finalize
jf-finalize: 定稿 paper-<slug>

# LaTeX only
jf-finalize: 只生成LaTeX paper-<slug>

# Word only
jf-finalize: 只生成Word paper-<slug>

# Check compilation
jf-finalize: 检查编译 paper-<slug>

# Generate cover letter
jf-finalize: 生成投稿信 paper-<slug>
```
