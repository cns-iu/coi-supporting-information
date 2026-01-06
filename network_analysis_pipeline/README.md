# Institution-Company Network Analysis Pipeline

**Version**: 2.0  
**Date**: January 2026  
**Author**: Network Analysis Team

## 📋 Overview

This pipeline analyzes the relationships between academic institutions (Author Affiliations) and commercial companies (Conflict of Interest statements) from biomedical publications (2009-2024).

## 🎯 Key Features

- **Simplified Data Files**: Clean, standardized CSV files with clear naming
- **Dynamic Analysis**: Track network evolution across 4 time periods
- **Static Analysis**: Identify core network structure using Maximum Spanning Tree
- **Automated Workflow**: Single-command execution with timestamped outputs
- **UTF-8 BOM Encoding**: Excel-compatible CSV output

## 📁 Directory Structure

```
network_analysis_pipeline/
├── data/                          # Input data files
│   ├── network.csv                # Core network (102K rows, 4 cols)
│   ├── years.csv                  # Year mapping (260K rows, 2 cols)
│   ├── COI_companies.csv          # Company details (114K rows, 5 cols)
│   ├── author_match.csv           # Author matching (35K rows, 7 cols)
│   └── AA_institutions.csv        # Institution details (189K rows, 4 cols)
├── scripts/                       # R analysis scripts
│   ├── common_functions.R         # Shared utilities
│   ├── 02a_dynamic_network_institution_first.R
│   ├── 02b_dynamic_network_company_first.R
│   └── 03_static_network_mst.R
├── outputs/                       # Generated results (gitignored)
│   ├── 02a_dynamic_inst_first_YYYYMMDD_HHMMSS/
│   ├── 02b_dynamic_comp_first_YYYYMMDD_HHMMSS/
│   └── 03_static_mst_top60edges_YYYYMMDD_HHMMSS/
└── docs/                          # Documentation
    ├── README.md                  # This file
    ├── DATA_DICTIONARY.md         # Data field descriptions
    └── METHODOLOGY.md             # Analysis methodology
```

## 📊 Data Files

### Core Network Data

#### 1. network.csv (5.8 MB, 102,603 rows)
Primary analysis file linking institutions to companies.

| Column      | Type    | Description                          |
|-------------|---------|--------------------------------------|
| pmcid       | string  | PubMed Central ID                    |
| institution | string  | Author Affiliation institution       |
| company     | string  | Normalized company name from COI     |
| weight      | integer | Relationship strength                |

#### 2. years.csv (4.6 MB, 260,057 rows)
Publication year mapping.

| Column | Type    | Description                 |
|--------|---------|-----------------------------| 
| pmcid  | string  | PubMed Central ID           |
| year   | float   | Publication year            |

### Supplementary Data

#### 3. COI_companies.csv (6.7 MB, 113,890 rows)
Company details with relationship types.

| Column              | Description                           |
|---------------------|---------------------------------------|
| pmcid               | PubMed Central ID                     |
| company_name        | Original company name                 |
| company_normalized  | Standardized company name             |
| relation_type       | Type of relationship (e.g., consulting)|
| year                | Publication year                      |

#### 4. author_match.csv (3.3 MB, 35,347 rows)
Author name matching results.

| Column             | Description                           |
|--------------------|---------------------------------------|
| pmcid              | PubMed Central ID                     |
| author_name        | Author name from publication          |
| matched_name       | Matched canonical name                |
| match_score        | Matching confidence (0-1)             |

#### 5. AA_institutions.csv (12.2 MB, 189,206 rows)
Author affiliation institutions.

| Column           | Description                           |
|------------------|---------------------------------------|
| pmcid            | PubMed Central ID                     |
| author_name      | Author name                           |
| institution      | Institution name                      |
| institution_type | Type (e.g., funder, academic)         |

## 🚀 Quick Start

### Prerequisites

```r
# Required R packages
install.packages(c("readxl", "igraph", "dplyr", "ggplot2", "ggrepel"))
```

### Running the Pipeline

```bash
cd network_analysis_pipeline/scripts

# Dynamic analysis - Institution first (Top 30 institutions → Top 30 companies)
Rscript 02a_dynamic_network_institution_first.R

# Dynamic analysis - Company first (Top 30 companies → Top 30 institutions)
Rscript 02b_dynamic_network_company_first.R

# Static analysis - MST with top 60 edges
Rscript 03_static_network_mst.R
```

### Run All Scripts

```bash
cd scripts
for script in 02a*.R 02b*.R 03*.R; do
    echo "Running $script..."
    Rscript "$script"
done
```

## 📈 Analysis Methods

### Dynamic Network Analysis (02a & 02b)

**Time Periods**:
- 2009-2012
- 2013-2016
- 2017-2020
- 2021-2024

**Method**:
1. Select top 30 nodes (institutions or companies)
2. Build bipartite network
3. Calculate node positions on AA gradient (0% = Institution, 100% = Company)
4. Categorize nodes: COI_only, Shared, AA_only
5. Generate river plots

**Output per period**:
- `river_plot_YYYY_YYYY.png` (16×12 inches, 60 DPI)
- `nodes_YYYY_YYYY.csv` (node positions and categories)
- `edges_YYYY_YYYY.csv` (edge weights)

### Static Network Analysis (03)

**Method**:
1. Aggregate 2009-2024 data
2. Select top 60 edges by weight
3. Build Maximum Spanning Tree (using negative weights)
4. Generate force-directed layout

**Output**:
- `mst_network_top60edges.png` (16×12 inches, 300 DPI)
- `mst_nodes.csv` (node information)
- `mst_edges.csv` (edge information)
- `network_statistics.csv` (summary metrics)

## 📝 Output Files

All outputs are timestamped (e.g., `02a_dynamic_inst_first_20260106_123456/`).

### Dynamic Analysis Output

```
02a_dynamic_inst_first_YYYYMMDD_HHMMSS/
├── river_plot_2009_2012.png
├── river_plot_2013_2016.png
├── river_plot_2017_2020.png
├── river_plot_2021_2024.png
├── nodes_2009_2012.csv
├── nodes_2013_2016.csv
├── nodes_2017_2020.csv
├── nodes_2021_2024.csv
├── edges_2009_2012.csv
├── edges_2013_2016.csv
├── edges_2017_2020.csv
└── edges_2021_2024.csv
```

### Static Analysis Output

```
03_static_mst_top60edges_YYYYMMDD_HHMMSS/
├── mst_network_top60edges.png
├── mst_nodes.csv
├── mst_edges.csv
├── top60_edges_input.csv
└── network_statistics.csv
```

## 🔧 Configuration

### Modify Analysis Parameters

Edit `common_functions.R`:

```r
# Change time periods
define_time_periods <- function() {
  list(
    list(name = "2009-2014", start = 2009, end = 2014),
    list(name = "2015-2020", start = 2015, end = 2020),
    list(name = "2021-2024", start = 2021, end = 2024)
  )
}

# Change top N nodes
network <- build_bipartite_network(df_period, top_n_inst = 50, top_n_comp = 50)
```

Edit `03_static_network_mst.R`:

```r
# Change number of top edges
top_edges <- edges_agg %>%
  dplyr::slice_head(n = 100)  # Change from 60 to 100
```

## 📊 Data

- **Total Publications**: 13,730 unique PMCIDs
- **Data Coverage**: 2009-2024
- **Institutions**: 7,000+ unique institutions
- **Companies**: 500+ normalized companies
- **Encoding**: UTF-8-sig (BOM) for Excel compatibility



## 📄 License

This pipeline is for research purposes only.
