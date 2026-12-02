#!/usr/bin/env python3
"""
jf-distill Phase 1: Batch PDF Text Extraction
Extracts text, metadata, sections, tables, and bibliography from finance PDFs.
Uses pymupdf (fitz) for text extraction.
"""

import fitz
import json
import os
import re
import sys
import hashlib
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from typing import Optional

# ─── Configuration ───────────────────────────────────────────────
INPUT_DIR = os.path.expanduser("~/Desktop/论文文献/")
OUTPUT_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/parsed/")
WORKERS = 8  # parallel workers
MIN_TEXT_LENGTH = 500  # skip papers with less text (likely scanned images)

# ─── Section Header Patterns ─────────────────────────────────────
# Ordered from most specific to most general to avoid mis-matches
SECTION_PATTERNS = [
    (r'(?i)^\s*(?:I[. ])?Introduction\s*$', 'Introduction'),
    (r'(?i)^\s*(?:II[. ]|2[. ])?\s*(?:Literature\s+Review|Related\s+Literature|Background)\s*$', 'Literature Review'),
    (r'(?i)^\s*(?:III[. ]|3[. ])?\s*(?:Hypothesis|Hypotheses|Theoretical\s+Framework|Conceptual\s+Framework)\s*$', 'Hypothesis Development'),
    (r'(?i)^\s*(?:IV[. ]|4[. ])?\s*(?:Data|Sample|Data\s+and\s+Sample|Data\s+Description|Sample\s+Selection)\s*$', 'Data'),
    (r'(?i)^\s*(?:V[. ]|5[. ])?\s*(?:Methodology|Methods|Empirical\s+Strategy|Identification|Research\s+Design|Econometric\s+Framework)\s*$', 'Methodology'),
    (r'(?i)^\s*(?:VI[. ]|6[. ])?\s*(?:Results|Empirical\s+Results|Main\s+Results|Baseline\s+Results)\s*$', 'Results'),
    (r'(?i)^\s*(?:VII[. ]|7[. ])?\s*(?:Robustness|Robustness\s+Checks|Robustness\s+Tests|Sensitivity|Additional\s+Tests)\s*$', 'Robustness'),
    (r'(?i)^\s*(?:VIII[. ]|8[. ])?\s*(?:Mechanism|Channels|Economic\s+Mechanism|Underlying\s+Mechanism)\s*$', 'Mechanism'),
    (r'(?i)^\s*(?:IX[. ]|9[. ])?\s*(?:Discussion|Alternative\s+Explanations|Extensions)\s*$', 'Discussion'),
    (r'(?i)^\s*(?:X[. ]|10[. ])?\s*(?:Conclusion|Summary|Concluding\s+Remarks)\s*$', 'Conclusion'),
    (r'(?i)^\s*References\s*$', 'References'),
    (r'(?i)^\s*Appendix\s*$', 'Appendix'),
]

# ─── Journal Identifier Patterns ─────────────────────────────────
JOURNAL_PATTERNS = [
    (r'Journal\s+of\s+Finance', 'JF'),
    (r'THE JOURNAL OF FINANCE', 'JF'),
    (r'Journal\s+of\s+Financial\s+Economics', 'JFE'),
    (r'Review\s+of\s+Financial\s+Studies', 'RFS'),
    (r'Journal\s+of\s+Accounting\s+Research', 'JAR'),
    (r'Journal\s+of\s+Accounting\s+and\s+Economics', 'JAE'),
    (r'American\s+Economic\s+Review', 'AER'),
    (r'Journal\s+of\s+Political\s+Economy', 'JPE'),
    (r'Econometrica', 'Econometrica'),
    (r'Quarterly\s+Journal\s+of\s+Economics', 'QJE'),
    (r'Review\s+of\s+Economic\s+Studies', 'REStud'),
    (r'Journal\s+of\s+Economic\s+Surveys', 'JES'),
    (r'Accounting\s+Review', 'AR'),
    (r'Contemporary\s+Accounting\s+Research', 'CAR'),
    (r'Journal\s+of\s+Monetary\s+Economics', 'JME'),
]


