# Author Matching Pipeline for COI-Author Affiliation Integration

## Overview

This repository contains a multi-stage author matching pipeline that integrates Conflict of Interest (COI) declarations with author affiliation data. The pipeline matches author names from COI statements with standardized author names from affiliation records.

## Features

- **Three-stage matching pipeline**:
  - **Stage 1**: Simple exact matching (removing punctuation)
  - **Stage 2**: Jaccard similarity-based matching (threshold ≥ 0.4)
  - **Stage 3**: Rule-based matching with 8 different rules (threshold ≥ 0.8)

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

## Output Format

### Matched Results (`output/author_match.csv`)

| Column | Description |
|--------|-------------|
| `pmcid` | PubMed Central ID |
| `pubmed_name` | Original author name from COI |
| `matched_author_name` | Matched standardized author name |
| `matched_author_raw` | Matched original author name |
| `match_stage` | Matching stage (stage1/stage2/stage3) |
| `match_method` | Matching method used |
| `match_score` | Matching confidence score (0-1) |

### Unmatched Results

| Column | Description |
|--------|-------------|
| `pmcid` | PubMed Central ID |
| `pubmed_name` | Unmatched author name |
| `aa_author_count` | Number of available authors for this PMCID |


## cONFIGS

You can adjust matching thresholds in the script:

```python
JACCARD_THRESHOLD = 0.4      # Jaccard similarity threshold
RULE_MATCH_THRESHOLD = 0.8   # Rule-based matching threshold
```

## Algorithm Details

### Name Normalization
1. Unicode normalization (NFD)
2. Remove diacritics
3. Convert to lowercase
4. Remove punctuation
5. Normalize whitespace

### Jaccard Similarity
```
similarity = |set1 ∩ set2| / |set1 ∪ set2|
```

### Rule-Based Matching
Eight complementary rules covering different name variations:
1. **Exact**: Direct token match
2. **Last+Initial**: Last name + first initial
3. **Reversed**: Reversed token order
4. **Subset**: Token subset relationship
5. **Levenshtein**: Edit distance similarity
6. **Token Sort**: Sorted token comparison
7. **Partial**: Fuzzy partial matching

## License

MIT License

## Citation
TO BE Pubishedd............
