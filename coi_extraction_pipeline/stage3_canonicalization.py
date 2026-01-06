#!/usr/bin/env python3
"""
Process ALL company mentions from full dataset with LLM canonicalization.
Keeps original legal names for profit detection.
"""

import json
import sqlite3
import sys

from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from typing import Dict, List
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import time

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from llm_judge_v2 import LLMJudgeV2
from normalize import normalize_display

# Thread-safe database lock
db_lock = threading.Lock()

def execute_with_retry(conn, query, params=(), max_retries=20, initial_delay=0.1):
    """Execute a database query with exponential backoff retry on lock"""
    delay = initial_delay
    for attempt in range(max_retries):
        try:
            cur = conn.cursor()
            cur.execute(query, params)
            return cur
        except sqlite3.OperationalError as e:
            if 'locked' in str(e) and attempt < max_retries - 1:
                time.sleep(delay + random.uniform(0, delay))  # Add jitter
                delay = min(delay * 2, 5.0)  # Cap at 5 seconds
            else:
                raise
    raise sqlite3.OperationalError("Max retries exceeded")

import random

def load_coi_data(filepath: str) -> List:
    """Load COI JSON data"""
    print(f"Loading {filepath}...")
    with open(filepath, 'r') as f:
        return json.load(f)

def extract_company_mentions(data: List) -> List[Dict]:
    """Extract all company mentions from COI data"""
    mentions = []
    for doc in data:
        doc_id = doc.get('pmcid', 'unknown')
        for company in doc.get('companies', []):
            company_name = company.get('name', '')
            if company_name and company_name.strip():
                mentions.append({
                    'doc_id': doc_id,
                    'original': company_name,  # Keep legal name
                    'normalized': normalize_display(company_name),
                    'confidence': company.get('confidence', 0.0)
                })
    return mentions

