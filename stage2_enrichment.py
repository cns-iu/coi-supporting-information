#!/usr/bin/env python3
"""
Extract all unique company mentions from COI consensus output and enrich with APIs.
Creates a comprehensive database with PMCID-Company relationships.

Usage:
    python pre_enrich_from_consensus.py \\
        --input-json data/samples/01-coi_output_consensus_5_times.json \\
        --output-db databases/working/pre_enrichment_consensus.db \\
        --workers 40
"""

import sqlite3
import requests
import json
import time
import argparse
import logging
import random

from dotenv import load_dotenv
load_dotenv()
from typing import Dict, List, Optional, Tuple
from difflib import SequenceMatcher
from pathlib import Path
from tqdm import tqdm
from multiprocessing import Pool, Manager
from functools import partial
import re

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(processName)s] - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

try:
    from cleanco import basename as cleanco_basename
    HAS_CLEANCO = True
except ImportError:
    HAS_CLEANCO = False
    logger.warning("cleanco not installed - using fallback normalization")

class CompanyMention:
    """Represents a company mention with metadata"""
    def __init__(self, name: str, pmcid: str, evidence: str = "", index: int = 0):
        self.name = name
        self.pmcid = pmcid
        self.evidence = evidence
        self.index = index
        self.normalized_name = self.normalize_text(name)
    
    @staticmethod
    def normalize_text(text: str) -> str:
        """
        Normalize company name for searching (uses cleanco to remove designators).
        This is used for search/matching, not for storage.
        """
        if not text:
            return ""
        
        # First clean and lowercase
        normalized = text.lower().strip()
        
        # Use cleanco if available (better at removing corporate designators)
        if HAS_CLEANCO:
            try:
                normalized = cleanco_basename(normalized)
            except Exception:
                pass  # Fall back to manual cleaning
        else:
            # Fallback: manual suffix removal
            suffixes = ['Inc.', 'Inc', 'Corp.', 'Corp', 'LLC', 'Ltd.', 'Ltd', 
                        'Limited', 'GmbH', 'AG', 'SA', 'S.A.', 'N.V.', 'B.V.',
                        'Company', 'Co.', 'Co']
            
            for suffix in suffixes:
                normalized = re.sub(rf'\b{re.escape(suffix)}\b', '', normalized, flags=re.IGNORECASE)
        
        # Remove punctuation and extra spaces
        normalized = re.sub(r'[^\w\s]', ' ', normalized)
        normalized = re.sub(r'\s+', ' ', normalized).strip()
        return normalized

