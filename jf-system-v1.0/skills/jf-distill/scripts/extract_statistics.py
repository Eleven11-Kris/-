#!/usr/bin/env python3
"""
jf-distill Phase 3: Statistical Pattern Extraction
Reads all structured paper JSONs + parsed text and computes:
  - Sentence-level statistics per section type
  - Collocation frequencies
  - Connector density
  - Paragraph structure distribution
"""

import json
import os
import re
import csv
from collections import Counter, defaultdict
from pathlib import Path

PARSED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/parsed/")
STRUCTURED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/structured/")
PATTERNS_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/patterns/statistical/")

# ─── Hedging & Connector Word Lists ─────────────────────────────
HEDGING_WORDS = {
    'speculative': ['possible', 'might', 'may', 'could', 'potentially', 'perhaps', 'cannot rule out'],
    'suggestive': ['suggest', 'consistent with', 'indicative of', 'point toward', 'appears to'],
    'strong': ['we find', 'our results show', 'the evidence indicates', 'we document', 'we estimate'],
    'definitive': ['we conclude', 'taken together', 'the evidence establishes', 'clearly']
}

CONNECTORS = ['however', 'therefore', 'thus', 'hence', 'moreover', 'furthermore',
              'additionally', 'consequently', 'accordingly', 'nevertheless', 'nonetheless',
              'in contrast', 'on the other hand', 'in addition', 'as a result']

SENTENCE_OPENERS = ['We', 'The', 'This', 'Our', 'These', 'In', 'To', 'For', 'A', 'An',
                    'It', 'However', 'Thus', 'Therefore', 'Moreover', 'Furthermore',
                    'First', 'Second', 'Third', 'Finally', 'Importantly', 'Notably']

SECTION_TYPES = ['Introduction', 'Literature Review', 'Hypothesis Development', 'Data',
                 'Methodology', 'Results', 'Robustness', 'Mechanism', 'Discussion',
                 'Conclusion', 'Preamble', 'References', 'Appendix']


def split_sentences(text):
    """Simple sentence splitter for academic text."""
    # Split on .!? followed by space and capital letter or newline
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
    return [s.strip() for s in sentences if len(s.strip().split()) >= 3]


def count_words(text):
    return len(text.split())


def extract_sentence_stats(text):
    """Extract sentence-level statistics."""
    sentences = split_sentences(text)
    lengths = [count_words(s) for s in sentences]
    if not lengths:
        return None

    # Opening word distribution
    openers = Counter()
    for s in sentences:
        first_word = s.split()[0] if s.split() else ''
        # Normalize: strip common punctuation
        first_word = first_word.strip('"\'(')
        if first_word:
            openers[first_word] += 1

    return {
        'sentence_count': len(lengths),
        'mean_length': sum(lengths) / len(lengths),
        'std_length': (sum((x - sum(lengths)/len(lengths))**2 for x in lengths) / len(lengths)) ** 0.5,
        'min_length': min(lengths),
        'max_length': max(lengths),
        'lengths': lengths,
        'openers': dict(openers.most_common(20))
    }


def extract_collocations(text):
    """Extract verb-noun and adjective-noun collocations."""
    # Simple bigram extraction
    words = text.lower().split()
    bigrams = Counter()
    for i in range(len(words) - 1):
        bigram = f"{words[i]}_{words[i+1]}"
        bigrams[bigram] += 1

    # Filter to likely collocations (both words must be alphabetic, >2 chars)
    filtered = {k: v for k, v in bigrams.items()
                if len(k.split('_')[0]) > 2 and len(k.split('_')[1]) > 2
                and k.split('_')[0].isalpha() and k.split('_')[1].isalpha()}

    return dict(Counter(filtered).most_common(200))


def count_connectors(text):
    """Count connector words per 1000 words."""
    text_lower = text.lower()
    total_words = count_words(text)
    if total_words == 0:
        return {}

    counts = {}
    for conn in CONNECTORS:
        counts[conn] = len(re.findall(r'\b' + re.escape(conn) + r'\b', text_lower))

    total_connectors = sum(counts.values())
    return {
        'total_connectors': total_connectors,
        'density_per_1000': (total_connectors / total_words) * 1000,
        'by_word': counts
    }


def count_hedging(text):
    """Count hedging expressions by category."""
    text_lower = text.lower()
    counts = {}
    for category, words in HEDGING_WORDS.items():
        cat_count = 0
        for word in words:
            cat_count += len(re.findall(r'\b' + re.escape(word) + r'\b', text_lower))
        counts[category] = cat_count
    return counts


def analyze_paragraphs(text):
    """Analyze paragraph structure."""
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip() and len(p.strip()) > 50]
    para_sentence_counts = [len(split_sentences(p)) for p in paragraphs]

    if not para_sentence_counts:
        return None

    extreme_short = sum(1 for c in para_sentence_counts if c <= 3)
    extreme_long = sum(1 for c in para_sentence_counts if c >= 8)
    total = len(para_sentence_counts)

    return {
        'total_paragraphs': total,
        'mean_sentences_per_paragraph': sum(para_sentence_counts) / total,
        'extreme_short_pct': (extreme_short / total) * 100,
        'extreme_long_pct': (extreme_long / total) * 100,
        'extreme_combined_pct': ((extreme_short + extreme_long) / total) * 100
    }


