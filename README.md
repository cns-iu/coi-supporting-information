# The Hidden Backbone of Industry-Academia Ties: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus

Congcong Wang<sup>1,2</sup>, Staša Milojević<sup>1</sup>, Katy Börner<sup>1,\*</sup>

<sup>1</sup> Indiana University; <sup>2</sup> Beijing University of Technology

\* Corresponding author

---

## Abstract

This study introduces Conflict of Interest (COI) statements as a novel relational data source to map the evolving network of industry-academia ties, connections often missed by conventional indicators such as co-authorship or patent citations. Leveraging a corpus of 260,855 biomedical publications from the Human Reference Atlas (HRA), we employ a Large Language Model (LLM) pipeline, validated against a manually annotated gold standard, to extract and link entities, identifying 13,455 publications with explicit industry disclosures between 2009 and 2024. We construct a longitudinal bipartite network linking author-affiliated institutions (AA-institutions) to disclosed commercial entities (COI-companies). Disclosed industry-academia linkages increased sharply over the study period, alongside growth in the corpus and the expanding capture of machine-readable COI statements. Among publications with a captured statement, the share reporting a commercial disclosure remained broadly stable, while disclosing publications contained more distinct institution-company pairs. Disclosed linkages were concentrated in a small set of institutions beyond what institutional publication volume alone would predict. The network is anchored by a persistent core of multinational pharmaceutical firms and leading academic and medical institutions, and includes "shared entities", companies that appear both as author affiliations and as disclosed sponsors. These findings show how COI statements can provide a timely, complementary indicator of disclosed industry ties for the Science of Science.

## Workflow

The pipeline has three phases (Fig. 1 of the paper):

- **Phase I: Data filtering.** COI statements from PubMed Central are combined with author affiliations from OpenAlex.
- **Phase II: LLM-based entity and relationship extraction.** An LLM extracts organizations, relationships and authors from the COI statements.
- **Phase III: Network construction.** A bipartite network links AA-institutions to COI-companies.

This repository covers Phases II and III.

| Workflow | Input | Script | Output |
|----------|-------|--------|--------|
| **WF1** Organization and relationship extraction (Phase II) | `coi_statements.json` ✓ (sample) | [`run_complete_pipeline.py`](coi_extraction_pipeline/run_complete_pipeline.py) (stages 1–3, gpt-oss-120b; requires an API key, see [`.env.example`](coi_extraction_pipeline/.env.example)) | Authors, organizations, relationships (9 types); canonical organizations |
| **WF2** Author matching (Phase II) | `coi_data.csv`, `aa_data.csv` † | [`author_matching_pipeline.py`](author_match_pipeline/scripts/author_matching_pipeline.py) | `author_match.csv`, `author_unmatch.csv` |
| **WF3** Network construction (Phase III) | Final dataset, author matches, OpenAlex affiliations † | [`01_build_network.py`](network_analysis_pipeline/01_build_network.py), [`01b_shared_entities.py`](network_analysis_pipeline/01b_shared_entities.py), [`01c_merge_shared_entities.py`](network_analysis_pipeline/01c_merge_shared_entities.py) | `institution_company_network.csv` ✓, `shared_entities.csv` ✓, `network.csv` ✓ |
| **WF4** Backbone and period analysis (Figs. 8–10) (Phase III) | `network.csv` ✓, `pmcid_year.csv` ✓ | [`02_static_mst.R`](network_analysis_pipeline/02_static_mst.R), [`03_topAA_inst_first.R`](network_analysis_pipeline/03_topAA_inst_first.R), [`04_topCOI_comp_first.R`](network_analysis_pipeline/04_topCOI_comp_first.R) | Backbone (Fig. 8); institution- and company-centric views by period (Figs. 9, 10) |

✓ included in this repository; † not included. Outputs without a mark are written by the scripts. The included network files are in `network_analysis_pipeline/data/`, stored as `.csv.gz` (unpack them first, see Usage). The steps from the WF1 output to the final dataset (consensus across LLM runs, commercial filtering, manual corrections) are described in the paper and not included here.

## Repository Structure

```plain
├── coi_extraction_pipeline     # WF1, with a sample of 44 COI statements
├── author_match_pipeline       # WF2, code only
├── network_analysis_pipeline   # WF3, WF4 and the final network data
```

Each directory has its own README with inputs, outputs and usage.

## Usage

Reproduce Figs. 8–10:

```bash
git clone https://github.com/cns-iu/coi-supporting-information.git
cd coi-supporting-information/network_analysis_pipeline
gunzip -k data/*.gz
Rscript 02_static_mst.R
Rscript 03_topAA_inst_first.R
Rscript 04_topCOI_comp_first.R
```

## Requirements

- Python 3.10+. Packages are listed in `coi_extraction_pipeline/requirements.txt` and `author_match_pipeline/requirements.txt`; `network_analysis_pipeline` needs only pandas.
- R 4.0+ with igraph, dplyr, ggplot2, ggrepel and ggnewscale

## Citation

Wang, C., Milojević, S., & Börner, K. *The Hidden Backbone of Industry-Academia Ties: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus.* Manuscript under revision at *Scientometrics*.

## License

MIT License. See [LICENSE](LICENSE).
