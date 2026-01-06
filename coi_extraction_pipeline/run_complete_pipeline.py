#!/usr/bin/env python3
"""
Complete pipeline execution starting from COI statements
Runs all 3 stages and saves all intermediate outputs
"""

import os
import sys
import json
import time
import subprocess

from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from datetime import datetime

# Pipeline directory
PIPELINE_DIR = Path(__file__).parent
DATA_DIR = PIPELINE_DIR / 'data'

# Load environment variables
def load_env():
    """Load .env file"""
    env_file = PIPELINE_DIR / '.env'
    if env_file.exists():
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    if value and not value.startswith('your_'):
                        os.environ[key] = value

def run_stage1():
    """Stage 1: Extract COI data from statements"""
    print("\n" + "="*80)
    print("STAGE 1: COI EXTRACTION")
    print("="*80 + "\n")
    
    input_file = DATA_DIR / 'coi_statements.json'
    output_file = DATA_DIR / 'stage1_extracted.json'
    
    print(f"Input:  {input_file}")
    print(f"Output: {output_file}")
    
    # Check input
    if not input_file.exists():
        print(f"Input file not found: {input_file}")
        return False
    
    with open(input_file, 'r') as f:
        input_data = json.load(f)
    print(f"Found {len(input_data)} COI statements")
    
    start_time = time.time()
    
    try:
        cmd = [
            'python',
            str(PIPELINE_DIR / 'stage1_extraction.py'),
            '--input', str(input_file),
            '--output', str(output_file),
            '--workers', '8'
        ]
        
        print(f"\nRunning: {' '.join(cmd)}\n")
        result = subprocess.run(cmd, capture_output=False, text=True)
        
        elapsed = time.time() - start_time
        
        if result.returncode == 0 and output_file.exists():
            size = output_file.stat().st_size / 1024
            print(f"\nStage 1 completed in {elapsed:.1f}s")
            print(f"  Output: {size:.2f} KB")
            
            with open(output_file, 'r') as f:
                output_data = json.load(f)
            print(f"  Records: {len(output_data)}")
            
            return True
        else:
            print(f"\nStage 1 failed")
            return False
            
    except Exception as e:
        print(f"\nStage 1 error: {e}")
        import traceback
        traceback.print_exc()
        return False

def run_stage2():
    """Stage 2: Enrich companies with API data"""
    print("\n" + "="*80)
    print("STAGE 2: PRE-ENRICHMENT")
    print("="*80 + "\n")
    
    input_file = DATA_DIR / 'stage1_extracted.json'
    output_db = DATA_DIR / 'stage2_enriched.db'
    
    print(f"Input:  {input_file}")
    print(f"Output: {output_db}")
    
    if not input_file.exists():
        print(f"Input file not found: {input_file}")
        print("  Run Stage 1 first or use existing extraction output")
        return False
    
    start_time = time.time()
    
    try:
        cmd = [
            'python',
            str(PIPELINE_DIR / 'stage2_enrichment.py'),
            '--input-json', str(input_file),
            '--output-db', str(output_db),
            '--workers', '10'
        ]
        
        print(f"\nRunning: {' '.join(cmd)}\n")
        result = subprocess.run(cmd, capture_output=False, text=True)
        
        elapsed = time.time() - start_time
        
        if result.returncode == 0 and output_db.exists():
            size = output_db.stat().st_size / 1024 / 1024
            print(f"\nStage 2 completed in {elapsed:.1f}s")
            print(f"  Database: {size:.2f} MB")
            return True
        else:
            print(f"\nStage 2 failed")
            return False
            
    except Exception as e:
        print(f"\nStage 2 error: {e}")
        import traceback
        traceback.print_exc()
        return False

