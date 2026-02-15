# Network Analysis Pipeline

## Data Files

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
