# Network Analysis Pipeline

Code and final data for the institution-company network of the paper: network construction and the backbone and period figures (Figs. 8-10).

The final network links 10,197 author institutions and 14,007 disclosed companies in 13,443 publications (73,846 distinct institution-company pairs, 116,148 publication-level edges, total weight 141,832).

## What runs from this repository

| Part | Scripts | Runs from the included data |
|------|---------|-----------------------------|
| Figs. 8-10 | `02_static_mst.R`, `03_topAA_inst_first.R`, `04_topCOI_comp_first.R` | Yes |
| Network construction | `01_build_network.py`, `01b_shared_entities.py`, `01c_merge_shared_entities.py` | No: the inputs are not included (see below); the outputs are |

## Data Files

Large tables are stored as gzip-compressed CSVs in the `data/` directory. Unpack them once before running anything:

```bash
gunzip -k data/*.gz
```

**institution_company_network.csv** (final network, output of `01_build_network.py`; 116,148 rows):
- `pmcid`: Paper ID
- `institution`: Author institution. The OpenAlex institution name as OpenAlex gives it, including a trailing "(country)"; for authors without an OpenAlex institution, the affiliation text as OpenAlex gives it
- `O-NORM_new`: Normalized company name
- `weight`: Number of distinct authors of the paper who link this institution and this company
- `n_authors_total`, `n_pmcids_total`: Author occurrences and papers of the institution-company pair over all papers

**shared_entities/shared_entities.csv** (output of `01b_shared_entities.py`; 1,167 rows): organizations that are both an author institution and a disclosed company, matched through ROR with the country ignored, or through the same name.
- `shared_entity`: Name of the entity
- `institution_nodes`, `company_nodes`: Its nodes on each side (separated by " | ")
- `institution_papers`, `company_papers`, `papers_both_sides`: Papers on each side and on both
- `ror_ids`: ROR records of the entity

**network.csv** (network for Figs. 8-10, output of `01c_merge_shared_entities.py`; 116,005 rows): the final network with every shared entity as a single node, for example "AstraZeneca (United Kingdom)" and "AstraZeneca (Sweden)" become "AstraZeneca". Same columns as the final network.

**pmcid_year.csv** (publication year of the 13,443 papers in the network):
- `pmcid`: Paper ID
- `year`: Publication year

## Pipeline Workflow

```
01_build_network.py               # Institution-company network from the final dataset
        ↓
01b_shared_entities.py            # Organizations on both sides of the network (ROR, names)
        ↓
01c_merge_shared_entities.py      # Shared entities as single nodes → data/network.csv
        ↓
02_static_mst.R                   # Fig. 8: maximum spanning tree backbone (2009-2024, top 60 edges)
03_topAA_inst_first.R             # Fig. 9: top 30 institutions by degree → top 30 companies by weight
04_topCOI_comp_first.R            # Fig. 10: top 30 companies by degree → top 30 institutions by weight
```

## Usage

### Figs. 8-10

```bash
Rscript 02_static_mst.R
Rscript 03_topAA_inst_first.R
Rscript 04_topCOI_comp_first.R
```

The scripts read `data/network.csv` and `data/pmcid_year.csv`. Each creates a timestamped output directory with the edge and node tables (CSV) and the figures (PNG at 300 dpi and vector PDF). In Figs. 9 and 10 a shared entity is ranked by the links it has on the side being ranked only (as an author institution in Fig. 9, as a disclosed company in Fig. 10). Label positions are placed by ggrepel without a fixed seed and can differ slightly between runs; the tables do not.

### Network construction

```bash
python 01_build_network.py
python 01b_shared_entities.py
python 01c_merge_shared_entities.py
```

`01_build_network.py` also writes `data/institution_company_network_author_rows.csv` (one row per paper, COI author, institution and company), from which `01c_merge_shared_entities.py` recounts the weights after merging the shared entities. The scripts need the inputs below in `data/build_inputs/`. They are not included in this repository because of their size and because they contain the full COI statements and affiliation texts.

| File | Used by | Content |
|------|---------|---------|
| `final_dataset.csv` | 01, 01b | Final dataset: one row per paper, COI author, company and relationship type |
| `author_matches.csv` | 01 | Author matching table (January run of `author_match_pipeline`) |
| `author_matches_added_1.csv`, `author_matches_added_2.csv` | 01 | Manually checked additions to the author matching; rows with `added` = `yes` are used |
| `openalex_affiliations.csv` | 01, 01b | Authors, institutions and affiliation texts of each paper, OpenAlex download of 2026-11-22 |
| `openalex_affiliation_comparison.csv` | 01 | Per author, the OpenAlex download of January 2026 compared with that of 2026-11-22 (`author_january`, `author_new`, `category`) |
| `company_name_merges.csv` | 01, 01b | Duplicate spellings of one company to merge (`original_name`, `merged_name`) |
| `v1.72-2025-10-06-ror-data.json` | 01b | ROR data dump v1.72 (public) |

Values of `category` in `openalex_affiliation_comparison.csv`, and the institutions used:

| `category` | Institutions used |
|------------|-------------------|
| `same`, `changed`, `added_in_new` | The OpenAlex institutions of the 2026-11-22 download |
| `empty_in_new`, `empty_in_both` | The author's affiliation texts in the 2026-11-22 download |
| `author_not_in_new` | None (the author is not in the network) |

## Requirements

### Python
- pandas

### R
- igraph
- dplyr
- ggplot2
- ggrepel
- ggnewscale
