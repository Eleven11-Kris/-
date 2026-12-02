#!/usr/bin/env python3
"""
jf-distill Phase 2 Preparation: Create batches of paper_ids for agent processing.
Reads Phase 1 output manifest and splits into batches of BATCH_SIZE.
"""

import json
import os
from pathlib import Path

PARSED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/parsed/")
STRUCTURED_DIR = os.path.expanduser("~/ai-skills/jf-system/distill-output/structured/")
BATCH_SIZE = 50


def main():
    # Read manifest
    manifest_path = os.path.join(PARSED_DIR, "manifest.json")
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)

    # Get all successful paper_ids, filter out non-research papers
    NON_RESEARCH_TITLES = ['BACK MATTER', 'FRONT MATTER', 'MISCELLANEA', 'Miscellanea',
                           'BACKMATTER', 'FRONTMATTER', 'Back Matter', 'Front Matter']
    MIN_TEXT_LENGTH = 8000  # skip very short papers (likely errata, book reviews, etc.)

    paper_ids = []
    skipped = 0
    for r in manifest['results']:
        if r.get('status') == 'success' and r.get('paper_id'):
            pid = r['paper_id']
            text_len = r.get('text_length', 0)
            if text_len < MIN_TEXT_LENGTH:
                skipped += 1
                continue
            # Check title for non-research markers
            try:
                meta_path = os.path.join(PARSED_DIR, pid, 'meta.json')
                with open(meta_path, 'r') as f:
                    meta = json.load(f)
                title = meta.get('title', '')
                if any(kw in title for kw in NON_RESEARCH_TITLES):
                    skipped += 1
                    continue
            except:
                pass
            paper_ids.append(pid)

    print(f"Total successful papers: {len(manifest['results'])}")
    print(f"Filtered out (non-research): {skipped}")
    print(f"Research papers to batch: {len(paper_ids)}")
    print(f"Batch size: {BATCH_SIZE}")

    # Check which papers already have structured output (for resume)
    already_done = []
    structured_dir = Path(STRUCTURED_DIR)
    for pid in paper_ids:
        if (structured_dir / f"{pid}.json").exists():
            already_done.append(pid)

    if already_done:
        print(f"Already processed: {len(already_done)}")
        paper_ids = [p for p in paper_ids if p not in already_done]

    print(f"Remaining to process: {len(paper_ids)}")

    # Split into batches
    batches = []
    for i in range(0, len(paper_ids), BATCH_SIZE):
        batch = paper_ids[i:i + BATCH_SIZE]
        batches.append(batch)

    print(f"Number of batches: {len(batches)}")

    # Create batches directory
    batches_dir = os.path.join(STRUCTURED_DIR, "batches")
    os.makedirs(batches_dir, exist_ok=True)

    # Write batch files
    for idx, batch in enumerate(batches):
        batch_num = idx + 1
        batch_file = os.path.join(batches_dir, f"batch_{batch_num:04d}.json")
        batch_data = {
            "batch_id": f"batch_{batch_num:04d}",
            "batch_num": batch_num,
            "total_batches": len(batches),
            "paper_count": len(batch),
            "paper_ids": batch
        }
        with open(batch_file, 'w', encoding='utf-8') as f:
            json.dump(batch_data, f, ensure_ascii=False, indent=2)

    print(f"Batches written to: {batches_dir}")

    # Write processing manifest
    proc_manifest = {
        "phase": "2-structured-parsing",
        "total_papers": len(paper_ids),
        "total_batches": len(batches),
        "batch_size": BATCH_SIZE,
        "batches": [
            {
                "batch_num": idx + 1,
                "batch_id": f"batch_{idx+1:04d}",
                "paper_count": len(batch),
                "status": "pending"
            }
            for idx, batch in enumerate(batches)
        ]
    }
    proc_path = os.path.join(STRUCTURED_DIR, "phase2-manifest.json")
    with open(proc_path, 'w', encoding='utf-8') as f:
        json.dump(proc_manifest, f, ensure_ascii=False, indent=2)

    print(f"Processing manifest: {proc_path}")
    print(f"\nReady for Phase 2!")
    print(f"Run test batch first: batch_0001 ({len(batches[0])} papers)")


if __name__ == '__main__':
    main()
