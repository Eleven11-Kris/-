#!/usr/bin/env python3
"""
jf-distill Phase 5b: Merge semantic agent outputs into jf-knowledge/
Reads Phase 4 semantic JSON outputs and enriches the knowledge base Mardown files
with verbatim examples, pattern descriptions, and usage guidance.
"""

import json
import os
from pathlib import Path

PATTERNS_SEMANTIC = os.path.expanduser("~/ai-skills/jf-system/distill-output/patterns/semantic/")
KNOWLEDGE_DIR = os.path.expanduser("~/ai-skills/jf-system/jf-knowledge/")


def load_json(path):
    if os.path.exists(path):
        with open(path, 'r') as f:
            return json.load(f)
    return None


def merge_intro_patterns():
    """Merge introduction patterns into sentence-templates."""
    data = load_json(os.path.join(PATTERNS_SEMANTIC, 'introduction-patterns.json'))
    if not data:
        print("  ⚠️ introduction-patterns.json not found")
        return

    # Update introduction-opening.md
    md_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'introduction-opening.md')
    json_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'introduction-opening.json')

    existing_md = ""
    existing_json = {}
    if os.path.exists(md_path):
        with open(md_path, 'r') as f:
            existing_md = f.read()
    if os.path.exists(json_path):
        with open(json_path, 'r') as f:
            existing_json = json.load(f)

    # Build semantic section
    semantic_md = "\n\n## Opening Strategies (Agent-Extracted)\n\n"
    semantic_md += f"Based on analysis of {data.get('papers_analyzed', '?')} papers.\n\n"

    strategies = data.get('opening_strategies', {})
    for name, info in sorted(strategies.items(), key=lambda x: -x[1].get('count', 0)):
        count = info.get('count', 0)
        pct = count / data.get('papers_analyzed', 1) * 100
        semantic_md += f"### {name.replace('_', ' ').title()} ({count} papers, {pct:.0f}%)\n\n"
        for ex in info.get('examples', [])[:3]:
            semantic_md += f"> {ex}\n\n"

    # Also update research-question.md
    rq_md_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'research-question.md')
    rq_semantic = "\n\n## Research Question Phrasings (Agent-Extracted)\n\n"
    rq_patterns = data.get('research_question_phrasings', {})
    for name, info in sorted(rq_patterns.items(), key=lambda x: -x[1].get('count', 0)):
        rq_semantic += f"### {name.replace('_', ' ').title()} ({info.get('count', 0)} papers)\n\n"
        for ex in info.get('examples', [])[:3]:
            rq_semantic += f"> {ex}\n\n"

    # Update contribution.md
    contrib_md_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'contribution.md')
    contrib_semantic = "\n\n## Contribution Framings (Agent-Extracted)\n\n"
    contrib_patterns = data.get('contribution_framings', {})
    for name, info in sorted(contrib_patterns.items(), key=lambda x: -x[1].get('count', 0)):
        contrib_semantic += f"### {name.replace('_', ' ').title()} ({info.get('count', 0)} papers)\n\n"
        for ex in info.get('examples', [])[:3]:
            contrib_semantic += f"> {ex}\n\n"

    # Write updated files
    for path, content in [(md_path, existing_md + semantic_md),
                           (rq_md_path, (open(rq_md_path).read() if os.path.exists(rq_md_path) else '') + rq_semantic),
                           (contrib_md_path, (open(contrib_md_path).read() if os.path.exists(contrib_md_path) else '') + contrib_semantic)]:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(content)

    # Update JSON
    existing_json['opening_strategies'] = strategies
    existing_json['research_question_phrasings'] = rq_patterns
    existing_json['contribution_framings'] = contrib_patterns
    existing_json['papers_analyzed'] = data.get('papers_analyzed', 0)
    with open(json_path, 'w') as f:
        json.dump(existing_json, f, indent=2)

    print(f"  ✅ Introduction patterns merged ({len(strategies)} strategies)")


def merge_results_patterns():
    """Merge results reporting patterns."""
    data = load_json(os.path.join(PATTERNS_SEMANTIC, 'results-patterns.json'))
    if not data:
        print("  ⚠️ results-patterns.json not found")
        return

    md_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'results-reporting.md')
    json_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', 'results-reporting.json')

    semantic_md = f"\n\n## Reporting Patterns (Agent-Extracted from {data.get('papers_analyzed', '?')} papers)\n\n"

    for section_key in ['first_result_introductions', 'coefficient_templates',
                         'economic_magnitude_phrases', 'table_reference_patterns']:
        section_data = data.get(section_key, [])
        if not section_data:
            continue
        section_name = section_key.replace('_', ' ').title()
        semantic_md += f"### {section_name}\n\n"
        for item in section_data[:10]:
            pattern = item.get('pattern', '') if isinstance(item, dict) else str(item)
            count = item.get('count', 0) if isinstance(item, dict) else 0
            examples = item.get('examples', []) if isinstance(item, dict) else []
            if count:
                semantic_md += f"- **({count} papers)** {pattern}\n"
            else:
                semantic_md += f"- {pattern}\n"
            for ex in examples[:2]:
                semantic_md += f"  > {ex}\n"
        semantic_md += "\n"

    if os.path.exists(md_path):
        with open(md_path, 'a') as f:
            f.write(semantic_md)

    # Update JSON
    existing_json = {}
    if os.path.exists(json_path):
        with open(json_path, 'r') as f:
            existing_json = json.load(f)
    existing_json.update(data)
    with open(json_path, 'w') as f:
        json.dump(existing_json, f, indent=2)

    print(f"  ✅ Results patterns merged")


