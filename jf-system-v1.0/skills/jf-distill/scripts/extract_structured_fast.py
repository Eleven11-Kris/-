#!/usr/bin/env python3
"""
jf-distill Phase 2 (Fast): Python-based structured metadata extraction.
Uses meta.json + sections.json from Phase 1 to do a first-pass extraction
without agent involvement. Agents can then fill in gaps for uncertain cases.
"""

import json
import os
import re
from pathlib import Path

PARSED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/parsed/")
STRUCTURED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/structured/")

# ─── Domain classification keywords ──────────────────────────────
DOMAIN_KEYWORDS = {
    'Corporate Finance': [
        'merger', 'acquisition', 'takeover', 'capital structure', 'leverage', 'payout',
        'dividend', 'share repurchase', 'CEO', 'executive compensation', 'board',
        'corporate governance', 'shareholder', 'activism', 'proxy', 'IPO',
        'venture capital', 'private equity', 'spin-off', 'divestiture',
        'investment', 'cash holding', 'corporate investment', 'firm investment'
    ],
    'Asset Pricing': [
        'return', 'risk premium', 'factor model', 'CAPM', 'FF', 'Fama-French',
        'momentum', 'anomaly', 'cross-section', 'expected return', 'discount rate',
        'beta', 'volatility', 'asset pricing', 'stock return', 'bond return',
        'predictability', 'portfolio', 'alpha', 'pricing kernel', 'stochastic discount'
    ],
    'Banking': [
        'bank', 'lending', 'loan', 'deposit', 'credit', 'mortgage', 'financial intermediation',
        'shadow bank', 'securitization', 'repo', 'interbank', 'central bank',
        'bank regulation', 'Basel', 'capital requirement', 'liquidity', 'deposit insurance',
        'syndicated loan', 'bank run', 'financial crisis'
    ],
    'Macro-Finance': [
        'monetary policy', 'fiscal policy', 'GDP', 'inflation', 'business cycle',
        'recession', 'unemployment', 'federal reserve', 'ECB', 'interest rate',
        'exchange rate', 'sovereign debt', 'systemic risk', 'macroprudential',
        'DSGE', 'VAR', 'transmission mechanism'
    ],
    'Household Finance': [
        'household', 'consumer', 'individual investor', 'retirement', 'saving',
        'consumption', 'mortgage', 'credit card', 'student loan', 'financial literacy',
        'portfolio choice', 'house finance', 'personal finance'
    ],
    'Behavioral Finance': [
        'behavioral', 'bias', 'overconfidence', 'sentiment', 'attention',
        'limits to arbitrage', 'noise trader', 'disposition effect', 'herding',
        'psychological', 'cognitive', 'overreaction', 'underreaction'
    ],
    'Market Microstructure': [
        'liquidity', 'bid-ask', 'spread', 'market maker', 'high-frequency trading',
        'order flow', 'price impact', 'market quality', 'trading volume',
        'transaction cost', 'information asymmetry', 'adverse selection'
    ],
    'International Finance': [
        'exchange rate', 'capital flow', 'international', 'cross-border', 'foreign',
        'sovereign', 'currency', 'trade', 'global', 'emerging market', 'carry trade'
    ],
    'Accounting': [
        'earnings', 'disclosure', 'audit', 'accounting', 'financial reporting',
        'accrual', 'earnings management', 'analyst forecast', 'information quality'
    ]
}

# ─── Method classification keywords ──────────────────────────────
METHOD_KEYWORDS = {
    'DID': ['difference-in-difference', 'difference in difference', 'diff-in-diff',
            'staggered', 'parallel trend', 'treatment and control', 'natural experiment',
            'policy change', 'regulatory change', 'DID'],
    'IV': ['instrumental variable', 'instrument', '2SLS', 'two-stage',
           'endogenous', 'IV', 'exclusion restriction', 'first stage'],
    'RDD': ['regression discontinuity', 'RDD', 'cutoff', 'threshold', 'RD design'],
    'Event Study': ['event study', 'abnormal return', 'CAR', 'BHAR', 'event window',
                    'cumulative abnormal'],
    'Structural Estimation': ['structural', 'calibrat', 'maximum likelihood', 'GMM',
                              'dynamic model', 'equilibrium model', 'estimated model'],
    'Field Experiment': ['field experiment', 'randomized control', 'RCT', 'treatment group'],
    'Lab Experiment': ['laboratory experiment', 'lab experiment', 'experimental economics'],
    'Machine Learning': ['machine learning', 'neural network', 'random forest', 'LASSO',
                          'ML', 'deep learning', 'NLP', 'textual analysis'],
    'Theory Model': ['model', 'proposition', 'lemma', 'theorem', 'equilibrium',
                     'proof', 'theoretical', 'we model'],
    'Survey': ['survey', 'questionnaire', 'respondent']
}


