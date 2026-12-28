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
python3 stage3_canonicalization.py --enrichment-db data/stage2_enriched.db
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
- **Parallel Processing:** 40 workers by default (`--workers`)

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
# OpenAI-compatible API (using Jetstream); the endpoint must serve gpt-oss-120b
OPENAI_API_KEY=your-api-key-here
OPENAI_BASE_URL=https://llm.jetstream-cloud.org/api/

# Google Knowledge Graph (optional)
GOOGLE_KG_API_KEY=
```

Copy `.env.example` to `.env` and fill in these values. The model (gpt-oss-120b) is fixed in the code, and the number of parallel workers is set with `--workers` on the command line.

### Required Python Packages

```bash
pip install openai requests tqdm ddgs sentence-transformers rapidfuzz cleanco numpy python-dotenv
```

## Project Structure

```
coi_extraction_pipeline/
├── .env.example (rename to .env)                          # API keys and configuration
├── run_complete_pipeline.py      # Run all 3 stages
├── stage1_extraction.py          # Stage 1: Extract COI data
├── stage2_enrichment.py          # Stage 2: Enrich with APIs
├── stage3_canonicalization.py    # Stage 3: Canonicalize names
├── llm_judge_v2.py              # LLM canonicalization logic
├── normalize.py                  # Name normalization utilities
├── show_results.py              # Display pipeline results summary
├── test_pipeline.py             # Test all components
└── data/
    ├── schema_llm.sql           # Stage 3 database schema
    ├── coi_statements.json      # Sample input data
    ├── stage1_extracted.json    # Sample Stage 1 output
    ├── stage2_enriched.db       # Stage 2 output (generated)
    └── stage3_canonical.db      # Stage 3 output (generated)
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
TOKENIZERS_PARALLELISM=false python3 stage3_canonicalization.py --enrichment-db data/stage2_enriched.db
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
- **unique_companies** table: Unique company names, with mention counts
- **company_mentions** table: All company mentions, per paper
- **company_api_results** table: Candidates returned by each API (ROR, Wikidata, Crossref, GLEIF, ...)
- **company_enrichment_summary** table: Best match of each API for each company

### Stage 3 Output (SQLite Database)
- **canonical_companies** table: Canonical company records
- **mention_to_canonical** table: Mappings from mentions to canonical forms
- **company_variants** table: Known name variations


