#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prepare Sample Data for GitHub Repository

This script extracts required columns from the full datasets and creates
sample files for the GitHub repository.

Input files (full datasets):
- 01-20-merged_canonical_companies_fully_mapped.csv
- AA_affiliations_final_02.csv

Output files (sample with required columns only):
- sample_coi_data.csv (pmcid, pubmed_name)
- sample_aa_data.csv (pmcid, author_name, author_name_raw)
"""

import pandas as pd
from datetime import datetime

# Input files
INPUT_COI_FILE = '../../data/01-20-merged_canonical_companies_fully_mapped.csv'
INPUT_AA_FILE = '../../data/AA_affiliations_final_02.csv'

# Output files
OUTPUT_COI_FILE = '../data/sample_coi_data.csv'
OUTPUT_AA_FILE = '../data/sample_aa_data.csv'

def main():
    start_time = datetime.now()
    
    print("="*80)
    print("Preparing Sample Data for GitHub Repository")
    print("="*80)
    print(f"Start time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 1. Process COI data
    print("\n1. Processing COI data...")
    print(f"   Reading: {INPUT_COI_FILE}")
    
    df_coi = pd.read_csv(INPUT_COI_FILE)
    print(f"   Original records: {len(df_coi):,}")
    print(f"   Original columns: {len(df_coi.columns)}")
    
    # Extract required columns
    df_coi_sample = df_coi[['pmcid', 'pubmed_name']].copy()
    
    # Remove duplicates
    df_coi_sample = df_coi_sample.drop_duplicates()
    
    print(f"   After deduplication: {len(df_coi_sample):,}")
    print(f"   Selected columns: {list(df_coi_sample.columns)}")
    
    # Save
    df_coi_sample.to_csv(OUTPUT_COI_FILE, index=False)
    print(f"   Saved: {OUTPUT_COI_FILE}")
    
    # 2. Process AA data
    print("\n2. Processing AA data...")
    print(f"   Reading: {INPUT_AA_FILE}")
    
    df_aa = pd.read_csv(INPUT_AA_FILE)
    print(f"   Original records: {len(df_aa):,}")
    print(f"   Original columns: {len(df_aa.columns)}")
    
    # Extract required columns
    df_aa_sample = df_aa[['pmcid', 'author_name', 'author_name_raw']].copy()
    
    # Remove duplicates
    df_aa_sample = df_aa_sample.drop_duplicates()
    
    print(f"   After deduplication: {len(df_aa_sample):,}")
    print(f"   Selected columns: {list(df_aa_sample.columns)}")
    
    # Save
    df_aa_sample.to_csv(OUTPUT_AA_FILE, index=False)
    print(f"   Saved: {OUTPUT_AA_FILE}")
    
    # 3. Summary
    print(f"\n{'='*80}")
    print("Data Preparation Complete")
    print(f"{'='*80}")
    
    print(f"\nOutput files created:")
    print(f"  1. {OUTPUT_COI_FILE}")
    print(f"     - Records: {len(df_coi_sample):,}")
    print(f"     - Columns: {list(df_coi_sample.columns)}")
    print(f"     - File size reduction: {(1 - 2/len(df_coi.columns))*100:.1f}%")
    
    print(f"\n  2. {OUTPUT_AA_FILE}")
    print(f"     - Records: {len(df_aa_sample):,}")
    print(f"     - Columns: {list(df_aa_sample.columns)}")
    print(f"     - File size reduction: {(1 - 3/len(df_aa.columns))*100:.1f}%")
    
    # 4. Data overview
    print(f"\n{'='*80}")
    print("Data Overview")
    print(f"{'='*80}")
    
    # PMCIDs
    coi_pmcids = set(df_coi_sample['pmcid'].unique())
    aa_pmcids = set(df_aa_sample['pmcid'].unique())
    common_pmcids = coi_pmcids.intersection(aa_pmcids)
    
    print(f"\nPMCID Coverage:")
    print(f"  COI unique PMCIDs: {len(coi_pmcids):,}")
    print(f"  AA unique PMCIDs: {len(aa_pmcids):,}")
    print(f"  Common PMCIDs: {len(common_pmcids):,}")
    print(f"  Coverage rate: {len(common_pmcids)/len(coi_pmcids)*100:.2f}%")
    
    # Sample records
    print(f"\n{'='*80}")
    print("Sample Records")
    print(f"{'='*80}")
    
    print(f"\nCOI Data Sample (first 5 records):")
    print(df_coi_sample.head())
    
    print(f"\nAA Data Sample (first 5 records):")
    print(df_aa_sample.head())
    
    # Completion time
    end_time = datetime.now()
    duration = end_time - start_time
    
    print(f"\n{'='*80}")
    print(f"Preparation Complete")
    print(f"{'='*80}")
    print(f"End time: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Duration: {duration}")
    
    print(f"\nNext step:")
    print(f"  Run: python author_matching_pipeline.py")


if __name__ == '__main__':
    main()
