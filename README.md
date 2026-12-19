# The Hidden Backbone of Industry-Academia Ties: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus

Code and data for the paper above (Wang, Milojević & Börner; under revision at *Scientometrics*).

The paper uses Conflict of Interest (COI) statements as a relational data source for industry-academia ties. An LLM pipeline extracts authors, organizations and relationships from the COI statements in a corpus of 260,855 Human Reference Atlas (HRA) publications and identifies 13,455 publications with industry disclosures (2009–2024). The resulting bipartite network links author-affiliated institutions (AA-institutions) to disclosed companies (COI-companies). Disclosed linkages grew sharply over the period, concentrate in a small set of institutions, and are anchored by a persistent core of multinational pharmaceutical firms and leading academic and medical institutions.

## Workflow

<p align="center">
 <img src="vis/fig1_pipeline.png" alt="Three-phase pipeline for constructing the COI-company–AA-institution linkage network" width="900"/>
</p>

*Fig. 1 of the paper. This repository covers Phases II and III.*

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
├── vis                         # Fig. 1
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

- Python 3.8+. Packages are listed in `coi_extraction_pipeline/requirements.txt` and `author_match_pipeline/requirements.txt`; `network_analysis_pipeline` needs only pandas.
- R 4.0+ with igraph, dplyr, ggplot2, ggrepel and ggnewscale

## Citation

Wang, C., Milojević, S., & Börner, K. *The Hidden Backbone of Industry-Academia Ties: A Longitudinal Network Analysis of Conflict of Interest Statements in the Human Reference Atlas Corpus.* Manuscript under revision at *Scientometrics*.

## License

MIT License. See [LICENSE](LICENSE).