def run_stage3():
    """Stage 3: Canonicalize company names"""
    print("\n" + "="*80)
    print("STAGE 3: CANONICALIZATION")
    print("="*80 + "\n")
    
    input_file = DATA_DIR / 'stage1_extracted.json'
    enrichment_db = DATA_DIR / 'stage2_enriched.db'
    output_db = DATA_DIR / 'stage3_canonical.db'
    
    print(f"Input JSON:    {input_file}")
    print(f"Enrichment DB: {enrichment_db}")
    print(f"Output DB:     {output_db}")
    
    if not input_file.exists() or not enrichment_db.exists():
        print(f"✗ Required inputs not found")
        print("  Run Stages 1 and 2 first")
        return False
    
    start_time = time.time()
    
    try:
        cmd = [
            'python',
            str(PIPELINE_DIR / 'stage3_canonicalization.py'),
            '--input-json', str(input_file),
            '--output-db', str(output_db),
            '--enrichment-db', str(enrichment_db),
            '--workers', '4'
        ]
        
        print(f"\nRunning: {' '.join(cmd)}\n")
        result = subprocess.run(cmd, capture_output=False, text=True)
        
        elapsed = time.time() - start_time
        
        if result.returncode == 0 and output_db.exists():
            size = output_db.stat().st_size / 1024 / 1024
            print(f"\nStage 3 completed in {elapsed:.1f}s")
            print(f"  Database: {size:.2f} MB")
            return True
        else:
            print(f"\nStage 3 failed")
            return False
            
    except Exception as e:
        print(f"\nStage 3 error: {e}")
        import traceback
        traceback.print_exc()
        return False

def show_summary():
    """Show summary of all outputs"""
    print("\n" + "="*80)
    print("PIPELINE EXECUTION SUMMARY")
    print("="*80 + "\n")
    
    print("Output files in data/ folder:")
    for file in sorted(DATA_DIR.glob('*')):
        if file.is_file():
            size = file.stat().st_size
            if size > 1024*1024:
                size_str = f"{size/1024/1024:.2f} MB"
            elif size > 1024:
                size_str = f"{size/1024:.2f} KB"
            else:
                size_str = f"{size} B"
            
            # Get file info
            if file.suffix == '.json':
                with open(file, 'r') as f:
                    try:
                        data = json.load(f)
                        count = len(data) if isinstance(data, list) else "dict"
                        print(f"  {file.name:30s} {size_str:>10s}  ({count} records)")
                    except:
                        print(f"  {file.name:30s} {size_str:>10s}")
            elif file.suffix == '.db':
                print(f"  {file.name:30s} {size_str:>10s}  (SQLite database)")
            else:
                print(f"  {file.name:30s} {size_str:>10s}")

def main():
    """Main pipeline orchestrator"""
    print("="*80)
    print("COMPLETE COI EXTRACTION PIPELINE")
    print("Starting from: coi_statements.json")
    print("="*80)
    
    # Load environment
    load_env()
    api_key = os.getenv('OPENAI_API_KEY')
    if api_key:
        masked = api_key[:8] + '...' + api_key[-4:]
        print(f"API Key: {masked}")
    else:
        print("No API key found - Stage 1 and 3 may fail")
    
    # Track pipeline progress
    pipeline_start = time.time()
    results = {}
    
    # Run Stage 1
    print("\n" + "="*80)
    print("Starting pipeline execution...")
    print("="*80)
    
    results['stage1'] = run_stage1()
    
    # Run Stage 2 (only if Stage 1 succeeded)
    if results['stage1']:
        results['stage2'] = run_stage2()
    else:
        print("\nSkipping Stage 2 (Stage 1 failed)")
        results['stage2'] = False
    
    # Run Stage 3 (only if Stage 2 succeeded)
    if results['stage2']:
        results['stage3'] = run_stage3()
    else:
        print("\nSkipping Stage 3 (Stage 2 not completed)")
        results['stage3'] = False
    
    # Calculate total time
    total_time = time.time() - pipeline_start
    
    # Show summary
    show_summary()
    
    # Final report
    print("\n" + "="*80)
    print("FINAL REPORT")
    print("="*80 + "\n")
    
    print("Stage Results:")
    for stage, result in results.items():
        if result is True:
            status = "SUCCESS"
        elif result is False:
            status = "FAILED"
        else:
            status = "SKIPPED"
        print(f"  {stage.upper():10s}: {status}")
    
    print(f"\nTotal pipeline time: {total_time:.1f}s ({total_time/60:.1f} minutes)")
    
    successful = sum(1 for r in results.values() if r is True)
    print(f"Stages completed: {successful}/3")
    
    if successful == 3:
        print("\nAll stages completed successfully!")
        return 0
    elif successful > 0:
        print(f"\nPartial success - {successful} stage(s) completed")
        return 0
    else:
        print("\nPipeline failed")
        return 1

if __name__ == '__main__':
    sys.exit(main())
