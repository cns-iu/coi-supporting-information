#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Step 01: Build Institution-Company Network

This script constructs a bipartite network connecting institutions and companies
based on author affiliations and COI declarations.

Input files:
  - Author matching file (matched_integrated.csv)
  - COI declarations (merged_canonical_companies_fully_mapped.csv)
  - Author-affiliation file (AA_affiliations_final.csv)

Output:
  - institution_company_network.csv: Network edge list with weights
"""

import pandas as pd
import re
from pathlib import Path

# ===================== Configuration =====================

# Input files
MAP_FILE = "../data/author_match.csv"
COI_FILE = "../data/COI_companies.csv"
AI_FILE = "../data/AA_institutions.csv"

# Output files
OUTPUT_DIR = "../data"
OUTPUT_CSV = "network.csv"

# ===================== Helper Functions =====================

def normalize_string(s):
    """
    Simple normalization: convert to lowercase, strip spaces, compress whitespace.
    """
    if pd.isna(s):
        return ""
    s = str(s).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def strip_trailing_parentheses(text):
    """
    Remove trailing parentheses (typically country names).
    Example: 'ABC Hospital (Japan)' -> 'ABC Hospital'
    """
    if text is None or pd.isna(text):
        return None
    t = str(text).strip()
    # Remove trailing ' (...)'
    t = re.sub(r"\s*\([^()]*\)\s*$", "", t)
    return t.strip()


# ===================== Main Pipeline =====================

def main():
    print("="*80)
    print("Step 01: Building Institution-Company Network")
    print("="*80)
    print()
    
    # Create output directory
    Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)
    
    # ===================== STEP 1. Load mapping file =====================
    
    print("Loading author matching file...")
    df_map = pd.read_csv(MAP_FILE)
    
    print(f"Total records: {len(df_map):,}")
    
    # Check required columns
    required_cols = ["pmcid", "author_name", "matched_name"]
    for col in required_cols:
        if col not in df_map.columns:
            raise ValueError(f"Missing column in mapping file: {col}")
    
    # Keep only records with matched_name
    df_map = df_map[df_map["matched_name"].notna()].copy()
    print(f"Records with matched authors: {len(df_map):,}")
    
    # Create normalized keys
    df_map["pmcid_key"] = df_map["pmcid"].astype(str).str.strip().str.lower()
    df_map["pubmed_key"] = df_map["author_name"].apply(normalize_string)
    df_map["matched_author_key"] = df_map["matched_name"].apply(normalize_string)
    
    
    # ===================== STEP 2. Load COI file and get O-NORM =====================
    
    print("\nLoading COI declarations file...")
    df_coi = pd.read_csv(COI_FILE)
    
    for col in ["pmcid", "author_name", "company_normalized"]:
        if col not in df_coi.columns:
            raise ValueError(f"Missing column in COI file: {col}")
    
    df_coi["pmcid_key"] = df_coi["pmcid"].astype(str).str.strip().str.lower()
    df_coi["pubmed_key"] = df_coi["author_name"].apply(normalize_string)
    
    # Use (pmcid, author_name) tuple to match company_normalized
    df_coi_small = df_coi[["pmcid_key", "pubmed_key", "company_normalized"]].drop_duplicates()
    
    print("Merging mapping file with COI to get company_normalized (using pmcid + author_name)...")
    
    df_map_coi = df_map.merge(
        df_coi_small,
        how="inner",  # Inner join: keep only records present in both
        on=["pmcid_key", "pubmed_key"]
    )
    
    print(f"Successfully matched records: {len(df_map_coi):,} (original: {len(df_map):,})")
    
    
    # ===================== STEP 3. Load author-affiliation file =====================
    
    print("\nLoading author-affiliation file...")
    df_ai = pd.read_csv(AI_FILE)
    
    for col in ["pmcid", "author_name", "institution"]:
        if col not in df_ai.columns:
            raise ValueError(f"Missing column in affiliation file: {col}")
    
    df_ai["pmcid_key"] = df_ai["pmcid"].astype(str).str.strip().str.lower()
    df_ai["author_key"] = df_ai["author_name"].apply(normalize_string)
    
    df_ai_small = df_ai[
        ["pmcid_key", "author_key", "institution"]
    ].drop_duplicates()
    
    print("Merging with author-affiliation data to get institution information...")
    df_full = df_map_coi.merge(
        df_ai_small,
        how="left",
        left_on=["pmcid_key", "matched_author_key"],
        right_on=["pmcid_key", "author_key"]
    )
    
    
    # ===================== STEP 4. Select institution field and clean =====================
    
    print("\nSelecting institution field and cleaning trailing parentheses...")
    
    # Use institution field directly
    df_full["institution_raw"] = df_full["institution"]
    df_full["institution_clean"] = df_full["institution_raw"].apply(strip_trailing_parentheses)
    
    # Use company_normalized as company name
    if "company_normalized" not in df_full.columns:
        raise ValueError("Missing 'company_normalized' column in merged data.")
    
    df_full["company_final"] = df_full["company_normalized"]
    
    
    # ===================== STEP 5. Filter out empty institutions or companies =====================
    
    # Keep original pmcid and author names
    df_full["pmcid_str"] = df_full["pmcid"].astype(str)
    df_full["matched_author_str"] = df_full["matched_name"].astype(str).str.strip()
    df_full.loc[df_full["matched_author_str"] == "", "matched_author_str"] = pd.NA
    
    inst_notna = df_full["institution_clean"].notna().values
    inst_notempty = df_full["institution_clean"].astype(str).str.strip().ne("").values
    
    comp_notna = df_full["company_final"].notna().values
    comp_notempty = df_full["company_final"].astype(str).str.strip().ne("").values
    
    mask = inst_notna & inst_notempty & comp_notna & comp_notempty
    
    df_edges = df_full.loc[mask].copy()
    
    print(f"Valid institution-company records (author-level): {len(df_edges):,}")
    
    # Clean for aggregation
    df_edges["institution_clean"] = df_edges["institution_clean"].astype(str).str.strip()
    df_edges["company_final"] = df_edges["company_final"].astype(str).str.strip()
    
    # Statistics
    n_authors_total = df_edges["matched_author_str"].dropna().nunique()
    n_pmcids_total = df_edges["pmcid_str"].nunique()
    print(f"Unique authors in network: {n_authors_total:,}")
    print(f"Unique PMCIDs in network: {n_pmcids_total:,}")
    
    
    # ===================== STEP 6. Aggregate by (pmcid, institution, company) =====================
    
    print("\nAggregating by (pmcid, institution, company)...")
    
    grouped = (
        df_edges
        .groupby(["pmcid_str", "institution_clean", "company_final"], as_index=False)
        .agg(
            weight=("matched_author_str", lambda s: s.dropna().nunique())  # Authors per article
        )
    )
    
    
    # ===================== STEP 7. Calculate global author and PMCID counts =====================
    
    print("Calculating global author appearances and PMCID counts per edge...")
    
    summary = (
        df_edges
        .groupby(["institution_clean", "company_final"], as_index=False)
        .agg(
            n_authors_total=("matched_author_str", "size"),  # Total appearances (not unique)
            n_pmcids_total=("pmcid_str", "nunique")
        )
    )
    
    
    # ===================== STEP 8. Merge and finalize output =====================
    
    network_df = grouped.rename(
        columns={
            "pmcid_str": "pmcid",
            "institution_clean": "institution",
            "company_final": "company"
        }
    )
    
    summary_renamed = summary.rename(
        columns={
            "institution_clean": "institution",
            "company_final": "company"
        }
    )
    
    network_df = network_df.merge(
        summary_renamed,
        how="left",
        on=["institution", "company"]
    )
    
    # Output column order (simplified: pmcid, institution, company, weight)
    network_df = network_df[
        ["pmcid", "institution", "company", "weight"]
    ]
    
    print(f"Final network edges (pmcid-level): {len(network_df):,}")
    
    
    # ===================== STEP 9. Save results =====================
    
    output_path = Path(OUTPUT_DIR) / OUTPUT_CSV
    print(f"\nSaving results to: {output_path}")
    network_df.to_csv(output_path, index=False, encoding="utf-8-sig")
    
    print("\n" + "="*80)
    print("✅ Network construction complete!")
    print("="*80)
    print(f"\nSaved institution-company network to: {output_path}")
    print("\nColumn descriptions:")
    print("  pmcid       = PubMed Central ID")
    print("  institution = Academic institution (cleaned)")
    print("  company     = Standardized company name (ROR-matched)")
    print("  weight      = Number of unique authors for this edge within the article")
    print()
    
    # Summary statistics
    print("Network Summary:")
    print(f"  Total edges: {len(network_df):,}")
    print(f"  Unique institutions: {network_df['institution'].nunique():,}")
    print(f"  Unique companies: {network_df['company'].nunique():,}")
    print(f"  Unique PMCIDs: {network_df['pmcid'].nunique():,}")
    print()


if __name__ == "__main__":
    main()
