#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
01_build_network.py

Build institution-company bipartite network.

Inputs:
  - data/coi.csv
  - data/aa.csv
  - data/author_match.csv

Outputs:
  - data/network.csv (edge list)
"""

import pandas as pd
import re

# ===================== Configuration =====================

# Input files
COI_FILE = "data/coi.csv"
AA_FILE = "data/aa.csv"
MATCH_FILE = "data/author_match.csv"

# Output file
OUTPUT_CSV = "data/network.csv"

# ===================== Helper Functions =====================

def norm_str(s):
    """Normalize string: lowercase, strip, compress whitespace"""
    if pd.isna(s):
        return ""
    s = str(s).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def strip_trailing_parentheses(text):
    """Remove trailing parentheses (usually country names)"""
    if text is None or pd.isna(text):
        return None
    t = str(text).strip()
    t = re.sub(r"\s*\([^()]*\)\s*$", "", t)
    return t.strip()


# ===================== Main Program =====================

def main():
    print("=" * 60)
    print("Building Institution-Company Bipartite Network")
    print("=" * 60)
    
    # Step 1: Loading author matching data
    print("\n[Step 1] Loading author matching data...")
    df_match = pd.read_csv(MATCH_FILE)
    print(f"  Records: {len(df_match):,}")
    
    # Keep only successfully matched records
    df_match = df_match[df_match["matched_author_name"].notna()].copy()
    print(f"  Matched records: {len(df_match):,}")
    
    # Create normalized keys
    df_match["pmcid_key"] = df_match["pmcid"].astype(str).str.strip().str.lower()
    df_match["pubmed_key"] = df_match["pubmed_name"].apply(norm_str)
    df_match["matched_author_key"] = df_match["matched_author_name"].apply(norm_str)
    
    # Step 2: Loading COI data, get company names
    print("\n[Step 2] Loading COI data...")
    df_coi = pd.read_csv(COI_FILE)
    print(f"  Records: {len(df_coi):,}")
    
    df_coi["pmcid_key"] = df_coi["pmcid"].astype(str).str.strip().str.lower()
    df_coi["pubmed_key"] = df_coi["pubmed_name"].apply(norm_str)
    
    # Merge to get company names
    df_coi_small = df_coi[["pmcid_key", "pubmed_key", "O-NORM_new"]].drop_duplicates()
    
    print("  Merging matching data with COI data...")
    df_match_coi = df_match.merge(
        df_coi_small,
        how="inner",
        on=["pmcid_key", "pubmed_key"]
    )
    print(f"  Merged records: {len(df_match_coi):,}")
    
    # Step 3: Loading AA data, get institutions
    print("\n[Step 3] Loading AA data...")
    df_aa = pd.read_csv(AA_FILE)
    print(f"  Records: {len(df_aa):,}")
    
    df_aa = df_aa.drop_duplicates()
    df_aa["pmcid_key"] = df_aa["pmcid"].astype(str).str.strip().str.lower()
    df_aa["author_key"] = df_aa["author_name"].apply(norm_str)
    
    df_aa_small = df_aa[["pmcid_key", "author_key", "institution_name"]].drop_duplicates()
    
    print("  Merging to get institution info...")
    df_full = df_match_coi.merge(
        df_aa_small,
        how="left",
        left_on=["pmcid_key", "matched_author_key"],
        right_on=["pmcid_key", "author_key"]
    )
    
    # Step 4: Clean and filter
    print("\n[Step 4] Cleaning data...")
    
    # Clean institution names (remove trailing parentheses)
    df_full["institution_clean"] = df_full["institution_name"].apply(strip_trailing_parentheses)
    
    # Filter empty values
    mask = (
        df_full["institution_clean"].notna() & 
        (df_full["institution_clean"].astype(str).str.strip() != "") &
        df_full["O-NORM_new"].notna() &
        (df_full["O-NORM_new"].astype(str).str.strip() != "")
    )
    df_edges = df_full.loc[mask].copy()
    print(f"  Valid records: {len(df_edges):,}")
    
    df_edges["pmcid_str"] = df_edges["pmcid"].astype(str)
    df_edges["matched_author_str"] = df_edges["matched_author_name"].astype(str).str.strip()
    
    # Step 5: Aggregate to build edges
    print("\n[Step 5] Building network edges...")
    
    # Aggregate by (pmcid, institution, company)
    grouped = (
        df_edges
        .groupby(["pmcid_str", "institution_clean", "O-NORM_new"], as_index=False)
        .agg(weight=("matched_author_str", lambda s: s.dropna().nunique()))
    )
    
    # Calculate global statistics
    summary = (
        df_edges
        .groupby(["institution_clean", "O-NORM_new"], as_index=False)
        .agg(
            n_authors_total=("matched_author_str", "size"),
            n_pmcids_total=("pmcid_str", "nunique")
        )
    )
    
    # Step 6: Preparing output
    print("\n[Step 6] Preparing output...")
    
    network_df = grouped.rename(columns={
        "pmcid_str": "pmcid",
        "institution_clean": "institution",
    })
    
    summary_renamed = summary.rename(columns={
        "institution_clean": "institution",
    })
    
    network_df = network_df.merge(
        summary_renamed,
        how="left",
        on=["institution", "O-NORM_new"]
    )
    
    network_df = network_df[
        ["pmcid", "institution", "O-NORM_new", "weight", "n_authors_total", "n_pmcids_total"]
    ]
    
    print(f"  Network edges: {len(network_df):,}")
    print(f"  Institutions: {network_df['institution'].nunique():,}")
    print(f"  Companies: {network_df['O-NORM_new'].nunique():,}")
    print(f"  Papers: {network_df['pmcid'].nunique():,}")
    
    # Save
    network_df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
    print(f"\n✅ Network saved to: {OUTPUT_CSV}")
    
    print("\n" + "=" * 60)
    print("Column descriptions:")
    print("  pmcid          - Paper ID")
    print("  institution    - Institution name (from AA)")
    print("  O-NORM_new     - Company name (from COI)")
    print("  weight         - Number of authors in this edge per paper")
    print("  n_authors_total- Total author occurrences for this edge")
    print("  n_pmcids_total - Number of papers containing this edge")
    print("=" * 60)


if __name__ == "__main__":
    main()