@dataclass
class PaperMeta:
    title: str = ""
    authors: list = field(default_factory=list)
    year: Optional[int] = None
    journal: str = ""
    doi: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""


@dataclass
class TableInfo:
    table_id: str = ""
    caption: str = ""
    raw_text: str = ""
    page_num: int = 0


def generate_paper_id(filepath: str) -> str:
    """Generate a stable paper ID from filename + year folder."""
    p = Path(filepath)
    year_dir = p.parent.name
    stem = p.stem
    # Truncate long filenames
    if len(stem) > 50:
        stem = stem[:50]
    return f"{year_dir}_{stem}"


def extract_meta_from_text(text: str, filepath: str, doc_meta: dict) -> PaperMeta:
    """Extract metadata from first page text and PDF metadata."""
    meta = PaperMeta()
    lines = text.strip().split('\n')

    # Try PDF metadata first
    if doc_meta.get('title'):
        meta.title = doc_meta['title'].strip()

    # Year from parent directory
    p = Path(filepath)
    year_dir = p.parent.name
    if year_dir.isdigit():
        meta.year = int(year_dir)

    # Scan first 30 lines for journal, title, authors
    in_abstract = False
    author_lines = []

    for i, line in enumerate(lines[:40]):
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Detect journal
        for pattern, journal_name in JOURNAL_PATTERNS:
            if re.search(pattern, line_stripped, re.IGNORECASE):
                meta.journal = journal_name
                break

        # Title: the line right after journal header, before "ABSTRACT" or authors
        # Usually the longest non-header line on page 1
        if i >= 2 and not meta.title and len(line_stripped) > 20:
            if not any(kw in line_stripped.upper() for kw in
                       ['ABSTRACT', 'JOURNAL', 'VOL.', 'NO.', 'DOI:', '©', 'http']):
                meta.title = line_stripped

        # Detect abstract boundary
        if re.match(r'(?i)^\s*ABSTRACT\s*$', line_stripped):
            in_abstract = True

        # Authors: often the line before abstract, or with affiliations
        if re.search(r'(?i)(university|school|college|department|federal\s+reserve|NBER|CEPR)', line_stripped):
            # Previous non-empty line might be author name
            for j in range(i - 1, max(0, i - 5), -1):
                cand = lines[j].strip()
                if cand and not any(kw in cand.upper() for kw in
                                    ['ABSTRACT', 'JOURNAL', 'VOL.', 'DOI:', '©']):
                    if 3 < len(cand) < 100 and not cand.startswith('http'):
                        author_lines.append(cand)

    # If no journal detected from text, try filename heuristics
    if not meta.journal:
        stem = Path(filepath).stem.lower()
        if 'jofi' in stem or '1540-6261' in stem or '0022-1082' in stem:
            meta.journal = 'JF'

    if author_lines:
        # Simple heuristic: join lines, split by "and" or ","
        author_text = ' '.join(author_lines)
        # Remove affiliation parts
        author_text = re.sub(r'\([^)]*\)', '', author_text)  # remove parentheticals
        meta.authors = [a.strip() for a in re.split(r',\s*(?:and\s*)?|;\s*', author_text)
                        if a.strip() and len(a.strip()) > 3]

    return meta


