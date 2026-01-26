# Institution-Company Bipartite Network Analysis Pipeline

## Overview
This pipeline builds and analyzes bipartite networks between pharmaceutical companies and academic institutions based on Conflict of Interest (COI) declarations in biomedical publications.

## Data Files

### Input Data (compressed)
| File | Records | Description |
|------|---------|-------------|
| `coi.csv.gz` | 85,731 | COI relationship data |
| `aa.csv.gz` | 189,204 | Author affiliation data |
| `author_match.csv.gz` | 35,348 | Author name matching data |
| `pmcid_year.csv.gz` | 260,057 | Paper-year mapping |

### Network Output
| Metric | Value |
|--------|-------|
| Network edges | 102,603 |
| Institutions | 9,593 |
| Companies | 14,764 |
| Papers | 13,730 |

## Data Schema

**coi.csv** (COI data):
- `pmcid`: Paper ID
- `pubmed_name`: PubMed author name
- `O-NORM_new`: Normalized company name

**aa.csv** (Author affiliations):
- `pmcid`: Paper ID
- `author_name`: Author name
- `institution_name`: Institution name
- `institution_type`: Institution type

**author_match.csv** (Author matching):
- `pmcid`: Paper ID
- `pubmed_name`: PubMed author name
- `matched_author_name`: Matched author name

**pmcid_year.csv** (Year mapping):
- `pmcid`: Paper ID
- `year`: Publication year

## Pipeline Workflow

```
00_prepare_slim_data.py      # Prepare slim data files
        ↓
01_build_network.py          # Build institution-company bipartite network
        ↓
02_static_mst.R              # Static MST backbone (2009-2024, Top 60 edges)
        ↓
03_topAA_inst_first.R        # Top-AA by degree → Top-Company by weight
04_topCOI_comp_first.R       # Top-Company by degree → Top-AA by weight
```

## Usage

### Step 1: Decompress data files
```bash
cd data
gunzip -k *.gz
```

### Step 2: Build network
```bash
python 01_build_network.py
```

### Step 3: Run MST analysis
```bash
Rscript 02_static_mst.R
```

### Step 4: Run temporal analysis
```bash
Rscript 03_topAA_inst_first.R
Rscript 04_topCOI_comp_first.R
```

## Requirements

### Python
- pandas

### R
- igraph
- dplyr
- ggplot2
- ggrepel
- ggnewscale

## Output

Each R script creates a timestamped output directory containing:
- Network edge lists (CSV)
- Node statistics (CSV)
- River-style visualizations (PNG, PDF)
- Summary statistics (CSV)

## License
MIT