class CompanyEnricher:
    """Enrich companies with external APIs"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'COI-Enrichment/1.0 (mailto:cw19@iu.edu)'
        })
    
    def calculate_similarity(self, name1: str, name2: str) -> float:
        """Calculate similarity between two names"""
        return SequenceMatcher(
            None,
            CompanyMention.normalize_text(name1),
            CompanyMention.normalize_text(name2)
        ).ratio()
    
    def retry_with_backoff(self, func, max_retries=3, base_delay=1.0):
        """Retry with exponential backoff on rate limits"""
        for attempt in range(max_retries):
            try:
                result = func()
                if isinstance(result, requests.Response) and result.status_code == 429:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt) + random.uniform(0, 1)
                        logger.debug(f"Rate limited, retry {attempt+1}/{max_retries} after {delay:.1f}s")
                        time.sleep(delay)
                        continue
                return result
            except Exception as e:
                if '429' in str(e) and attempt < max_retries - 1:
                    delay = base_delay * (2 ** attempt) + random.uniform(0, 1)
                    time.sleep(delay)
                    continue
                raise
        return None
    
    def search_all_apis(self, company_name: str) -> Dict[str, List[Dict]]:
        """Search all APIs for a company"""
        # First search the main APIs
        results = {
            'crossref': self.search_crossref(company_name),
            'google_kg': self.search_google_kg(company_name),
            'wikidata': self.search_wikidata(company_name),
            'ror': self.search_ror(company_name),
            'duckduckgo': self.search_duckduckgo(company_name)
        }
        
        # Only use GLEIF if we have <2 matches from non-DuckDuckGo APIs
        non_ddg_matches = sum([
            1 for api in ['crossref', 'google_kg', 'wikidata', 'ror'] 
            if results.get(api, [])
        ])
        
        if non_ddg_matches < 2:
            logger.debug(f"Using GLEIF fallback for {company_name} (only {non_ddg_matches} matches)")
            results['gleif'] = self.search_gleif(company_name)
        else:
            results['gleif'] = []  # Skip GLEIF, already have good coverage
        
        return results
    
    def search_crossref(self, company_name: str) -> List[Dict]:
        """Search Crossref Funders"""
        try:
            def make_request():
                url = "https://api.crossref.org/funders"
                params = {'query': company_name, 'rows': 10, 'mailto': 'cw19@iu.edu'}
                return self.session.get(url, params=params, timeout=15)
            
            response = self.retry_with_backoff(make_request)
            if response and response.status_code == 200:
                items = response.json().get('message', {}).get('items', [])
                results = []
                for rank, item in enumerate(items, 1):
                    similarity = self.calculate_similarity(company_name, item.get('name', ''))
                    results.append({
                        'rank': rank,
                        'external_id': item.get('uri', '').replace('https://doi.org/', ''),
                        'name': item.get('name', ''),
                        'similarity': round(similarity, 3),
                        'full_data': item
                    })
                return results
        except Exception as e:
            logger.debug(f"Crossref error for {company_name}: {e}")
        return []
    
    def search_google_kg(self, company_name: str) -> List[Dict]:
        """Search Google Knowledge Graph"""
        if not self.api_key:
            return []
        try:
            def make_request():
                url = "https://kgsearch.googleapis.com/v1/entities:search"
                params = {'query': f"{company_name} company", 'key': self.api_key, 'limit': 10}
                return self.session.get(url, params=params, timeout=15)
            
            response = self.retry_with_backoff(make_request)
            if response and response.status_code == 200:
                elements = response.json().get('itemListElement', [])
                results = []
                for rank, element in enumerate(elements, 1):
                    result = element.get('result', {})
                    similarity = self.calculate_similarity(company_name, result.get('name', ''))
                    results.append({
                        'rank': rank,
                        'external_id': result.get('@id', ''),
                        'name': result.get('name', ''),
                        'similarity': round(similarity, 3),
                        'full_data': result
                    })
                return results
        except Exception as e:
            logger.debug(f"Google KG error for {company_name}: {e}")
        return []
    
    def search_wikidata(self, company_name: str) -> List[Dict]:
        """Search Wikidata"""
        try:
            def make_request():
                url = "https://www.wikidata.org/w/api.php"
                params = {'action': 'wbsearchentities', 'search': company_name, 
                         'language': 'en', 'limit': 10, 'format': 'json'}
                return self.session.get(url, params=params, timeout=15)
            
            response = self.retry_with_backoff(make_request)
            if response and response.status_code == 200:
                items = response.json().get('search', [])
                results = []
                for rank, item in enumerate(items, 1):
                    similarity = self.calculate_similarity(company_name, item.get('label', ''))
                    results.append({
                        'rank': rank,
                        'external_id': item.get('id'),
                        'name': item.get('label', ''),
                        'similarity': round(similarity, 3),
                        'full_data': item
                    })
                return results
        except Exception as e:
            logger.debug(f"Wikidata error for {company_name}: {e}")
        return []
    
    def search_ror(self, company_name: str) -> List[Dict]:
        """Search ROR"""
        try:
            def make_request():
                url = "https://api.ror.org/v2/organizations"
                params = {'query': company_name}
                return self.session.get(url, params=params, timeout=15)
            
            response = self.retry_with_backoff(make_request)
            if response and response.status_code == 200:
                items = response.json().get('items', [])
                results = []
                for rank, item in enumerate(items, 1):
                    names = item.get('names', [])
                    ror_name = ''
                    for name_obj in names:
                        if 'ror_display' in name_obj.get('types', []):
                            ror_name = name_obj.get('value', '')
                            break
                    if not ror_name and names:
                        ror_name = names[0].get('value', '')
                    
                    similarity = self.calculate_similarity(company_name, ror_name)
                    results.append({
                        'rank': rank,
                        'external_id': item.get('id', '').replace('https://ror.org/', ''),
                        'name': ror_name,
                        'similarity': round(similarity, 3),
                        'full_data': item
                    })
                return results
        except Exception as e:
            logger.debug(f"ROR error for {company_name}: {e}")
        return []
    
    def search_duckduckgo(self, company_name: str) -> List[Dict]:
        """Search DuckDuckGo"""
        try:
            from ddgs import DDGS
            
            with DDGS() as ddgs:
                search_results = list(ddgs.text(f"{company_name} company", max_results=5))
                results = []
                for rank, result in enumerate(search_results, 1):
                    results.append({
                        'rank': rank,
                        'external_id': result.get('href'),
                        'name': result.get('title', ''),
                        'similarity': 0.0,
                        'full_data': result
                    })
                return results
        except Exception as e:
            logger.debug(f"DuckDuckGo error for {company_name}: {e}")
        return []
    
    def search_gleif(self, company_name: str) -> List[Dict]:
        """Search GLEIF LEI database - use only for companies with <2 non-DuckDuckGo matches"""
        try:
            # Unlimited retries without delay (API is fast, just has 60/min limit)
            max_retries = 100  # Effectively unlimited for our use case
            for attempt in range(max_retries):
                try:
                    url = 'https://api.gleif.org/api/v1/fuzzycompletions'
                    params = {
                        'field': 'fulltext',
                        'q': company_name
                    }
                    headers = {
                        'Accept': 'application/vnd.api+json'
                    }
                    
                    response = requests.get(url, params=params, headers=headers, timeout=10)
                    
                    # If rate limited, keep retrying without delay
                    if response.status_code == 429:
                        logger.debug(f"GLEIF rate limit hit for {company_name}, retry {attempt+1}/{max_retries}")
                        continue  # Immediate retry
                    
                    response.raise_for_status()
                    data = response.json()
                    
                    results = []
                    if 'data' in data:
                        for rank, item in enumerate(data['data'][:10], 1):
                            lei_id = item.get('relationships', {}).get('lei-records', {}).get('data', {}).get('id', '')
                            company_value = item.get('attributes', {}).get('value', '')
                            
                            similarity = self.calculate_similarity(company_name, company_value)
                            results.append({
                                'rank': rank,
                                'external_id': lei_id,
                                'name': company_value,
                                'similarity': round(similarity, 3),
                                'full_data': item
                            })
                    
                    logger.info(f"GLEIF: Found {len(results)} results for {company_name}")
                    return results
                    
                except requests.exceptions.RequestException as e:
                    if attempt < max_retries - 1:
                        logger.debug(f"GLEIF error for {company_name}, retry {attempt+1}: {e}")
                        continue
                    else:
                        logger.debug(f"GLEIF final error for {company_name}: {e}")
                        return []
            
        except Exception as e:
            logger.debug(f"GLEIF outer error for {company_name}: {e}")
        return []

def extract_companies_with_pmcids(json_path: str) -> Tuple[List[CompanyMention], List[Dict]]:
    """Extract all company mentions with PMCIDs"""
    logger.info(f"Reading COI consensus output from: {json_path}")
    
    with open(json_path, 'r') as f:
        data = json.load(f)
    
    logger.info(f"Found {len(data)} PMC articles")
    
    all_mentions = []
    pmcid_company_map = []
    
    for entry in data:
        pmcid = entry.get('pmcid', '')
        companies = entry.get('companies', [])
        
        for company in companies:
            mention = CompanyMention(
                name=company.get('name', ''),
                pmcid=pmcid,
                evidence=company.get('evidence', ''),
                index=company.get('index', 0)
            )
            all_mentions.append(mention)
            
            # Track PMCID-Company relationship
            pmcid_company_map.append({
                'pmcid': pmcid,
                'company_name': company.get('name', ''),
                'company_index': company.get('index', 0),
                'evidence': company.get('evidence', '')
            })
    
    # Get unique companies
    unique_companies = {}
    for mention in all_mentions:
        if mention.normalized_name not in unique_companies:
            unique_companies[mention.normalized_name] = mention
    
    unique_list = list(unique_companies.values())
    
    logger.info(f"Extracted {len(all_mentions)} total mentions of {len(unique_list)} unique companies")
    logger.info(f"Created {len(pmcid_company_map)} PMCID-Company relationships")
    
    return unique_list, pmcid_company_map

def create_database(db_path: str):
    """Create database schema"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Company mentions table (all mentions)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_mentions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pmcid TEXT NOT NULL,
            company_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            company_index INTEGER,
            evidence TEXT,
            UNIQUE(pmcid, company_index)
        )
    """)
    
    # Unique companies table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS unique_companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL UNIQUE,
            normalized_name TEXT NOT NULL UNIQUE,
            mention_count INTEGER DEFAULT 1,
            enriched BOOLEAN DEFAULT 0
        )
    """)
    
    # API results (same as before)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_api_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            api_source TEXT NOT NULL,
            result_rank INTEGER,
            external_id TEXT,
            result_name TEXT,
            similarity_score REAL,
            full_data TEXT,
            search_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(company_name, api_source, result_rank)
        )
    """)
    
    # Summary table - includes GLEIF
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_enrichment_summary (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL UNIQUE,
            normalized_name TEXT NOT NULL,
            
            crossref_funder_doi TEXT,
            crossref_name TEXT,
            crossref_similarity REAL,
            
            google_kg_id TEXT,
            google_kg_name TEXT,
            google_kg_similarity REAL,
            
            wikidata_id TEXT,
            wikidata_name TEXT,
            wikidata_similarity REAL,
            
            ror_id TEXT,
            ror_name TEXT,
            ror_similarity REAL,
            
            gleif_lei TEXT,
            gleif_name TEXT,
            gleif_similarity REAL,
            
            duckduckgo_url TEXT,
            duckduckgo_snippet TEXT,
            
            enriched_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            total_apis_matched INTEGER
        )
    """)
    
    # Create indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mentions_pmcid ON company_mentions(pmcid)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mentions_name ON company_mentions(normalized_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_results_name ON company_api_results(company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_results_api ON company_api_results(api_source)")
    
    conn.commit()
    conn.close()
    logger.info("✓ Database schema created")