def extract_sections(text: str) -> dict:
    """Split paper text into sections using header patterns."""
    lines = text.split('\n')
    sections = {}
    current_section = 'Preamble'
    current_text = []
    section_boundaries = []

    # Find all section boundaries
    for i, line in enumerate(lines):
        line_stripped = line.strip()
        for pattern, section_name in SECTION_PATTERNS:
            if re.match(pattern, line_stripped):
                if len(line_stripped) < 60:  # likely a header, not a full sentence
                    section_boundaries.append((i, section_name))
                    break

    # Sort by line number
    section_boundaries.sort(key=lambda x: x[0])

    # Split text
    prev_idx = 0
    prev_name = 'Preamble'
    for idx, name in section_boundaries:
        section_text = '\n'.join(lines[prev_idx:idx]).strip()
        if section_text:
            sections[prev_name] = section_text
        prev_idx = idx
        prev_name = name

    # Last section
    remaining = '\n'.join(lines[prev_idx:]).strip()
    if remaining:
        sections[prev_name] = remaining

    return sections


def extract_tables_from_text(text: str) -> list:
    """Extract table-like text blocks."""
    tables = []
    lines = text.split('\n')
    in_table = False
    table_lines = []
    table_count = 0
    current_caption = ""

    for i, line in enumerate(lines):
        line_stripped = line.strip()

        # Table caption detection
        if re.match(r'(?i)^\s*(Table|TABLE)\s+(?:[IVXLCDM]+\b|\d+)', line_stripped):
            if in_table and table_lines:
                tables.append(TableInfo(
                    table_id=f"table_{table_count}",
                    caption=current_caption,
                    raw_text='\n'.join(table_lines),
                    page_num=0
                ).__dict__)
                table_count += 1
            current_caption = line_stripped
            table_lines = []
            in_table = True
            continue

        if in_table:
            # Detect end of table (blank line followed by non-table text)
            if not line_stripped and table_lines:
                # Peek ahead
                for j in range(i + 1, min(i + 5, len(lines))):
                    next_line = lines[j].strip()
                    if next_line and not re.match(r'^[\d\s\-().,*/†+%$≤≥<>]', next_line):
                        if not re.match(r'(?i)^(Note|Standard|t\-stat|p\-value|Robust|Cluster)', next_line):
                            tables.append(TableInfo(
                                table_id=f"table_{table_count}",
                                caption=current_caption,
                                raw_text='\n'.join(table_lines),
                                page_num=0
                            ).__dict__)
                            table_count += 1
                            in_table = False
                            table_lines = []
                            break
            if in_table:
                table_lines.append(line)

    # Don't miss last table
    if in_table and table_lines:
        tables.append(TableInfo(
            table_id=f"table_{table_count}",
            caption=current_caption,
            raw_text='\n'.join(table_lines),
            page_num=0
        ).__dict__)

    return tables


def extract_bibliography(sections: dict) -> list:
    """Extract reference entries from the References section."""
    refs = []
    ref_text = sections.get('References', '')
    if not ref_text:
        return refs

    # Split references by common patterns
    # Many papers use [1], [2] or just newline-separated entries
    lines = ref_text.split('\n')
    current_ref = []

    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            if current_ref:
                refs.append(' '.join(current_ref))
                current_ref = []
            continue

        # New reference detection: starts with author pattern or bracket number
        if re.match(r'^\[?\d+\]?\s*[A-Z]', line_stripped) or \
           re.match(r'^[A-Z][a-z]+,\s+[A-Z]\.', line_stripped):
            if current_ref:
                refs.append(' '.join(current_ref))
            current_ref = [line_stripped]
        else:
            if current_ref:
                current_ref.append(line_stripped)

    if current_ref:
        refs.append(' '.join(current_ref))

    return refs


