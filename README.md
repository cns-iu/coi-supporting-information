# COI Supporting Information

Supporting materials for analyzing Conflict of Interest (COI) statements in biomedical publications.


## Pipelines

### 1. COI Extraction (`coi_extraction_pipeline/`)
3-stage pipeline to extract COI data from PubMed Central articles.
- **Stage 1:** Extract companies and relationships using LLM
- **Stage 2:** Enrich with external APIs (ROR, Wikidata, Crossref, etc.)
- **Stage 3:** Normalize company names

### 2. Author Matching (`author_match_pipeline/`)
Match author names from COI statements to affiliation records.
- 3-stage matching: exact, Jaccard similarity, rule-based
- Outputs matched and unmatched author records

### 3. Network Analysis (`network_analysis_pipeline/`)
Analyze institution-company relationships from publications.
- Dynamic network analysis across time periods
- Static network analysis using Maximum Spanning Tree
- R-based workflow

## Requirements

- Python 3.8+
- R 4.0+
- OpenAI-compatible API key

## Reference 

Wang, C., Milojević, S., & Börner, K. Mapping the Hidden Backbone of Industry-Academia: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus. Manuscript submitted to Scientometrics.

