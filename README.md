# COI Extraction Pipeline

Complete 3-stage pipeline for extracting and processing Conflict of Interest (COI) data from PubMed Central articles.

## Pipeline Overview

```
PMC Articles → Stage 1 (Extract) → Stage 2 (Enrich) → Stage 3 (Canonicalize) → Results
```

## Quick Start

```bash
# Run complete pipeline
python3 run_complete_pipeline.py

# Or run individual stages
python3 stage1_extraction.py --input data/coi_statements.json --output data/stage1_extracted.json
python3 stage2_enrichment.py --input-json data/stage1_extracted.json --output-db data/stage2_enriched.db
python3 stage3_canonicalization.py
```

## Pipeline Stages

### Stage 1: COI Extraction
**Script:** `stage1_extraction.py`

Extracts COI statements and company mentions from PubMed Central articles using LLM.

- **Input:** JSON with PMC IDs and COI statements
- **Output:** JSON with extracted companies and author relationships
- **Processing:** Uses OpenAI-compatible API (Jetstream) for intelligent extraction

### Stage 2: API Enrichment
**Script:** `stage2_enrichment.py`

Enriches company mentions with data from multiple public APIs.

- **Input:** Stage 1 JSON output
- **Output:** SQLite database with enriched company data
- **APIs Used:** ROR, Wikidata, Crossref, GLEIF, DuckDuckGo, Google Knowledge Graph (optional)
- **Parallel Processing:** 10 workers by default

### Stage 3: Canonicalization
**Script:** `stage3_canonicalization.py`

Resolves company name variations to canonical forms using LLM and enrichment data.

- **Input:** Stage 1 JSON + Stage 2 database
- **Output:** SQLite database with canonical company mappings
- **Process:** Groups similar names, uses LLM + API data to resolve duplicates
- **Dependencies:** `llm_judge_v2.py`, `normalize.py`

## Configuration

### Environment Variables (.env file)

```bash
# OpenAI-compatible API (using Jetstream)
OPENAI_API_KEY=your-api-key-here
OPENAI_BASE_URL=https://llm.jetstream-cloud.org/api/
OPENAI_MODEL=gpt-oss-120b

# Google Knowledge Graph (optional)
GOOGLE_KG_API_KEY=

# Processing settings
WORKERS=16
MAX_WORKERS=40
BATCH_SIZE=100
TIMEOUT=300
```

### Required Python Packages

```bash
pip install openai requests tqdm sentence-transformers rapidfuzz cleanco numpy python-dotenv
```

## Project Structure

```
pipeline/
├── .env                          # API keys and configuration
├── run_complete_pipeline.py      # Run all 3 stages
├── stage1_extraction.py          # Stage 1: Extract COI data
├── stage2_enrichment.py          # Stage 2: Enrich with APIs
├── stage3_canonicalization.py    # Stage 3: Canonicalize names
├── llm_judge_v2.py              # LLM canonicalization logic
├── normalize.py                  # Name normalization utilities
├── test_pipeline.py             # Test all components
├── data/
│   ├── schema_llm.sql           # Stage 3 database schema
│   ├── coi_statements.json      # Input data
│   ├── stage1_extracted.json    # Stage 1 output
│   ├── stage2_enriched.db       # Stage 2 output
│   └── stage3_canonical.db      # Stage 3 output
└── config/
    └── api_keys.json            # Google KG API config (optional)
```

## Usage Examples

### Run Complete Pipeline
```bash
python3 run_complete_pipeline.py
```

### Run Individual Stages
```bash
# Stage 1: Extract COI data
python3 stage1_extraction.py \
    --input data/coi_statements.json \
    --output data/stage1_extracted.json \
    --workers 8

# Stage 2: Enrich with APIs
python3 stage2_enrichment.py \
    --input-json data/stage1_extracted.json \
    --output-db data/stage2_enriched.db \
    --workers 10

# Stage 3: Canonicalize names
TOKENIZERS_PARALLELISM=false python3 stage3_canonicalization.py
```

### Test Pipeline
```bash
python3 test_pipeline.py
```

## Output Data

### Stage 1 Output (JSON)
```json
{
  "pmcid": "PMC123456",
  "coi_statement": "Author A is employed by Company X...",
  "companies": [
    {
      "index": 1,
      "name": "Company X",
      "evidence": "employed by Company X"
    }
  ],
  "authors": [...],
  "relationships": [...]
}
```

### Stage 2 Output (SQLite Database)
- **companies** table: Unique company mentions
- **mentions** table: All company mentions from papers
- **enrichment** table: API enrichment data (ROR, Wikidata, etc.)

### Stage 3 Output (SQLite Database)
- **canonical_companies** table: Canonical company records
- **mention_to_canonical** table: Mappings from mentions to canonical forms
- **company_variants** table: Known name variations

## Performance

- **Stage 1:** ~3-4 seconds per article (with LLM)
- **Stage 2:** ~1-2 seconds per company (parallel API calls)
- **Stage 3:** ~5-10 seconds per company group (with LLM)

**Example run (44 articles, 20 companies):**
- Stage 1: 2.8 minutes
- Stage 2: 12 seconds
- Stage 3: 3 minutes
- **Total: ~6 minutes**

## Notes

- All scripts use `.env` file for configuration
- API keys loaded automatically via `python-dotenv`
- Stage 2 uses free public APIs (no keys required except Google KG)
- Stage 3 runs with single worker to avoid tokenizer conflicts
- All intermediate outputs saved in `data/` folder
- Backup files created with `.bak` extension when cleaning scripts

## Troubleshooting

**DuckDuckGo returns 0 results:**
- This is normal due to rate limiting
- Other APIs (ROR, Wikidata, Crossref) wouldd provide good coverage

**Stage 3 tokenizer error:**
- Run with `TOKENIZERS_PARALLELISM=false`
- Already configured to use single worker

**Missing API key error:**
- Check `.env` file has `OPENAI_API_KEY` set
- Verify file is in pipeline root directory

## Last Updated
November 24, 2025
