/**
 * Phase 2 Structured Parsing — Full-scale Workflow
 *
 * Processes all remaining batches in parallel using pipeline().
 * Run AFTER validating test batch results.
 *
 * Usage: Invoke via Workflow tool with scriptPath pointing to this file.
 */

export const meta = {
  name: 'jf-distill-phase2',
  description: 'Structured parsing of 2378 JF papers into tagged JSON metadata',
  phases: [
    { title: 'Parse', detail: 'Agent-based structured extraction per batch of 50 papers' },
    { title: 'Validate', detail: 'Check all outputs exist and are valid JSON' },
  ],
}

const STRUCTURED_DIR = '/Users/eleven11/ai-skills/jf-system/distill-output/structured/'
const PARSED_DIR = '/Users/eleven11/ai-skills/jf-system/distill-output/parsed/'
const BATCHES_DIR = STRUCTURED_DIR + 'batches/'

// Read phase2 manifest to find pending batches
const fs = require('fs')
const manifestPath = STRUCTURED_DIR + 'phase2-manifest.json'
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'))

const pendingBatches = manifest.batches.filter(b => b.status === 'pending')
log(`Found ${pendingBatches.length} pending batches out of ${manifest.batches.length} total`)
log(`Processing in parallel with pipeline()`)

// The agent prompt template
function agentPrompt(batchFile) {
  const batch = JSON.parse(fs.readFileSync(BATCHES_DIR + batchFile, 'utf-8'))
  const paperIds = batch.paper_ids
  const paperIdList = paperIds.join('\n')

  return `You are processing batch ${batch.batch_id} (${paperIds.length} papers) of the JF paper distillation pipeline Phase 2.

## INPUT
Batch file: ${BATCHES_DIR}${batchFile}
Parsed papers are at: ${PARSED_DIR}{paper_id}/

## TASK
For each of the ${paperIds.length} papers listed below, read its parsed output and produce a structured JSON file.

Paper IDs to process:
${paperIdList}

## OUTPUT FORMAT (per paper)
Save to ${STRUCTURED_DIR}{paper_id}.json:

{
  "paper_id": "...",
  "status": "success",
  "meta": { "title": "...", "authors": [...], "year": N, "journal": "JF" },
  "tags": {
    "domain": "Corporate Finance|Asset Pricing|Banking|Macro-Finance|Household Finance|Behavioral Finance|Market Microstructure|International Finance|Accounting|Other",
    "method": "DID|IV|RDD|Event Study|Structural Estimation|Field Experiment|Lab Experiment|Reduced-form Regression|Machine Learning|Theory Model|Simulation|Survey|Other",
    "data_sources": [...]
  },
  "research_question": "One sentence",
  "core_finding": "One sentence",
  "identification": "Description of identification strategy",
  "data_description": {
    "sample_period": "YYYY-YYYY",
    "sample_size": "N=...",
    "unit": "firm-year|country-year|individual|etc",
    "key_variables": ["var1", "var2"]
  },
  "section_structure": { "Introduction": N, "Data": N, ... },
  "contribution_type": "empirical|theoretical|methodological|review",
  "abstract": "First 300 chars of abstract"
}

## INSTRUCTIONS
1. For each paper_id, Read ${PARSED_DIR}{paper_id}/full.txt and ${PARSED_DIR}{paper_id}/meta.json and ${PARSED_DIR}{paper_id}/sections.json
2. Extract metadata using the taxonomy above
3. SKIP non-research papers (conference schedules, errata, book reviews): save {"paper_id": "...", "status": "skipped", "reason": "..."}
4. If a field is uncertain, use "Unknown" rather than guessing
5. For section_structure, count WORDS in each section
6. Write output using Bash: echo '...' > ${STRUCTURED_DIR}{paper_id}.json

Write each output file as you process. After finishing, report: "Batch ${batch.batch_id} complete: X processed, Y skipped, Z errors"`

}

// Pipeline: process all pending batches
const results = await pipeline(
  pendingBatches,
  (batch) => {
    const batchFile = `batch_${String(batch.batch_num).padStart(4, '0')}.json`
    return agent(agentPrompt(batchFile), {
      label: batch.batch_id,
      phase: 'Parse',
    })
  }
)

// Validate: check all outputs
phase('Validate')
log('Checking all outputs...')

// Read manifest to get all papers
const allPapers = manifest.batches.flatMap(b => {
  const bf = JSON.parse(fs.readFileSync(BATCHES_DIR + `batch_${String(b.batch_num).padStart(4, '0')}.json`, 'utf-8'))
  return bf.paper_ids
})

let missing = 0, valid = 0, skipped = 0
for (const pid of allPapers) {
  const outPath = STRUCTURED_DIR + pid + '.json'
  try {
    const data = JSON.parse(fs.readFileSync(outPath, 'utf-8'))
    if (data.status === 'skipped') {
      skipped++
    } else if (data.status === 'success') {
      valid++
    }
  } catch (e) {
    missing++
  }
}

log(`Validation complete:`)
log(`  Valid outputs: ${valid}`)
log(`  Skipped (non-research): ${skipped}`)
log(`  Missing: ${missing}`)

// Update manifest
for (const batch of pendingBatches) {
  batch.status = 'completed'
}
fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2))

return { valid, skipped, missing, total: allPapers.length }