def merge_paragraph_archetypes():
    """Merge paragraph archetypes."""
    data = load_json(os.path.join(PATTERNS_SEMANTIC, 'paragraph-archetypes.json'))
    if not data:
        print("  ⚠️ paragraph-archetypes.json not found")
        return

    # Write each archetype as its own markdown file
    for archetype in data.get('archetypes', []):
        name = archetype.get('name', 'unknown').replace(' ', '-').lower()
        md_path = os.path.join(KNOWLEDGE_DIR, 'paragraph-patterns', f'{name}.md')

        content = f"# {archetype.get('name', 'Unknown Pattern').title()}\n\n"
        content += f"**Structure**: {' → '.join(archetype.get('structure', []))}\n\n"
        content += f"**Frequency**: {archetype.get('frequency_pct', '?')}% of analyzed papers\n\n"
        content += f"**Common in**: {', '.join(archetype.get('common_in_sections', []))}\n\n"
        content += "## Description\n\n"
        content += f"{archetype.get('description', '')}\n\n"
        content += "## Examples\n\n"
        for ex in archetype.get('examples', [])[:5]:
            pid = ex.get('paper_id', 'unknown')
            text = ex.get('text', '')
            content += f"### From {pid}\n\n> {text}\n\n"

        os.makedirs(os.path.dirname(md_path), exist_ok=True)
        with open(md_path, 'w') as f:
            f.write(content)

    # Update frequency CSV
    csv_path = os.path.join(KNOWLEDGE_DIR, 'paragraph-patterns', 'frequency-by-section.csv')
    with open(csv_path, 'a') as f:
        f.write("\n# Agent-extracted semantic patterns\n")
        for archetype in data.get('archetypes', []):
            f.write(f"# {archetype.get('name')}: {archetype.get('frequency_pct')}% overall\n")

    print(f"  ✅ {len(data.get('archetypes', []))} paragraph archetypes merged")


def merge_other_patterns(pattern_name, target_file, label):
    """Generic merge for robustness, mechanism, conclusion, statistical-language."""
    data = load_json(os.path.join(PATTERNS_SEMANTIC, f'{pattern_name}-patterns.json'))
    if not data:
        print(f"  ⚠️ {pattern_name}-patterns.json not found")
        return

    md_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', f'{target_file}.md')
    json_path = os.path.join(KNOWLEDGE_DIR, 'sentence-templates', f'{target_file}.json')

    semantic_md = f"\n\n## {label} (Agent-Extracted from {data.get('papers_analyzed', '?')} papers)\n\n"

    for key, value in data.items():
        if key in ('pattern_type', 'papers_analyzed'):
            continue
        if isinstance(value, list):
            semantic_md += f"### {key.replace('_', ' ').title()}\n\n"
            for item in value:
                if isinstance(item, dict):
                    for sub_key, sub_val in item.items():
                        if sub_key == 'examples':
                            continue
                        semantic_md += f"- **{sub_key}**: {sub_val}\n"
                    for ex in item.get('examples', [])[:2]:
                        semantic_md += f"  > {ex}\n"
                else:
                    semantic_md += f"- {item}\n"
            semantic_md += "\n"
        elif isinstance(value, dict):
            semantic_md += f"### {key.replace('_', ' ').title()} ({value.get('count', '?')} occurrences)\n\n"
            for ex in value.get('examples', [])[:3]:
                semantic_md += f"> {ex}\n\n"

    if os.path.exists(md_path):
        with open(md_path, 'a') as f:
            f.write(semantic_md)

    existing_json = {}
    if os.path.exists(json_path):
        with open(json_path, 'r') as f:
            existing_json = json.load(f)
    existing_json.update(data)
    with open(json_path, 'w') as f:
        json.dump(existing_json, f, indent=2)

    print(f"  ✅ {label} patterns merged")


def main():
    print("Phase 5b: Merging Semantic Patterns into Knowledge Base")
    print("=" * 60)

    merge_intro_patterns()
    merge_results_patterns()
    merge_paragraph_archetypes()
    merge_other_patterns('robustness', 'robustness', 'Robustness Checks')
    merge_other_patterns('mechanism', 'mechanism', 'Economic Mechanisms')
    merge_other_patterns('conclusion', 'conclusion', 'Conclusions')
    merge_other_patterns('statistical-language', 'results-reporting', 'Statistical Language')

    # Update main index
    index_path = os.path.join(KNOWLEDGE_DIR, 'index.json')
    with open(index_path, 'r') as f:
        idx = json.load(f)
    idx['status'] = 'phase5b_complete'
    idx['last_updated'] = '2026-07-06'
    with open(index_path, 'w') as f:
        json.dump(idx, f, indent=2)

    print(f"\n✅ Phase 5b complete! Knowledge base fully enriched.")
    print(f"   Knowledge base: {KNOWLEDGE_DIR}")


if __name__ == '__main__':
    main()