def process_company_group(args):
    """Process a single company group (thread-safe)"""
    normalized, group, db_path, cache_path, api_url, api_key, item_num, total = args
    
    try:
        # Create judge instance in this thread
        judge = LLMJudgeV2(
            canonical_db_path=db_path,
            cache_db_path=cache_path,
            api_url=api_url,
            api_key=api_key
        )
        
        # Get LLM decision (uses original legal name for profit detection)
        decision = judge.judge(group[0]['original'], normalized)
        
        # Write to database (thread-safe with retry)
        with db_lock:
            conn = sqlite3.connect(db_path, timeout=60.0)  # 60 second timeout
            conn.execute("PRAGMA journal_mode=WAL")  # Enable WAL mode for better concurrency
            conn.execute("PRAGMA busy_timeout=60000")  # 60 second busy timeout
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            
            try:
                canonical_id = None
                display_name = decision.canonical_name or normalized
                
                if decision.decision == 'api' and decision.external_id:
                    # API match - create or update canonical with external ID
                    cur = execute_with_retry(conn, '''
                        SELECT id FROM canonical_companies 
                        WHERE namespace = ? AND external_id = ?
                    ''', (decision.namespace, decision.external_id))
                    existing = cur.fetchone()
                    
                    if existing:
                        canonical_id = existing[0]
                    else:
                        cur = execute_with_retry(conn, '''
                            INSERT INTO canonical_companies 
                            (display_name, legal_name, namespace, external_id, confidence, 
                             profit_score, profit_evidence, for_profit_score, non_profit_score,
                             for_profit_evidence, non_profit_evidence)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (display_name, decision.legal_name, decision.namespace, 
                              decision.external_id, decision.confidence, decision.profit_score, 
                              decision.profit_evidence, decision.for_profit_score, decision.non_profit_score,
                              decision.for_profit_evidence, decision.non_profit_evidence))
                        canonical_id = cur.lastrowid
                        
                elif decision.decision == 'db' and decision.canonical_id:
                    canonical_id = decision.canonical_id
                    
                    # Check if LLM suggested a better canonical name (shorter/cleaner)
                    # and update it if it's different and better
                    if display_name and display_name != decision.legal_name:
                        cur = execute_with_retry(conn, '''
                            SELECT display_name FROM canonical_companies WHERE id = ?
                        ''', (canonical_id,))
                        current = cur.fetchone()
                        if current and current[0] != display_name:
                            # LLM suggested a different name - update if shorter or cleaner
                            if len(display_name) < len(current[0]) or display_name.lower().strip() != current[0].lower().strip():
                                execute_with_retry(conn, '''
                                    UPDATE canonical_companies 
                                    SET display_name = ?
                                    WHERE id = ?
                                ''', (display_name, canonical_id))
                    
                elif decision.decision == 'new':
                    # Check if display_name exists (case-insensitive)
                    cur = execute_with_retry(conn, '''
                        SELECT id FROM canonical_companies 
                        WHERE display_name = ? COLLATE NOCASE AND namespace IS NULL AND external_id IS NULL
                    ''', (display_name,))
                    existing = cur.fetchone()
                    
                    if existing:
                        canonical_id = existing[0]
                    else:
                        # Check if legal_name conflicts
                        legal_name = group[0]['original']
                        cur = execute_with_retry(conn, '''
                            SELECT id, display_name FROM canonical_companies 
                            WHERE legal_name = ? COLLATE NOCASE
                        ''', (legal_name,))
                        existing_legal = cur.fetchone()
                        
                        if existing_legal:
                            canonical_id = existing_legal[0]
                        else:
                            cur = execute_with_retry(conn, '''
                                INSERT INTO canonical_companies 
                                (display_name, legal_name, confidence, profit_score, profit_evidence,
                                 for_profit_score, non_profit_score, for_profit_evidence, non_profit_evidence)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ''', (display_name, legal_name, decision.confidence, 
                                  decision.profit_score, decision.profit_evidence,
                                  decision.for_profit_score, decision.non_profit_score,
                                  decision.for_profit_evidence, decision.non_profit_evidence))
                            canonical_id = cur.lastrowid
                
                if canonical_id:
                    # Add variant to FTS index
                    execute_with_retry(conn, '''
                        INSERT OR IGNORE INTO company_variants_fts (variant_name, canonical_id)
                        VALUES (?, ?)
                    ''', (normalized, canonical_id))
                    
                    # Add variant to variants table
                    execute_with_retry(conn, '''
                        INSERT OR IGNORE INTO company_variants (canonical_id, variant_name, variant_type)
                        VALUES (?, ?, ?)
                    ''', (canonical_id, normalized, 'display'))
                    
                    # Map all mentions in group to this canonical
                    for mention in group:
                        execute_with_retry(conn, '''
                            INSERT INTO mention_to_canonical 
                            (doc_id, original_mention, normalized_mention, canonical_id, 
                             decision_type, confidence, evidence)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        ''', (mention['doc_id'], mention['original'], mention['normalized'],
                              canonical_id, decision.decision, decision.confidence, 
                              decision.evidence))
                    
                    conn.commit()
            finally:
                conn.close()
        
        return {
            'success': True,
            'item_num': item_num,
            'normalized': normalized,
            'decision': decision.decision,
            'canonical_id': canonical_id,
            'mention_count': len(group),
            'profit_score': decision.profit_score
        }
        
    except Exception as e:
        return {
            'success': False,
            'item_num': item_num,
            'normalized': normalized,
            'error': str(e)
        }

def main():
    import argparse
    import os
    
    parser = argparse.ArgumentParser(description='Stage 3: Company Canonicalization')
    parser.add_argument('--input-json', default='data/stage1_extracted.json',
                        help='Input JSON file from stage 1')
    parser.add_argument('--output-db', default='data/stage3_canonical.db',
                        help='Output canonical database path')
    parser.add_argument('--enrichment-db', default='data/stage2_enrichment.db',
                        help='Stage 2 enrichment database for API cache')
    parser.add_argument('--workers', type=int, default=1,
                        help='Number of parallel workers')
    args = parser.parse_args()
    
    INPUT_FILE = args.input_json
    DB_PATH = args.output_db
    API_CACHE_DB = args.enrichment_db
    NUM_WORKERS = args.workers
    
    print("="*80)
    print("LLM-First Canonicalization Pipeline - Pipeline Data")
    print(f"Input: {INPUT_FILE}")
    print(f"Output DB: {DB_PATH}")
    print(f"Enrichment DB: {API_CACHE_DB}")
    print(f"Workers: {NUM_WORKERS}")
    print("="*80)
    
    # Initialize database only if it doesn't exist
    if not os.path.exists(DB_PATH):
        print(f"\nInitializing database {DB_PATH}...")
        import subprocess
        schema_path = Path(__file__).parent / 'data' / 'schema_llm.sql'
        subprocess.run(['sqlite3', DB_PATH, f'.read {schema_path}'], check=True)
    else:
        print(f"\nUsing existing database {DB_PATH}...")
    
    # Fix cache table schema
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS llm_canonical_cache (
            cache_key TEXT PRIMARY KEY,
            normalized_name TEXT NOT NULL,
            prompt_hash TEXT NOT NULL,
            answer_id TEXT,
            reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()
    
    # Load data
    print(f"\nLoading data from {INPUT_FILE}...")
    data = load_coi_data(INPUT_FILE)
    print(f"  Loaded {len(data)} documents")
    
    # Extract mentions
    print("\nExtracting company mentions...")
    mentions = extract_company_mentions(data)
    print(f"  Found {len(mentions)} company mentions")
    
    # Group by normalized name
    mention_groups = defaultdict(list)
    for mention in mentions:
        mention_groups[mention['normalized']].append(mention)
    
    total_groups = len(mention_groups)
    print(f"  {total_groups} unique normalized names")
    
    # Check what's already processed
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cur = conn.cursor()
    cur.execute('SELECT DISTINCT normalized_mention FROM mention_to_canonical')
    already_processed = {row[0] for row in cur.fetchall()}
    conn.close()
    
    # Filter out already processed
    todo_groups = {k: v for k, v in mention_groups.items() if k not in already_processed}
    print(f"  {len(already_processed)} already processed")
    print(f"  {len(todo_groups)} remaining to process")
    
    if not todo_groups:
        print("\nAll items already processed!")
        return
    
    # Shuffle all items for processing
    import random
    all_items = list(todo_groups.items())
    random.shuffle(all_items)
    
    print(f"\n{'='*80}")
    print(f"Processing {len(all_items)} companies with {NUM_WORKERS} workers")
    print(f"{'='*80}")
    
    api_url = os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/') + '/chat/completions'
    api_key = os.getenv('OPENAI_API_KEY')
    
    work_items = []
    for i, (normalized, group) in enumerate(all_items, 1):
        if normalized and normalized.strip():
            work_items.append((
                normalized, group, DB_PATH, API_CACHE_DB,
                api_url, api_key, i, len(all_items)
            ))
    
    if work_items:
        with ThreadPoolExecutor(max_workers=NUM_WORKERS) as executor:
            futures = {executor.submit(process_company_group, item): item for item in work_items}
            completed = 0
            errors = 0
            
            for future in as_completed(futures):
                result = future.result()
                completed += 1
                
                if result['success']:
                    if completed % 50 == 0 or completed <= 10:
                        print(f"[{completed}/{len(work_items)}] {result['normalized']}: "
                              f"{result['decision']} → canonical #{result['canonical_id']} "
                              f"(profit: {result['profit_score']:.2f}, {result['mention_count']} mentions)")
                else:
                    errors += 1
                    print(f"ERROR: {result['normalized']}: {result['error']}")
                
                if completed % 100 == 0:
                    print("="*80)
                    print(f"Progress: {completed}/{len(work_items)} ({100*completed/len(work_items):.1f}%)")
                    print(f"Errors: {errors}")
                    print("="*80)
        
        print(f"\nProcessing complete: {len(work_items)} companies processed")
    
    print("\n" + "="*80)
    print("PIPELINE COMPLETE!")
    print(f"Total: {len(work_items)} companies processed with {NUM_WORKERS} workers")

    print("="*80)
    
    # Final stats
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM canonical_companies')
    total_canonicals = cur.fetchone()[0]
    cur.execute('SELECT COUNT(*) FROM mention_to_canonical')
    total_mappings = cur.fetchone()[0]
    conn.close()
    
    print(f"\nDatabase stats:")
    print(f"  Canonical companies: {total_canonicals}")
    print(f"  Mention mappings: {total_mappings}")

if __name__ == '__main__':
    main()