def main():
    os.makedirs(PATTERNS_DIR, exist_ok=True)

    # Collect all valid structured papers
    structured_files = list(Path(STRUCTURED_DIR).glob("*.json"))
    # Filter out batch files and manifest
    structured_files = [f for f in structured_files
                        if not f.name.startswith('batch_') and f.name != 'phase2-manifest.json']

    print(f"Found {len(structured_files)} structured paper files")

    # ─── Aggregated data structures ───
    all_sentence_stats = defaultdict(list)  # section_type -> [stats]
    all_collocations = Counter()
    all_connector_stats = defaultdict(list)  # section_type -> [connector_data]
    all_hedging_stats = defaultdict(list)  # section_type -> [hedging_data]
    all_paragraph_stats = defaultdict(list)  # section_type -> [para_stats]

    paper_stats = []  # per-paper summary

    processed = 0
    for sf in structured_files:
        try:
            with open(sf, 'r') as f:
                paper_data = json.load(f)
        except:
            continue

        if paper_data.get('status') != 'success':
            continue

        paper_id = paper_data['paper_id']
        sections_path = os.path.join(PARSED_DIR, paper_id, 'sections.json')

        if not os.path.exists(sections_path):
            continue

        try:
            with open(sections_path, 'r') as f:
                sections = json.load(f)
        except:
            continue

        # Paper-level stats
        paper_connectors = Counter()
        paper_hedging = Counter()
        paper_para_stats = []

        for section_name, section_text in sections.items():
            if len(section_text) < 100:
                continue

            # Sentence stats
            sent_stats = extract_sentence_stats(section_text)
            if sent_stats:
                all_sentence_stats[section_name].append(sent_stats)

            # Collocations (paper-level)
            colloc = extract_collocations(section_text)
            all_collocations.update(colloc)

            # Connectors
            conn = count_connectors(section_text)
            all_connector_stats[section_name].append(conn)
            for word, cnt in conn.get('by_word', {}).items():
                paper_connectors[word] += cnt

            # Hedging
            hedg = count_hedging(section_text)
            all_hedging_stats[section_name].append(hedg)
            for cat, cnt in hedg.items():
                paper_hedging[cat] += cnt

            # Paragraphs
            para = analyze_paragraphs(section_text)
            if para:
                all_paragraph_stats[section_name].append(para)
                paper_para_stats.append(para)

        processed += 1
        if processed % 500 == 0:
            print(f"  Processed {processed}/{len(structured_files)} papers")

    print(f"Processed {processed} papers")

    # ─── Output 1: Sentence-level statistics ───
    print("\nWriting sentence statistics...")
    with open(os.path.join(PATTERNS_DIR, 'sentence_stats.json'), 'w') as f:
        output = {}
        for section, stats_list in all_sentence_stats.items():
            if len(stats_list) < 10:
                continue
            lengths_all = []
            openers_all = Counter()
            for s in stats_list:
                lengths_all.extend(s['lengths'])
                openers_all.update(s['openers'])

            mean_len = sum(lengths_all) / len(lengths_all)
            std_len = (sum((x - mean_len)**2 for x in lengths_all) / len(lengths_all)) ** 0.5

            output[section] = {
                'paper_count': len(stats_list),
                'total_sentences': len(lengths_all),
                'mean_sentence_length': round(mean_len, 1),
                'std_sentence_length': round(std_len, 1),
                'min_length': min(lengths_all),
                'max_length': max(lengths_all),
                'top_openers': dict(openers_all.most_common(15))
            }
        json.dump(output, f, indent=2)

    # ─── Output 2: Collocations ───
    print("Writing collocation frequencies...")
    with open(os.path.join(PATTERNS_DIR, 'collocations.csv'), 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['bigram', 'frequency'])
        for bigram, freq in all_collocations.most_common(500):
            writer.writerow([bigram, freq])

    # ─── Output 3: Connector density ───
    print("Writing connector density...")
    with open(os.path.join(PATTERNS_DIR, 'connector_density.json'), 'w') as f:
        output = {}
        for section, conn_list in all_connector_stats.items():
            if len(conn_list) < 10:
                continue
            avg_density = sum(c['density_per_1000'] for c in conn_list) / len(conn_list)
            # Aggregate by-word counts
            word_totals = Counter()
            for c in conn_list:
                word_totals.update(c.get('by_word', {}))
            output[section] = {
                'paper_count': len(conn_list),
                'avg_density_per_1000': round(avg_density, 2),
                'top_connectors': dict(word_totals.most_common(10))
            }
        json.dump(output, f, indent=2)

    # ─── Output 4: Hedging analysis ───
    print("Writing hedging analysis...")
    with open(os.path.join(PATTERNS_DIR, 'hedging.json'), 'w') as f:
        output = {}
        for section, hedg_list in all_hedging_stats.items():
            if len(hedg_list) < 10:
                continue
            avg_by_cat = {}
            for cat in HEDGING_WORDS:
                avg_by_cat[cat] = sum(h.get(cat, 0) for h in hedg_list) / len(hedg_list)
            output[section] = {
                'paper_count': len(hedg_list),
                'avg_counts': avg_by_cat
            }
        json.dump(output, f, indent=2)

    # ─── Output 5: Paragraph structure ───
    print("Writing paragraph structure...")
    with open(os.path.join(PATTERNS_DIR, 'paragraph_structure.json'), 'w') as f:
        output = {}
        for section, para_list in all_paragraph_stats.items():
            if len(para_list) < 10:
                continue
            avg_extreme = sum(p['extreme_combined_pct'] for p in para_list) / len(para_list)
            avg_short = sum(p['extreme_short_pct'] for p in para_list) / len(para_list)
            avg_long = sum(p['extreme_long_pct'] for p in para_list) / len(para_list)
            output[section] = {
                'paper_count': len(para_list),
                'avg_extreme_combined_pct': round(avg_extreme, 1),
                'avg_extreme_short_pct': round(avg_short, 1),
                'avg_extreme_long_pct': round(avg_long, 1)
            }
        json.dump(output, f, indent=2)

    print(f"\nPhase 3 complete! Output in: {PATTERNS_DIR}")


if __name__ == '__main__':
    main()
