#!/usr/bin/env python3
"""
Display enrichment results from Stage 2
"""

import sqlite3
import json
from pathlib import Path

def show_enrichment_stats(db_path):
    """Show statistics from the enriched database"""
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("="*80)
    print("STAGE 2 ENRICHMENT RESULTS")
    print("="*80)
    
    # Basic counts
    total_companies = cursor.execute("SELECT COUNT(*) FROM unique_companies").fetchone()[0]
    total_mentions = cursor.execute("SELECT COUNT(*) FROM company_mentions").fetchone()[0]
    total_pmcs = cursor.execute("SELECT COUNT(DISTINCT pmcid) FROM company_mentions").fetchone()[0]
    
    print(f"\nDataset Overview:")
    print(f"  PMC Articles: {total_pmcs}")
    print(f"  Company Mentions: {total_mentions}")
    print(f"  Unique Companies: {total_companies}")
    
    # API enrichment stats
    print(f"\nAPI Enrichment Results:")
    cursor.execute("""
        SELECT api_source, COUNT(DISTINCT company_name) as matches
        FROM company_api_results
        WHERE full_data IS NOT NULL
        GROUP BY api_source
        ORDER BY matches DESC
    """)
    
    api_stats = cursor.fetchall()
    total_api_results = sum(count for _, count in api_stats)
    
    for source, count in api_stats:
        pct = count / total_companies * 100 if total_companies > 0 else 0
        print(f"  {source:15s}: {count:4d} matches ({pct:5.1f}%)")
    
    # Companies with any enrichment
    cursor.execute("""
        SELECT COUNT(DISTINCT company_name) 
        FROM company_api_results
        WHERE full_data IS NOT NULL
    """)
    enriched_companies = cursor.fetchone()[0]
    pct = enriched_companies / total_companies * 100 if total_companies > 0 else 0
    
    print(f"\n  Companies with ANY API match: {enriched_companies} ({pct:.1f}%)")
    
    # Summary table stats
    cursor.execute("SELECT COUNT(*) FROM company_enrichment_summary")
    summary_count = cursor.fetchone()[0]
    print(f"  Companies in summary table: {summary_count}")
    
    # Show sample enriched companies
    print(f"\n" + "="*80)
    print("SAMPLE ENRICHED COMPANIES")
    print("="*80 + "\n")
    
    cursor.execute("""
        SELECT 
            company_name,
            ror_name,
            ror_similarity,
            wikidata_name,
            wikidata_similarity,
            google_kg_name,
            crossref_name
        FROM company_enrichment_summary
        WHERE ror_name IS NOT NULL OR wikidata_name IS NOT NULL
        LIMIT 10
    """)
    
    for row in cursor.fetchall():
        company, ror_name, ror_sim, wiki_name, wiki_sim, gkg_name, cf_name = row
        print(f"Company: {company}")
        if ror_name:
            print(f"  ROR: {ror_name} (similarity: {ror_sim:.2f})")
        if wiki_name:
            print(f"  Wikidata: {wiki_name} (similarity: {wiki_sim:.2f})")
        if gkg_name:
            print(f"  Google KG: {gkg_name}")
        if cf_name:
            print(f"  Crossref: {cf_name}")
        print()
    
    # Top mentioned companies
    print("="*80)
    print("TOP 10 MOST MENTIONED COMPANIES")
    print("="*80 + "\n")
    
    cursor.execute("""
        SELECT company_name, mention_count
        FROM unique_companies
        ORDER BY mention_count DESC
        LIMIT 10
    """)
    
    for i, (company, count) in enumerate(cursor.fetchall(), 1):
        print(f"{i:2d}. {company:40s} ({count} mentions)")
    
    conn.close()
    
    print("\n" + "="*80)
    print("Database enrichment complete and ready for Stage 3")
    print("="*80)

if __name__ == '__main__':
    db_path = Path(__file__).parent / 'data' / 'sample_200_enriched.db'
    if db_path.exists():
        show_enrichment_stats(str(db_path))
    else:
        print(f"Database not found: {db_path}")
        print("Run Stage 2 first: python run_all_stages.py")