def save_mentions_to_db(db_path: str, mentions: List[CompanyMention], pmcid_map: List[Dict]):
    """Save all mentions and relationships to database"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Insert mentions
    for mention in mentions:
        cursor.execute("""
            INSERT OR REPLACE INTO company_mentions 
            (pmcid, company_name, normalized_name, company_index, evidence)
            VALUES (?, ?, ?, ?, ?)
        """, (mention.pmcid, mention.name, mention.normalized_name, mention.index, mention.evidence))
    
    # Count mentions per unique company
    unique_counts = {}
    for mention in mentions:
        unique_counts[mention.normalized_name] = unique_counts.get(mention.normalized_name, 0) + 1
    
    # Insert unique companies
    seen_names = set()
    for mention in mentions:
        if mention.normalized_name not in seen_names:
            cursor.execute("""
                INSERT OR REPLACE INTO unique_companies 
                (company_name, normalized_name, mention_count)
                VALUES (?, ?, ?)
            """, (mention.name, mention.normalized_name, unique_counts[mention.normalized_name]))
            seen_names.add(mention.normalized_name)
    
    conn.commit()
    conn.close()
    logger.info(f"✓ Saved {len(mentions)} mentions and {len(seen_names)} unique companies to database")

def worker_init(api_key):
    """Initialize worker"""
    global enricher
    enricher = CompanyEnricher(api_key)

def process_company(company_mention: CompanyMention) -> Dict:
    """Process a single company (called by worker)"""
    global enricher
    results = enricher.search_all_apis(company_mention.name)
    matched = sum([1 for r in results.values() if r])
    
    time.sleep(0.5)  # Rate limit protection
    
    return {
        'company_name': company_mention.name,
        'normalized_name': company_mention.normalized_name,
        'results': results,
        'matched_apis': matched
    }

def save_results_to_db(db_path: str, results: List[Dict]):
    """Save enrichment results to database"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    for result in results:
        company_name = result['company_name']
        normalized_name = result['normalized_name']
        all_results = result['results']
        
        # Insert API results
        for api_source, api_results in all_results.items():
            for api_result in api_results:
                cursor.execute("""
                    INSERT OR REPLACE INTO company_api_results 
                    (company_name, normalized_name, api_source, result_rank, 
                     external_id, result_name, similarity_score, full_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    company_name, normalized_name, api_source, api_result['rank'],
                    api_result.get('external_id'), api_result.get('name'),
                    api_result.get('similarity'), json.dumps(api_result.get('full_data'))
                ))
        
        # Insert summary
        best = {api: (results[0] if results else {}) for api, results in all_results.items()}
        
        cursor.execute("""
            INSERT OR REPLACE INTO company_enrichment_summary
            (company_name, normalized_name, total_apis_matched,
             crossref_funder_doi, crossref_name, crossref_similarity,
             google_kg_id, google_kg_name, google_kg_similarity,
             wikidata_id, wikidata_name, wikidata_similarity,
             ror_id, ror_name, ror_similarity,
             gleif_lei, gleif_name, gleif_similarity,
             duckduckgo_url, duckduckgo_snippet)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            company_name, normalized_name, result['matched_apis'],
            best['crossref'].get('external_id'), best['crossref'].get('name'), best['crossref'].get('similarity'),
            best['google_kg'].get('external_id'), best['google_kg'].get('name'), best['google_kg'].get('similarity'),
            best['wikidata'].get('external_id'), best['wikidata'].get('name'), best['wikidata'].get('similarity'),
            best['ror'].get('external_id'), best['ror'].get('name'), best['ror'].get('similarity'),
            best['gleif'].get('external_id'), best['gleif'].get('name'), best['gleif'].get('similarity'),
            best['duckduckgo'].get('external_id'), best['duckduckgo'].get('full_data', {}).get('body', '')
        ))
        
        # Mark as enriched
        cursor.execute("""
            UPDATE unique_companies SET enriched = 1 
            WHERE normalized_name = ?
        """, (normalized_name,))
    
    conn.commit()
    conn.close()

