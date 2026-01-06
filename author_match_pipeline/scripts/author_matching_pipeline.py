#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Author Matching Pipeline: Multi-stage Name Matching Algorithm

This script implements a three-stage matching pipeline:
- Stage 1: Simple exact matching (removing punctuation)
- Stage 2: Jaccard similarity matching (threshold ≥ 0.4)
- Stage 3: Rule-based matching (threshold ≥ 0.8)
  - Rule 1: Exact match
  - Rule 2: Last name + first initial
  - Rule 4: Reversed order
  - Rule 5: Subset relationship
  - Rule 6: Levenshtein edit distance
  - Rule 7: Token sorting
  - Rule 8: Partial matching
"""

import pandas as pd
import unicodedata
import re
from collections import defaultdict
from tqdm import tqdm
import Levenshtein
from datetime import datetime

# ================================================================================
# Configuration
# ================================================================================

INPUT_COI_FILE = '../data/sample_coi_data.csv'
INPUT_AA_FILE = '../data/sample_aa_data.csv'
OUTPUT_MATCHED_FILE = '../output/author_match.csv'
OUTPUT_UNMATCHED_FILE = '../output/author_unmatch.csv'

JACCARD_THRESHOLD = 0.4
RULE_MATCH_THRESHOLD = 0.8

# ================================================================================
# Utility Functions - Simple Matching
# ================================================================================

def normalize_simple(name):
    """Simple normalization: remove punctuation + lowercase"""
    if pd.isna(name):
        return ""
    name = str(name).lower().strip()
    name = re.sub(r'[^\w]', '', name)
    return name


# ================================================================================
# Utility Functions - Advanced Matching
# ================================================================================

def normalize_name(name):
    """Normalize name for Jaccard and rule-based matching"""
    if pd.isna(name):
        return ""
    name = unicodedata.normalize('NFD', str(name))
    name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
    name = re.sub(r'\s+', ' ', name)
    name = re.sub(r'[^\w\s]', '', name)
    return name.lower().strip()


def tokenize_name_to_set(name):
    """Tokenize name into set (for Jaccard)"""
    normalized = normalize_name(name)
    if not normalized:
        return set()
    tokens = normalized.split()
    # Filter single characters
    tokens = [t for t in tokens if len(t) > 1]
    return set(tokens)


def tokenize_name_to_list(name):
    """Tokenize name into list (for rules, preserving order)"""
    normalized = normalize_name(name)
    if not normalized:
        return []
    return normalized.split()


def jaccard_similarity(set1, set2):
    """Calculate Jaccard similarity"""
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


# ================================================================================
# Matching Rules
# ================================================================================

def rule1_exact(tokens_coi, tokens_aa):
    """Rule 1: Exact match"""
    if tokens_coi == tokens_aa:
        return 1.0
    return 0.0


def rule2_last_first_initial(tokens_coi, tokens_aa):
    """Rule 2: Last name + first initial"""
    if not tokens_coi or not tokens_aa:
        return 0.0
    
    if len(tokens_coi) >= 2 and len(tokens_aa) >= 2:
        last_coi = tokens_coi[-1]
        first_initial_coi = tokens_coi[0][0] if tokens_coi[0] else ''
        
        last_aa = tokens_aa[-1]
        first_initial_aa = tokens_aa[0][0] if tokens_aa[0] else ''
        
        if last_coi == last_aa and first_initial_coi == first_initial_aa:
            return 0.9
    
    return 0.0


def rule4_reversed(tokens_coi, tokens_aa):
    """Rule 4: Reversed order"""
    if tokens_coi == list(reversed(tokens_aa)):
        return 1.0
    return 0.0


def rule5_subset(tokens_coi, tokens_aa):
    """Rule 5: Subset relationship"""
    if not tokens_coi or not tokens_aa:
        return 0.0
    
    set_coi = set(tokens_coi)
    set_aa = set(tokens_aa)
    
    if set_coi.issubset(set_aa) or set_aa.issubset(set_coi):
        overlap = len(set_coi & set_aa)
        total = max(len(set_coi), len(set_aa))
        return 0.85 * (overlap / total) if total > 0 else 0.0
    
    return 0.0


def rule6_levenshtein(tokens_coi, tokens_aa):
    """Rule 6: Levenshtein edit distance"""
    str_coi = ' '.join(tokens_coi)
    str_aa = ' '.join(tokens_aa)
    
    if not str_coi or not str_aa:
        return 0.0
    
    distance = Levenshtein.distance(str_coi, str_aa)
    max_len = max(len(str_coi), len(str_aa))
    
    if max_len == 0:
        return 0.0
    
    similarity = 1.0 - (distance / max_len)
    return max(0.0, similarity)


def rule7_token_sort(tokens_coi, tokens_aa):
    """Rule 7: Token sorting and comparison"""
    sorted_coi = sorted(tokens_coi)
    sorted_aa = sorted(tokens_aa)
    
    if not sorted_coi or not sorted_aa:
        return 0.0
    
    str_coi = ' '.join(sorted_coi)
    str_aa = ' '.join(sorted_aa)
    
    distance = Levenshtein.distance(str_coi, str_aa)
    max_len = max(len(str_coi), len(str_aa))
    
    if max_len == 0:
        return 0.0
    
    similarity = 1.0 - (distance / max_len)
    return max(0.0, similarity)


def rule8_partial(tokens_coi, tokens_aa):
    """Rule 8: Partial matching"""
    str_coi = ' '.join(tokens_coi)
    str_aa = ' '.join(tokens_aa)
    
    if not str_coi or not str_aa:
        return 0.0
    
    ratio = Levenshtein.ratio(str_coi, str_aa)
    return ratio


# ================================================================================
# Main Matching Function
# ================================================================================

def match_pipeline(coi_name, aa_authors):
    """
    Multi-stage matching pipeline
    
    Returns: (matched_author, match_stage, match_method, match_score) or None
    """
    if pd.isna(coi_name) or not aa_authors:
        return None
    
    # Stage 1: Simple matching (removing punctuation)
    coi_simple = normalize_simple(coi_name)
    
    for aa_author in aa_authors:
        aa_simple = normalize_simple(aa_author['author_name_raw'])
        
        if coi_simple == aa_simple and coi_simple:
            return (aa_author, 'stage1_simple', 'exact_no_punctuation', 1.0)
    
    # Stage 2 & 3: Advanced matching
    # Tokenization
    coi_tokens_set = tokenize_name_to_set(coi_name)
    coi_tokens_list = tokenize_name_to_list(coi_name)
    
    best_match = None
    best_score = 0.0
    best_method = None
    best_stage = None
    
    for aa_author in aa_authors:
        aa_name = aa_author['author_name']  # Use normalized version
        
        # Tokenization
        aa_tokens_set = tokenize_name_to_set(aa_name)
        aa_tokens_list = tokenize_name_to_list(aa_name)
        
        # Stage 2: Jaccard similarity
        jaccard = jaccard_similarity(coi_tokens_set, aa_tokens_set)
        if jaccard >= JACCARD_THRESHOLD and jaccard > best_score:
            best_match = aa_author
            best_score = jaccard
            best_method = 'jaccard'
            best_stage = 'stage2_jaccard'
        
        # Stage 3: Rule-based matching
        rules_to_test = [
            ('rule1_exact', rule1_exact),
            ('rule2_last_first_initial', rule2_last_first_initial),
            ('rule4_reversed', rule4_reversed),
            ('rule5_subset', rule5_subset),
            ('rule6_levenshtein', rule6_levenshtein),
            ('rule7_token_sort', rule7_token_sort),
            ('rule8_partial', rule8_partial)
        ]
        
        for rule_name, rule_func in rules_to_test:
            score = rule_func(coi_tokens_list, aa_tokens_list)
            if score >= RULE_MATCH_THRESHOLD and score > best_score:
                best_match = aa_author
                best_score = score
                best_method = rule_name
                best_stage = 'stage3_rules'
    
    if best_match:
        return (best_match, best_stage, best_method, best_score)
    
    return None


# ================================================================================
# Main Program
# ================================================================================

def main():
    start_time = datetime.now()
    
    print("="*80)
    print("Author Matching Pipeline: Multi-stage Name Matching")
    print("="*80)
    print(f"Start time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 1. Load data
    print("\n1. Loading data...")
    df_coi = pd.read_csv(INPUT_COI_FILE)
    df_aa = pd.read_csv(INPUT_AA_FILE)
    
    print(f"   COI records: {len(df_coi):,}")
    print(f"   AA records: {len(df_aa):,}")
    
    # Get unique (pmcid, pubmed_name) pairs
    coi_unique = df_coi[['pmcid', 'pubmed_name']].drop_duplicates()
    print(f"   Unique (pmcid, pubmed_name) pairs: {len(coi_unique):,}")
    
    # 2. Preprocess AA data
    print("\n2. Preprocessing AA data...")
    aa_by_pmcid = defaultdict(list)
    for _, row in tqdm(df_aa.iterrows(), total=len(df_aa), desc="Processing AA data"):
        aa_by_pmcid[row['pmcid']].append({
            'author_name': row['author_name'],
            'author_name_raw': row['author_name_raw']
        })
    
    print(f"   AA data covers PMCIDs: {len(aa_by_pmcid):,}")
    
    # 3. Execute matching
    print("\n3. Executing multi-stage matching...")
    print(f"   Config: Jaccard threshold={JACCARD_THRESHOLD}, Rule threshold={RULE_MATCH_THRESHOLD}")
    
    matched_results = []
    unmatched_results = []
    
    # Statistics for each stage
    stage_stats = defaultdict(int)
    method_stats = defaultdict(int)
    
    for _, coi_row in tqdm(coi_unique.iterrows(), total=len(coi_unique), desc="Matching progress"):
        pmcid = coi_row['pmcid']
        coi_name = coi_row['pubmed_name']
        
        # Get all AA authors for this PMCID
        aa_authors = aa_by_pmcid.get(pmcid, [])
        
        # Execute matching
        match_result = match_pipeline(coi_name, aa_authors)
        
        if match_result:
            matched_author, stage, method, score = match_result
            
            matched_results.append({
                'pmcid': pmcid,
                'pubmed_name': coi_name,
                'matched_author_name': matched_author['author_name'],
                'matched_author_raw': matched_author['author_name_raw'],
                'match_stage': stage,
                'match_method': method,
                'match_score': score
            })
            
            stage_stats[stage] += 1
            method_stats[method] += 1
        else:
            unmatched_results.append({
                'pmcid': pmcid,
                'pubmed_name': coi_name,
                'aa_author_count': len(aa_authors)
            })
    
    # 4. Statistics
    print(f"\n{'='*80}")
    print("Matching Results Summary")
    print(f"{'='*80}")
    
    total = len(coi_unique)
    matched = len(matched_results)
    unmatched = len(unmatched_results)
    
    print(f"\nTotal: {total:,}")
    print(f"Matched: {matched:,} ({matched/total*100:.2f}%)")
    print(f"Unmatched: {unmatched:,} ({unmatched/total*100:.2f}%)")
    
    # Stage statistics
    print(f"\nMatching by Stage:")
    print(f"{'Stage':<30} {'Count':<15} {'% of Total':<15} {'% of Matched'}")
    print(f"{'-'*75}")
    
    stage_order = ['stage1_simple', 'stage2_jaccard', 'stage3_rules']
    stage_names = {
        'stage1_simple': 'Stage 1: Simple Match',
        'stage2_jaccard': 'Stage 2: Jaccard Similarity',
        'stage3_rules': 'Stage 3: Rule-based Match'
    }
    
    for stage in stage_order:
        count = stage_stats[stage]
        if count > 0:
            print(f"{stage_names[stage]:<30} {count:<15,} {count/total*100:>6.2f}%         {count/matched*100:>6.2f}%")
    
    # Method statistics
    print(f"\nMatching by Method (Top 10):")
    print(f"{'Method':<30} {'Count':<15} {'% of Total':<15} {'% of Matched'}")
    print(f"{'-'*75}")
    
    sorted_methods = sorted(method_stats.items(), key=lambda x: x[1], reverse=True)
    
    method_names = {
        'exact_no_punctuation': 'Exact (no punctuation)',
        'jaccard': 'Jaccard similarity',
        'rule1_exact': 'Rule 1: Exact match',
        'rule2_last_first_initial': 'Rule 2: Last+Initial',
        'rule4_reversed': 'Rule 4: Reversed',
        'rule5_subset': 'Rule 5: Subset',
        'rule6_levenshtein': 'Rule 6: Edit distance',
        'rule7_token_sort': 'Rule 7: Token sort',
        'rule8_partial': 'Rule 8: Partial match'
    }
    
    for method, count in sorted_methods[:10]:
        method_name = method_names.get(method, method)
        print(f"{method_name:<30} {count:<15,} {count/total*100:>6.2f}%         {count/matched*100:>6.2f}%")
    
    # 5. Save results
    print(f"\n{'='*80}")
    print("Saving Results")
    print(f"{'='*80}")
    
    # Save matched results
    matched_df = pd.DataFrame(matched_results)
    matched_df.to_csv(OUTPUT_MATCHED_FILE, index=False)
    print(f"Matched results saved: {OUTPUT_MATCHED_FILE}")
    print(f"  Records: {len(matched_df):,}")
    
    # Save unmatched results
    unmatched_df = pd.DataFrame(unmatched_results)
    unmatched_df.to_csv(OUTPUT_UNMATCHED_FILE, index=False)
    print(f"Unmatched results saved: {OUTPUT_UNMATCHED_FILE}")
    print(f"  Records: {len(unmatched_df):,}")
    
    # 6. Complete
    end_time = datetime.now()
    duration = end_time - start_time
    
    print(f"\n{'='*80}")
    print(f"Matching Complete")
    print(f"{'='*80}")
    print(f"End time: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Duration: {duration}")


if __name__ == '__main__':
    main()
