# Author Matching Pipeline

## Overview

This repository contains a multi-stage author matching pipeline that integrates Conflict of Interest (COI) statements with author affiliation data. 

## Features

- **Three-stage matching pipeline**:
  - **Stage 1**: Simple exact matching (removing punctuation)
  - **Stage 2**: Jaccard similarity-based matching (threshold ≥ 0.4)
  - **Stage 3**: Rule-based matching with different rules (threshold ≥ 0.8)

- **Comprehensive matching rules**:
  - Exact match
  - Last name + first initial
  - Reversed order
  - Subset relationship
  - Levenshtein edit distance
  - Token sorting
  - Partial matching

## Requirements

```bash
pip install pandas tqdm python-Levenshtein
```

## Directory Structure

```
github_ready/
├── data/                  # Input data files
│   ├── sample_coi_data.csv
│   └── sample_aa_data.csv
├── scripts/               # Python scripts
│   ├── author_matching_pipeline.py
│   └── prepare_sample_data.py
├── output/                # Output results
│   ├── author_match.csv
│   └── author_unmatch.csv
├── README.md
├── requirements.txt
└── LICENSE
```

## Input Data

### 1. COI Data (`data/sample_coi_data.csv`)

Required columns:
- `pmcid`: PubMed Central ID
- `pubmed_name`: Author name from COI statement

### 2. Author-Affiliation Data (`data/sample_aa_data.csv`)

Required columns:
- `pmcid`: PubMed Central ID
- `author_name`: Standardized author name
- `author_name_raw`: Original author name

## Usage

### 1. Prepare Sample Data (Optional)

If you need to regenerate sample data from full datasets:

```bash
cd scripts
python prepare_sample_data.py
```

### 2. Run Author Matching

```bash
cd scripts
python author_matching_pipeline.py
```

### 3. View Results

Results will be saved to the `output/` directory:
- `output/author_match.csv`: Successfully matched records with matching scores
- `output/author_unmatch.csv`: Unmatched records


## License

MIT License