def classify_domain(text):
    """Classify paper domain based on keyword frequency in text."""
    text_lower = text.lower()
    scores = {}
    for domain, keywords in DOMAIN_KEYWORDS.items():
        score = sum(text_lower.count(kw.lower()) for kw in keywords)
        if score > 0:
            scores[domain] = score

    if not scores:
        return 'Other'
    return max(scores, key=scores.get)


def classify_method(text):
    """Classify method based on keyword frequency."""
    text_lower = text.lower()
    scores = {}
    for method, keywords in METHOD_KEYWORDS.items():
        score = sum(text_lower.count(kw.lower()) for kw in keywords)
        if score > 0:
            scores[method] = score

    if not scores:
        return 'Reduced-form Regression'
    return max(scores, key=scores.get)


def extract_abstract(text):
    """Extract abstract text."""
    # Look for ABSTRACT marker
    for marker in ['ABSTRACT', 'Abstract']:
        idx = text.find(marker)
        if idx >= 0:
            abstract_text = text[idx:idx + 2000]  # first 2000 chars after ABSTRACT
            # Try to find end of abstract (double line break or Introduction)
            end_markers = ['Introduction', 'I.', '1.']
            end_idx = len(abstract_text)
            for em in end_markers:
                ei = abstract_text[100:].find(f'\n{em}')  # skip the word ABSTRACT itself
                if 100 < ei < end_idx:
                    end_idx = ei + 100
            return abstract_text[100:end_idx].strip()[:500]
    return ''


def main():
    os.makedirs(STRUCTURED_DIR, exist_ok=True)

    # Get all successfully parsed papers
    parsed_dirs = [d for d in os.listdir(PARSED_DIR)
                   if os.path.isdir(os.path.join(PARSED_DIR, d)) and d != 'batches']

    # Filter: only process papers without existing structured output
    processed = 0
    skipped_existing = 0
    errors = 0

    for paper_id in parsed_dirs:
        out_path = os.path.join(STRUCTURED_DIR, f"{paper_id}.json")
        if os.path.exists(out_path):
            skipped_existing += 1
            continue

        try:
            # Read meta
            meta_path = os.path.join(PARSED_DIR, paper_id, 'meta.json')
            with open(meta_path, 'r') as f:
                meta = json.load(f)

            # Read sections
            sections_path = os.path.join(PARSED_DIR, paper_id, 'sections.json')
            with open(sections_path, 'r') as f:
                sections = json.load(f)

            # Read full text (first 50000 chars for classification)
            full_path = os.path.join(PARSED_DIR, paper_id, 'full.txt')
            with open(full_path, 'r') as f:
                full_text = f.read(50000)

            # Classify
            domain = classify_domain(full_text)
            method = classify_method(full_text)
            abstract = extract_abstract(full_text)

            # Section word counts
            section_structure = {}
            for sec_name, sec_text in sections.items():
                wc = len(sec_text.split())
                if wc > 50:
                    section_structure[sec_name] = wc

            # Build output
            output = {
                'paper_id': paper_id,
                'status': 'success',
                'meta': {
                    'title': meta.get('title', ''),
                    'authors': meta.get('authors', []),
                    'year': meta.get('year'),
                    'journal': meta.get('journal', 'JF'),
                    'doi': meta.get('doi', '')
                },
                'tags': {
                    'domain': domain,
                    'method': method,
                    'data_sources': []
                },
                'research_question': '',
                'core_finding': '',
                'identification': '',
                'data_description': {
                    'sample_period': '',
                    'sample_size': '',
                    'unit': 'firm-year',
                    'key_variables': []
                },
                'section_structure': section_structure,
                'contribution_type': 'empirical' if method != 'Theory Model' else 'theoretical',
                'abstract': abstract
            }

            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump(output, f, ensure_ascii=False, indent=2)

            processed += 1
            if processed % 500 == 0:
                print(f"  Progress: {processed} papers processed ({skipped_existing} skipped)")

        except Exception as e:
            errors += 1

    print(f"\nPhase 2 (Fast) Complete:")
    print(f"  Newly processed: {processed}")
    print(f"  Already existed: {skipped_existing}")
    print(f"  Errors: {errors}")
    print(f"  Total: {processed + skipped_existing}")


if __name__ == '__main__':
    main()
