# Author Matching Pipeline

## Overview

This repository contains a multi-stage author matching pipeline that integrates Conflict of Interest (COI) statements with author affiliation data. 

## Features

- **Three-stage matching pipeline**:
  - **Stage 1**: Simple exact matching (removing punctuation)
  - **Stage 2**: Jaccard similarity-based matching (threshold ≥ 0.4)
  - **Stage 3**: Rule-based matching with different rules (threshold ≥ 0.8)


## Requirements

```bash
pip install pandas tqdm python-Levenshtein
```

## Directory Structure

```
author_match_pipeline/
├── data/                  # Input data files (not included, see Input Data)
│   ├── coi_data.csv
│   └── aa_data.csv
├── scripts/               # Python scripts
│   └── author_matching_pipeline.py
├── output/                # Output results (written by the script)
│   ├── author_match.csv
│   └── author_unmatch.csv
├── README.md
└── requirements.txt
```

## Input Data

This directory contains the code only. The two input files are not included: place them in `data/` under the names below before running the script.

### 1. COI Data (`data/coi_data.csv`)

Required columns:
- `pmcid`: PubMed Central ID
- `pubmed_name`: Author name from COI statement

### 2. Author-Affiliation Data (`data/aa_data.csv`)

Required columns:
- `pmcid`: PubMed Central ID
- `author_name`: Standardized author name
- `author_name_raw`: Original author name

## Usage

### 1. Run Author Matching

```bash
cd scripts
python author_matching_pipeline.py
```

### 2. View Results

Results will be saved to the `output/` directory:
- `output/author_match.csv`: Successfully matched records with matching scores
- `output/author_unmatch.csv`: Unmatched records


## License

MIT License