def process_single_pdf(filepath: str) -> dict:
    """Process one PDF and return structured output."""
    paper_id = generate_paper_id(filepath)
    result = {
        'paper_id': paper_id,
        'filepath': filepath,
        'status': 'error',
        'error': None
    }

    try:
        doc = fitz.open(filepath)

        # Extract full text
        full_text_parts = []
        for page in doc:
            full_text_parts.append(page.get_text())

        full_text = '\n'.join(full_text_parts)

        if len(full_text) < MIN_TEXT_LENGTH:
            result['status'] = 'skipped'
            result['error'] = f'Text too short ({len(full_text)} chars), likely scanned image'
            doc.close()
            return result

        # Extract metadata
        meta = extract_meta_from_text(full_text_parts[0] if full_text_parts else '',
                                      filepath, doc.metadata)
        doc.close()

        # Split into sections
        sections = extract_sections(full_text)

        # Extract tables
        tables = extract_tables_from_text(full_text)

        # Extract bibliography
        bibliography = extract_bibliography(sections)

        # Write outputs
        out_dir = os.path.join(OUTPUT_DIR, paper_id)
        os.makedirs(out_dir, exist_ok=True)

        # full.txt
        with open(os.path.join(out_dir, 'full.txt'), 'w', encoding='utf-8') as f:
            f.write(full_text)

        # meta.json
        with open(os.path.join(out_dir, 'meta.json'), 'w', encoding='utf-8') as f:
            json.dump(asdict(meta), f, ensure_ascii=False, indent=2)

        # sections.json
        with open(os.path.join(out_dir, 'sections.json'), 'w', encoding='utf-8') as f:
            json.dump(sections, f, ensure_ascii=False, indent=2)

        # tables.json
        with open(os.path.join(out_dir, 'tables.json'), 'w', encoding='utf-8') as f:
            json.dump(tables, f, ensure_ascii=False, indent=2)

        # bib.json
        with open(os.path.join(out_dir, 'bib.json'), 'w', encoding='utf-8') as f:
            json.dump(bibliography, f, ensure_ascii=False, indent=2)

        result['status'] = 'success'
        result['paper_id'] = paper_id
        result['title'] = meta.title
        result['journal'] = meta.journal
        result['year'] = meta.year
        result['sections'] = list(sections.keys())
        result['text_length'] = len(full_text)
        result['num_tables'] = len(tables)
        result['num_refs'] = len(bibliography)

    except Exception as e:
        result['status'] = 'error'
        result['error'] = str(e)

    return result


def main():
    # Collect all PDFs
    pdf_files = []
    for root, dirs, files in os.walk(INPUT_DIR):
        for f in files:
            if f.lower().endswith('.pdf'):
                pdf_files.append(os.path.join(root, f))

    print(f"Found {len(pdf_files)} PDF files")
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Workers: {WORKERS}")
    print()

    # Process in parallel
    results = []
    successful = 0
    skipped = 0
    errors = 0

    with ProcessPoolExecutor(max_workers=WORKERS) as executor:
        futures = {executor.submit(process_single_pdf, fp): fp for fp in pdf_files}

        for i, future in enumerate(as_completed(futures)):
            fp = futures[future]
            try:
                r = future.result()
                results.append(r)
                if r['status'] == 'success':
                    successful += 1
                elif r['status'] == 'skipped':
                    skipped += 1
                else:
                    errors += 1

                if (i + 1) % 100 == 0:
                    print(f"  Progress: {i+1}/{len(pdf_files)} "
                          f"(ok:{successful} skip:{skipped} err:{errors})")

            except Exception as e:
                errors += 1
                results.append({'filepath': fp, 'status': 'error', 'error': str(e)})

    # Summary
    print(f"\n{'='*60}")
    print(f"Phase 1 Complete: {len(pdf_files)} PDFs processed")
    print(f"  Success: {successful}")
    print(f"  Skipped (too short): {skipped}")
    print(f"  Errors: {errors}")

    # Save manifest
    manifest_path = os.path.join(OUTPUT_DIR, 'manifest.json')
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump({
            'total': len(pdf_files),
            'successful': successful,
            'skipped': skipped,
            'errors': errors,
            'results': results
        }, f, ensure_ascii=False, indent=2)

    print(f"Manifest saved to: {manifest_path}")

    # Print error details if any
    if errors > 0:
        print(f"\nError details:")
        for r in results:
            if r.get('status') == 'error':
                print(f"  {r.get('filepath', 'unknown')}: {r.get('error', 'unknown')}")


if __name__ == '__main__':
    main()