def main():
    import os
    
    parser = argparse.ArgumentParser(description='Pre-enrich companies from COI consensus output')
    parser.add_argument('--input-json', required=True, help='Input JSON with COI consensus output')
    parser.add_argument('--output-db', required=True, help='Output SQLite database')
    parser.add_argument('--workers', type=int, default=40, help='Number of parallel workers')
    parser.add_argument('--limit', type=int, help='Limit number of companies (for testing)')
    parser.add_argument('--config', default='config/api_keys.json', help='Config file with API keys')
    
    args = parser.parse_args()
    
    # Load API key - try .env first, then config file
    api_key = os.getenv('GOOGLE_KG_API_KEY', '')
    
    if api_key:
        logger.info(f" Loaded Google API key from .env")
    else:
        # Fallback to config file
        config_path = Path(args.config)
        if config_path.exists():
            with open(config_path, 'r') as f:
                config = json.load(f)
                api_key = config.get('google_kg_api_key', '')
                logger.info(f"✓ Loaded API key from {args.config}")
        else:
            # No API key available - continue without Google KG enrichment
            logger.warning(f" No Google KG API key found (optional). Proceeding with other APIs only.")
            api_key = ''
    
    # Check if database exists and has data
    db_exists = Path(args.output_db).exists()
    
    if db_exists:
        # Resume mode - just load companies that need enrichment
        logger.info(f"✓ Database exists - RESUMING from where it left off")
        conn = sqlite3.connect(args.output_db)
        cursor = conn.cursor()
        
        # Get companies that haven't been enriched yet
        cursor.execute("""
            SELECT company_name, normalized_name 
            FROM unique_companies 
            WHERE enriched = 0
        """)
        unenriched = cursor.fetchall()
        
        # Get total counts
        cursor.execute("SELECT COUNT(*) FROM unique_companies")
        total_companies = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM unique_companies WHERE enriched = 1")
        already_enriched = cursor.fetchone()[0]
        
        conn.close()
        
        # Create CompanyMention objects for unenriched companies
        unique_companies = [
            CompanyMention(name=name, pmcid='', evidence='', index=0)
            for name, norm_name in unenriched
        ]
        
        logger.info(f"✓ Already enriched: {already_enriched}/{total_companies} companies")
        logger.info(f"✓ Remaining to enrich: {len(unique_companies)} companies")
        
    else:
        # Fresh start - extract everything
        logger.info(f"✓ Starting fresh enrichment")
        
        # Extract companies with PMCIDs
        mentions, pmcid_map = extract_companies_with_pmcids(args.input_json)
        
        # Create database
        create_database(args.output_db)
        
        # Save mentions and relationships
        save_mentions_to_db(args.output_db, mentions, pmcid_map)
        
        # Get unique companies for enrichment
        unique_companies = list({m.normalized_name: m for m in mentions}.values())
    
    if args.limit:
        unique_companies = unique_companies[:args.limit]
        logger.info(f"Limited to first {args.limit} companies")
    
    logger.info(f"\n{'='*80}")
    logger.info(f"Starting enrichment with {args.workers} workers")
    logger.info(f"Total unique companies: {len(unique_companies)}")
    logger.info(f"{'='*80}\n")
    
    # Process with multiprocessing
    results = []
    with Pool(processes=args.workers, initializer=worker_init, initargs=(api_key,)) as pool:
        with tqdm(total=len(unique_companies), desc="Enriching", unit="company") as pbar:
            for result in pool.imap_unordered(process_company, unique_companies):
                results.append(result)
                pbar.set_postfix({'matched': len(results)})
                pbar.update(1)
                
                # Save in batches
                if len(results) % 100 == 0:
                    logger.info(f"Saving batch of {len(results)} results...")
                    save_results_to_db(args.output_db, results)
    
    # Final save
    logger.info("Saving final results...")
    save_results_to_db(args.output_db, results)
    
    # Print statistics
    logger.info(f"\n{'='*80}")
    logger.info("ENRICHMENT COMPLETE!")
    logger.info(f"{'='*80}")
    logger.info(f"Total unique companies: {len(unique_companies)}")
    logger.info(f"Successfully processed: {len(results)}")
    
    if results:
        stats = {
            'crossref': sum(1 for r in results if r['results']['crossref']),
            'google_kg': sum(1 for r in results if r['results']['google_kg']),
            'wikidata': sum(1 for r in results if r['results']['wikidata']),
            'ror': sum(1 for r in results if r['results']['ror']),
            'duckduckgo': sum(1 for r in results if r['results']['duckduckgo'])
        }
        
        logger.info(f"\nAPI Match Rates:")
        for api, count in stats.items():
            logger.info(f"  {api:15s}: {count:4d} ({count/len(results)*100:.1f}%)")
    else:
        logger.info(f"\nNo new companies to process - all already enriched!")
    
    logger.info(f"\nDatabase: {args.output_db}")
    logger.info(f"{'='*80}\n")

if __name__ == '__main__':
    main()
