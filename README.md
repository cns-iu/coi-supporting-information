# COI Supporting Information

Supporting code and data for the paper:

> Wang, C., Milojević, S., & Börner, K. *Mapping the Hidden Backbone of Industry-Academia: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus.* Manuscript submitted to *Scientometrics*.

## Overview

This repository provides the full analytical pipeline used to map industry-academia ties through conflict of interest (COI) statements in biomedical publications. The framework integrates bibliometric metadata from OpenAlex with LLM-assisted extraction of unstructured COI text from PubMed Central, enabling longitudinal bipartite network analysis of author–institution–company relationships from 2009 to 2024.

## Repository Structure

### 1. COI Extraction (`coi_extraction_pipeline/`)
A 3-stage pipeline that extracts, enriches, and normalizes company entities from raw COI statement text.
- **Stage 1:** LLM-assisted extraction of company names and author–company relationships from unstructured COI text
- **Stage 2:** Entity enrichment via external APIs (ROR, Wikidata, Crossref, GLEIF, etc.)
- **Stage 3:** Company name canonicalization using LLM-based disambiguation

### 2. Author Matching (`author_match_pipeline/`)
Links author names extracted from COI statements to institutional affiliation records from OpenAlex.
- 3-stage matching strategy: exact match, Jaccard similarity, and rule-based fallback
- Outputs: `output/author_match.csv` (matched records) and `output/author_unmatch.csv` (unresolved cases)

### 3. Network Analysis (`network_analysis_pipeline/`)
Constructs and analyzes longitudinal bipartite networks of author-affiliated institutions and disclosed companies.
- Dynamic network analysis across annual time windows (2009–2024)
- Static backbone extraction using Maximum Spanning Tree (MST)
- R-based visualization workflow

## Requirements

- Python 3.8+
- R 4.0+




