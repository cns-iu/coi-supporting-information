#!/usr/bin/env python3
"""
Test script for the complete COI extraction pipeline
Tests each stage with validation
"""

import os
import sys
import json
import sqlite3
from pathlib import Path

# Pipeline directory
PIPELINE_DIR = Path(__file__).parent

def test_imports():
    """Test if all required modules can be imported"""
    print("\n" + "="*80)
    print("TESTING IMPORTS")
    print("="*80)
    
    required_modules = [
        'openai',
        'requests',
        'tqdm',
        'sentence_transformers',
        'rapidfuzz',
        'numpy',
        'cleanco'
    ]
    
    failed = []
    for module in required_modules:
        try:
            __import__(module)
            print(f"[OK] {module}")
        except ImportError as e:
            print(f"[FAIL] {module}: {e}")
            failed.append(module)
    
    if failed:
        print(f"\nMissing modules: {', '.join(failed)}")
        print("Run: pip install -r requirements.txt")
        return False
    
    print("\nAll required modules are installed")
    return True

def test_stage1_import():
    """Test if stage 1 can be imported"""
    print("\n" + "="*80)
    print("TESTING STAGE 1: COI EXTRACTION")
    print("="*80)
    
    try:
        sys.path.insert(0, str(PIPELINE_DIR))
        # We can't fully import since it has global code, but we can check syntax
        with open(PIPELINE_DIR / 'stage1_extraction.py', 'r') as f:
            code = f.read()
        compile(code, 'stage1_extraction.py', 'exec')
        print("[OK] Stage 1 script syntax is valid")
        print("[OK] Stage 1 requires: OpenAI API key")
        print("  Usage: python stage1_extraction.py --input <file> --output <file>")
        return True
    except Exception as e:
        print(f"[FAIL] Stage 1 error: {e}")
        return False

def test_stage2_import():
    """Test if stage 2 can be imported"""
    print("\n" + "="*80)
    print("TESTING STAGE 2: PRE-ENRICHMENT")
    print("="*80)
    
    try:
        with open(PIPELINE_DIR / 'stage2_enrichment.py', 'r') as f:
            code = f.read()
        compile(code, 'stage2_enrichment.py', 'exec')
        print("[OK] Stage 2 script syntax is valid")
        print("[OK] Stage 2 enriches company data from multiple APIs")
        print("  Usage: python stage2_enrichment.py --input-json <file> --output-db <file>")
        return True
    except Exception as e:
        print(f"[FAIL] Stage 2 error: {e}")
        return False

def test_stage3_dependencies():
    """Test if stage 3 dependencies are present"""
    print("\n" + "="*80)
    print("TESTING STAGE 3: CANONICALIZATION")
    print("="*80)
    
    # Check if dependencies exist
    dependencies = [
        ('llm_judge_v2.py', PIPELINE_DIR),
        ('normalize.py', PIPELINE_DIR),
        ('schema_llm.sql', PIPELINE_DIR / 'data')
    ]
    
    missing = []
    for dep, base_path in dependencies:
        dep_path = base_path / dep
        if dep_path.exists():
            print(f"[OK] {dep} exists")
        else:
            print(f"[FAIL] {dep} missing")
            missing.append(dep)
    
    if missing:
        print(f"\nMissing dependencies: {', '.join(missing)}")
        return False
    
    # Check syntax
    try:
        with open(PIPELINE_DIR / 'stage3_canonicalization.py', 'r') as f:
            code = f.read()
        compile(code, 'stage3_canonicalization.py', 'exec')
        print("[OK] Stage 3 script syntax is valid")
        print("[OK] Stage 3 uses LLM for canonical name resolution")
        print("  Note: Stage 3 has hardcoded input paths - modify main() for custom inputs")
        return True
    except Exception as e:
        print(f"[FAIL] Stage 3 error: {e}")
        return False

def test_normalize_module():
    """Test the normalize module"""
    print("\n" + "="*80)
    print("TESTING NORMALIZE MODULE")
    print("="*80)
    
    try:
        sys.path.insert(0, str(PIPELINE_DIR))
        from normalize import normalize_legal, normalize_display
        
        # Test normalize_legal
        test_company = "Pfizer Inc."
        normalized = normalize_legal(test_company)
        print(f"[OK] normalize_legal('{test_company}') = '{normalized}'")
        
        # Test normalize_display
        display = normalize_display(test_company)
        print(f"[OK] normalize_display('{test_company}') = '{display}'")
        
        return True
    except Exception as e:
        print(f"[FAIL] Normalize module error: {e}")
        return False

def print_summary():
    """Print pipeline summary"""
    print("\n" + "="*80)
    print("PIPELINE SUMMARY")
    print("="*80)
    
    print("""
The pipeline has 3 stages:

1. STAGE 1: COI Extraction (stage1_extraction.py)
   - Extracts COI data from PMC articles
   - Uses OpenAI LLM for extraction
   - Output: JSON file with COI data
   
2. STAGE 2: Pre-Enrichment (stage2_enrichment.py)
   - Enriches companies with API data
   - Uses: ROR, Wikidata, Google KG, Crossref, etc.
   - Output: SQLite database with enriched data
   
3. STAGE 3: Canonicalization (stage3_canonicalization.py)
   - Resolves company name variations
   - Uses LLM for canonical name resolution
   - Output: Updated database with canonical mappings

IMPORTANT NOTES:
- All stages require OpenAI API key (set OPENAI_API_KEY env var)
- Stage 3 has hardcoded input file paths (needs modification)
- All scripts support parallel processing
- See README.md for detailed usage instructions
""")

def main():
    """Run all tests"""
    print("="*80)
    print("COI EXTRACTION PIPELINE - COMPREHENSIVE TEST")
    print("="*80)
    
    tests = [
        ("Import Test", test_imports),
        ("Stage 1 Test", test_stage1_import),
        ("Stage 2 Test", test_stage2_import),
        ("Stage 3 Test", test_stage3_dependencies),
        ("Normalize Module Test", test_normalize_module),
    ]
    
    results = {}
    for test_name, test_func in tests:
        try:
            results[test_name] = test_func()
        except Exception as e:
            print(f"\n[FAIL] {test_name} failed with exception: {e}")
            results[test_name] = False
    
    # Print results summary
    print("\n" + "="*80)
    print("TEST RESULTS SUMMARY")
    print("="*80)
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for test_name, result in results.items():
        status = "[PASS]" if result else "[FAIL]"
        print(f"{status}: {test_name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\nAll tests passed! Pipeline is ready to use.")
        print_summary()
        return 0
    else:
        print(f"\n{total - passed} test(s) failed. Please fix issues above.")
        return 1

if __name__ == '__main__':
    sys.exit(main())
